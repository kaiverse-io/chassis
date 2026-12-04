# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Structured exit codes and JSON output envelopes for agent-driven CLIs."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from typing import Any

OK = 0
FAILED = 1
USAGE = 2
REFUSED = 3
NEEDS_PERSON = 4

MEANING: dict[int, str] = {
    OK: "ok: command completed as requested",
    FAILED: "failed: unexpected or runtime error",
    USAGE: "usage: invalid command-line arguments",
    REFUSED: "refused: policy, guard, or quality gate rejected the action",
    NEEDS_PERSON: "needs_person: next step requires human sign-off or intervention",
}


class ContractError(RuntimeError):
    """Base error for deterministic agent-CLI contract failures."""


class RefusedError(ContractError):
    """Raised when a policy check or gate refuses the requested action (exit 3)."""


class NeedsPersonError(ContractError):
    """Raised when the next step requires a human decision (exit 4)."""


def table() -> list[str]:
    """Return human-readable exit code descriptions for help text and docs."""
    return [f"{code}  {text}" for code, text in MEANING.items()]


def wants_json(args: Any) -> bool:
    """Return True when the parsed CLI namespace requested JSON output."""
    return bool(getattr(args, "json", False))


def emit(data: Mapping[str, Any]) -> None:
    """Print one JSON object whole to stdout."""
    print(json.dumps(dict(data), indent=2, ensure_ascii=False, default=str))


def diag(msg: str) -> None:
    """Write diagnostic output strictly to stderr so stdout stays pure."""
    print(msg, file=sys.stderr)


def failure(exc: Exception, code: int, *, engine: str = "") -> dict[str, Any]:
    """Build a failure envelope, merging optional product metadata via envelope_fields()."""
    out: dict[str, Any] = {
        "ok": False,
        "exit": code,
        "error": str(exc),
        "kind": type(exc).__name__,
    }
    if engine:
        out["engine"] = engine
    enrichment = getattr(exc, "envelope_fields", None)
    if callable(enrichment):
        extra = enrichment()
        if isinstance(extra, Mapping):
            for key, value in extra.items():
                out.setdefault(str(key), value)
    return out


def report(
    args: Any,
    data: Mapping[str, Any],
    code: int,
    lines: Sequence[str],
    *,
    engine: str = "",
    duration_seconds: float | None = None,
) -> int:
    """Emit either the JSON response envelope or plain human lines, returning exit code."""
    if wants_json(args):
        payload: dict[str, Any] = dict(data)
        payload["ok"] = code == OK
        payload["exit"] = code
        if engine:
            payload.setdefault("engine", engine)
        if duration_seconds is not None:
            payload.setdefault("duration_seconds", round(duration_seconds, 6))
        emit(payload)
    else:
        for line in lines:
            print(line)
    return code


def error(
    args: Any,
    exc: Exception,
    *,
    engine: str = "",
    duration_seconds: float | None = None,
) -> int:
    """Emit an exception as JSON on stdout (when --json) or human text on stderr."""
    if isinstance(exc, NeedsPersonError):
        code = NEEDS_PERSON
    elif isinstance(exc, RefusedError):
        code = REFUSED
    else:
        code = FAILED
    said = failure(exc, code, engine=engine)
    if duration_seconds is not None:
        said.setdefault("duration_seconds", round(duration_seconds, 6))
    if wants_json(args):
        emit(said)
    elif isinstance(exc, ContractError):
        diag(f"error: {exc}")
    else:
        diag(f"error: {said['kind']}: {exc}")
    return code
