"""Run agent-requested subprocesses with an allowlisted environment.

This scrubs the *environment* (API keys and cloud credentials in the parent are not inherited).
It is not an OS sandbox: filesystem, network and syscall isolation need a container or similar.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence

SAFE_ENV = ("PATH", "LANG", "LC_ALL", "TZ", "TERM")


def scrubbed_env(
    parent: Mapping[str, str], extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Only SAFE_ENV from ``parent``, plus explicitly named ``extra`` values."""
    env = {k: v for k, v in parent.items() if k in SAFE_ENV}
    env.update(extra or {})
    return env


def run_sandboxed(
    argv: Sequence[str],
    *,
    parent_env: Mapping[str, str],
    timeout: float,
    cwd: str | None = None,
    extra_env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """No shell, a mandatory timeout, a scrubbed env; non-zero exit is returned, not raised."""
    return subprocess.run(  # noqa: S603 -- argv list, shell=False, env scrubbed, timeout required
        list(argv),
        capture_output=True,
        text=True,
        timeout=timeout,
        cwd=cwd,
        env=scrubbed_env(parent_env, extra_env),
        check=False,
    )
