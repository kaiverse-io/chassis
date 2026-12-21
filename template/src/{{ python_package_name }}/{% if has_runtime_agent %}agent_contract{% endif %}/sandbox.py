"""Run agent subprocesses with an allowlisted env, process-group cleanup, and output caps.

This scrubs the *environment* (API keys and cloud credentials in the parent are not inherited),
isolates the child into its own session so timeouts and exits kill spawned grandchildren, and caps
captured stdout/stderr so huge dumps cannot blow up the agent's context window (12FA F9).
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from typing import IO

SAFE_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "TERM")
DEFAULT_MAX_OUTPUT_BYTES = 65_536
_TRUNC_MARKER = "\n...[truncated by agent_contract.sandbox max_output_bytes]...\n"


def scrubbed_env(
    parent: Mapping[str, str], extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Only SAFE_ENV from ``parent``, plus explicitly named ``extra`` values."""
    env = {k: v for k, v in parent.items() if k in SAFE_ENV}
    env.update(extra or {})
    return env


def _drain_bounded(stream: IO[bytes] | None, cap: int, sink: list[bytes]) -> None:
    if stream is None:
        return
    collected = bytearray()
    truncated = False
    try:
        while chunk := stream.read(4096):
            if len(collected) < cap:
                take = min(len(chunk), cap - len(collected))
                collected.extend(chunk[:take])
                if take < len(chunk):
                    truncated = True
            else:
                truncated = True
    finally:
        stream.close()
    if truncated:
        collected.extend(_TRUNC_MARKER.encode("utf-8"))
    sink.append(bytes(collected))


def _kill_process_group(proc: subprocess.Popen[bytes]) -> None:
    if hasattr(os, "killpg"):
        try:
            os.killpg(proc.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            return
        except ProcessLookupError:
            return
        except PermissionError:
            pass
    if proc.poll() is None:
        proc.kill()


def _validate_bounds(timeout: object, max_output_bytes: object) -> None:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int | float)
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be a finite positive number")
    if (
        isinstance(max_output_bytes, bool)
        or not isinstance(max_output_bytes, int)
        or max_output_bytes <= 0
    ):
        raise ValueError("max_output_bytes must be a positive integer")


def run_sandboxed(
    argv: Sequence[str],
    *,
    parent_env: Mapping[str, str],
    timeout: float,
    cwd: str | None = None,
    extra_env: Mapping[str, str] | None = None,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> subprocess.CompletedProcess[str]:
    """No shell, mandatory timeout with process-group kill, scrubbed env, bounded stdout/stderr."""
    _validate_bounds(timeout, max_output_bytes)
    cmd = list(argv)
    deadline = time.monotonic() + float(timeout)
    proc = subprocess.Popen(  # noqa: S603 -- argv list, shell=False, env scrubbed, timeout required
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=scrubbed_env(parent_env, extra_env),
        start_new_session=True,
    )
    out_box: list[bytes] = []
    err_box: list[bytes] = []
    t_out = threading.Thread(
        target=_drain_bounded,
        args=(proc.stdout, max_output_bytes, out_box),
        daemon=True,
    )
    t_err = threading.Thread(
        target=_drain_bounded,
        args=(proc.stderr, max_output_bytes, err_box),
        daemon=True,
    )
    t_out.start()
    t_err.start()
    try:
        rc = proc.wait(timeout=max(0.0, deadline - time.monotonic()))
        t_out.join(timeout=max(0.05, deadline - time.monotonic()))
        t_err.join(timeout=max(0.05, deadline - time.monotonic()))
        if t_out.is_alive() or t_err.is_alive():
            raise subprocess.TimeoutExpired(cmd, timeout)
    except subprocess.TimeoutExpired:
        _kill_process_group(proc)
        proc.wait()
        t_out.join(timeout=1.0)
        t_err.join(timeout=1.0)
        out_str = (out_box[0] if out_box else b"").decode("utf-8", errors="replace")
        err_str = (err_box[0] if err_box else b"").decode("utf-8", errors="replace")
        raise subprocess.TimeoutExpired(cmd, timeout, output=out_str, stderr=err_str) from None
    finally:
        _kill_process_group(proc)
        if proc.poll() is None:
            proc.wait()
    return subprocess.CompletedProcess(
        args=cmd,
        returncode=rc,
        stdout=(out_box[0] if out_box else b"").decode("utf-8", errors="replace"),
        stderr=(err_box[0] if err_box else b"").decode("utf-8", errors="replace"),
    )
