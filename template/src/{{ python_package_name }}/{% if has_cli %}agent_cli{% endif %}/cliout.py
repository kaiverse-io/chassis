# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Structured exit codes and JSON output envelopes for agent-driven CLIs."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from typing import Any, Literal, TextIO

OK = 0
FAILED = 1
USAGE = 2
REFUSED = 3
NEEDS_PERSON = 4

EventKind = Literal["start", "step", "result"]
_VALID_EVENT_KINDS: frozenset[str] = frozenset({"start", "step", "result"})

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


def emit_event(
    kind: EventKind,
    data: Mapping[str, Any] | None = None,
    *,
    engine: str = "",
    stream: TextIO | None = None,
) -> None:
    """Emit one NDJSON progress/result event line to stdout or the configured stream."""
    if kind not in _VALID_EVENT_KINDS:
        raise ValueError(f"invalid event kind {kind!r}; expected start, step, or result")
    payload: dict[str, Any] = {"event": kind}
    if engine:
        payload["engine"] = engine
    if data is not None:
        for key, value in data.items():
            key_str = str(key)
            if key_str == "event" or (key_str == "engine" and engine):
                continue
            payload[key_str] = value
    dst = stream if stream is not None else sys.stdout
    dst.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
    dst.flush()


class StreamEmitter:
    """Context manager and helper for balanced start/step/result NDJSON event streams."""

    def __init__(
        self,
        engine: str = "",
        *,
        stream: TextIO | None = None,
        auto_start: bool = True,
        start_data: Mapping[str, Any] | None = None,
    ) -> None:
        self.engine = engine
        self._stream = stream
        self._auto_start = auto_start
        self._start_data = dict(start_data) if start_data is not None else None
        self._started = False
        self._finished = False

    def start(self, data: Mapping[str, Any] | None = None) -> None:
        """Emit a `start` event."""
        self._started = True
        emit_event("start", data, engine=self.engine, stream=self._stream)

    def step(self, data: Mapping[str, Any] | str | None = None, **fields: Any) -> None:
        """Emit a `step` event from a mapping, step label string, and/or keyword fields."""
        payload: dict[str, Any] = {}
        if isinstance(data, str):
            payload["step"] = data
        elif data is not None:
            payload.update({str(k): v for k, v in data.items()})
        payload.update(fields)
        emit_event("step", payload, engine=self.engine, stream=self._stream)

    def result(
        self,
        data: Mapping[str, Any] | None = None,
        *,
        ok: bool = True,
        code: int | None = None,
    ) -> None:
        """Emit a single terminal `result` event with consistent `ok` and `exit` fields."""
        if self._finished:
            raise ContractError("StreamEmitter already emitted a terminal result event")
        payload = {str(k): v for k, v in data.items()} if data is not None else {}
        resolved_code = code
        if resolved_code is None and "exit" in payload:
            raw_exit = payload["exit"]
            if isinstance(raw_exit, int) and not isinstance(raw_exit, bool):
                resolved_code = raw_exit
        if resolved_code is not None:
            payload["exit"] = resolved_code
        payload["ok"] = bool(ok) and (resolved_code is None or resolved_code == OK)
        if not payload["ok"] and "exit" not in payload:
            payload["exit"] = FAILED
        self._finished = True
        emit_event("result", payload, engine=self.engine, stream=self._stream)

    def __enter__(self) -> StreamEmitter:
        if self._auto_start and not self._started:
            self.start(self._start_data)
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        exc: BaseException | None,
        _tb: Any,
    ) -> Literal[False]:
        if not self._finished:
            if isinstance(exc, Exception):
                code = _exception_code(exc)
                self.result(failure(exc, code, engine=self.engine), ok=False, code=code)
            elif isinstance(exc, SystemExit):
                raw = exc.code
                if raw is None or (isinstance(raw, int) and not isinstance(raw, bool) and raw == 0):
                    self.result({"ok": True, "exit": OK}, ok=True, code=OK)
                else:
                    exit_code = (
                        raw if (isinstance(raw, int) and not isinstance(raw, bool)) else FAILED
                    )
                    self.result(
                        {"error": str(raw), "kind": "SystemExit"},
                        ok=False,
                        code=exit_code,
                    )
            elif isinstance(exc, KeyboardInterrupt):
                self.result(
                    {"error": str(exc) or "interrupted", "kind": "KeyboardInterrupt"},
                    ok=False,
                    code=130,
                )
            elif exc is None:
                self.result({"ok": True, "exit": OK}, ok=True, code=OK)
        return False


def _exception_code(exc: Exception) -> int:
    if isinstance(exc, NeedsPersonError):
        return NEEDS_PERSON
    if isinstance(exc, RefusedError):
        return REFUSED
    return FAILED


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
    code = _exception_code(exc)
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
