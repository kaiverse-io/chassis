#!/usr/bin/env python3
"""Deterministic repository workflow-guard hook for Antigravity and Claude Code (stdlib only)."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import pathlib
import posixpath
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import surface_router as sr

STATE_DIR = pathlib.Path.home() / ".local" / "state" / "workflow-guard"
_SEPARATORS = frozenset(";\n\r()|&") | {"&&", "||"}
_SHELL_BINS = frozenset(["sh", "bash", "zsh", "dash", "ksh"])
_WRAPPERS = frozenset(["command", "nohup", "time", "builtin"])
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_SUBSHELL_RE = re.compile(r"\$\(([^()]+)\)|`([^`]+)`")
_EXIT_CODE_RE = re.compile(r"Command exited with code (\d+)\b")
_GIT_ARG_FLAGS = frozenset(["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"])
_SYS_TMP = posixpath.normpath(tempfile.gettempdir())
_SAFE_TMP_PREFIXES = (f"{_SYS_TMP}/", "/" + "tmp/", "/private/" + "tmp/")
_SAFE_CACHE_DIRS = frozenset([".pytest_cache", ".mypy_cache", ".ruff_cache"])
_MAIN_REFS = ("main", "master", "refs/heads/main", "refs/heads/master")
SECRET_RE = re.compile(
    r"(gh[pousr]_[A-Za-z0-9_]{12,}|AIza[0-9A-Za-z\-_]{20,}|"
    r"sk-[A-Za-z0-9\-_]{16,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9\-._~+/]+=*)"
)


def _scrub(text: str, limit: int = 240) -> str:
    cleaned = SECRET_RE.sub("[REDACTED]", text.replace("\n", " ").strip())
    return cleaned[:limit] + ("..." if len(cleaned) > limit else "")


def _tokenize(cmd: str) -> list[str]:
    spaced = cmd.replace("\r\n", "\n").replace("\n", " ; ")
    try:
        lexer = shlex.shlex(spaced, posix=True, punctuation_chars=";|&()")
        lexer.whitespace = " \t"
        return list(lexer)
    except ValueError:
        return re.sub(r"([;|&\(\)])", r" \1 ", spaced).split()


def _split_segments(cmd: str, *, depth: int = 0) -> list[list[str]]:
    if depth < 3:
        for g1, g2 in _SUBSHELL_RE.findall(cmd):
            if inner := (g1 or g2):
                cmd = f"{cmd} ; {inner}"
    segments: list[list[str]] = []
    cur: list[str] = []
    for tok in _tokenize(cmd):
        if tok in _SEPARATORS or (tok and set(tok) <= {";", "|", "&"}):
            if cur:
                segments.append(cur)
                cur = []
            continue
        cur.append(tok)
    if cur:
        segments.append(cur)
    expanded: list[list[str]] = []
    for seg in segments:
        expanded.append(seg)
        if depth < 3 and (payload := _extract_shell_c(seg)):
            expanded.extend(_split_segments(payload, depth=depth + 1))
    return expanded


def _consume_env_sudo(tokens: Sequence[str], idx: int, env_vars: list[str]) -> int:
    while idx < len(tokens):
        t = tokens[idx]
        if _ENV_ASSIGN_RE.match(t):
            env_vars.append(t)
            idx += 1
        elif t in ("-u", "-C", "-S", "-g") and idx + 1 < len(tokens):
            idx += 2
        elif t.startswith("-") and t != "--":
            idx += 1
        else:
            return idx + 1 if t == "--" else idx
    return idx


def _unwrap_prefix(tokens: Sequence[str]) -> tuple[list[str], list[str]]:
    env_vars: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        base = pathlib.PurePosixPath(tok).name
        if _ENV_ASSIGN_RE.match(tok):
            env_vars.append(tok)
            idx += 1
        elif base in _WRAPPERS:
            idx += 1
        elif base in ("env", "sudo"):
            idx = _consume_env_sudo(tokens, idx + 1, env_vars)
        else:
            break
    return env_vars, list(tokens[idx:])


def _extract_shell_c(tokens: Sequence[str]) -> str | None:
    _, core = _unwrap_prefix(tokens)
    if not core or pathlib.PurePosixPath(core[0]).name not in _SHELL_BINS:
        return None
    idx = 1
    while idx < len(core):
        tok = core[idx]
        if tok in ("-o", "+o") and idx + 1 < len(core):
            idx += 2
            continue
        if tok == "--" or not tok.startswith("-"):
            return None
        if not tok.startswith("--") and "c" in tok[1:]:
            return core[idx + 1] if idx + 1 < len(core) else None
        idx += 1
    return None


def _git_subcommand_and_args(core: Sequence[str]) -> tuple[str, list[str]]:
    idx = 1
    while idx < len(core):
        tok = core[idx]
        if tok in _GIT_ARG_FLAGS and idx + 1 < len(core):
            idx += 2
        elif tok.startswith("-") and tok != "--":
            idx += 1
        else:
            return tok, list(core[idx + 1 :])
    return "", []


def _is_safe_rm_target(raw: str) -> bool:
    if not raw or raw.startswith("-") or (raw.startswith("$") and "tmp" in raw.lower()):
        return True
    norm = posixpath.normpath(raw.rstrip("/") or "/")
    if norm in ("/", ".", "..") or norm.startswith("../"):
        return False
    if norm.lstrip("./") in _SAFE_CACHE_DIRS:
        return True
    return any(norm == p.rstrip("/") or norm.startswith(p) for p in _SAFE_TMP_PREFIXES)


def _has_short_flag(args: Sequence[str], ch: str) -> bool:
    return any(a.startswith("-") and not a.startswith("--") and ch in a[1:] for a in args)


def _classify_git(core: Sequence[str]) -> tuple[str, str] | None:
    if any("core.hookspath" in tok.lower() for tok in core[1:]):
        return ("deny", "Overriding git core.hooksPath is forbidden; fix the failing hook instead.")
    sub, args = _git_subcommand_and_args(core)
    if "--no-verify" in args or (sub == "commit" and _has_short_flag(args, "n")):
        return ("deny", "Bypassing git hooks (--no-verify / -n) is forbidden; fix the check.")
    if sub == "commit" and any("co-authored-by:" in a.lower() for a in args):
        return ("deny", "Co-authored-by trailers are forbidden by repository policy.")
    if sub == "push":
        has_force = any(
            a in ("-f", "--force")
            or a.startswith("--force-with-lease")
            or (not a.startswith("-") and a.startswith("+"))
            for a in args
        )
        non_flags = [a for a in args if not a.startswith("-")]
        targets = non_flags[1:] if len(non_flags) >= 2 else []
        hits_main = any(t.lstrip("+").split(":")[-1] in _MAIN_REFS for t in targets)
        if has_force:
            return ("ask", "Irreversible force-push detected. Confirm intent and target branch.")
        if hits_main and "--delete" not in args and "-d" not in args:
            return ("ask", "Direct push targeting main/master detected. Use a feature branch PR.")
    if sub == "reset" and "--hard" in args:
        return ("ask", "Irreversible `git reset --hard` detected. Confirm before discarding work.")
    if sub == "clean" and ("--force" in args or _has_short_flag(args, "f")):
        return ("ask", "Destructive `git clean -f` detected. Confirm target directory first.")
    return None


def _classify_rm(core: Sequence[str]) -> tuple[str, str] | None:
    flags = [a for a in core[1:] if a.startswith("-") and a != "--"]
    has_rec = "--recursive" in flags or _has_short_flag([f.lower() for f in flags], "r")
    has_force = "--force" in flags or _has_short_flag(flags, "f")
    targets = [a for a in core[1:] if not a.startswith("-")]
    if (has_rec or has_force) and any(not _is_safe_rm_target(t) for t in targets):
        return ("ask", "Recursive/force delete outside /tmp detected. Confirm target path.")
    return None


def _classify_segment(seg: Sequence[str]) -> tuple[str, str] | None:
    env_vars, core = _unwrap_prefix(seg)
    if any(v.startswith("ALLOW_DIRECT_MAIN_PUSH=") for v in env_vars):
        return ("deny", "ALLOW_DIRECT_MAIN_PUSH is human-only; push a feature branch PR instead.")
    if not core:
        return None
    exe = pathlib.PurePosixPath(core[0]).name
    if exe == "pre-commit" and len(core) >= 2 and core[1] == "uninstall":
        return ("deny", "pre-commit uninstall is forbidden; fix the failing hook instead.")
    if (
        exe == "gh"
        and len(core) >= 3
        and (core[1], core[2]) in (("issue", "close"), ("pr", "merge"))
    ):
        return ("ask", "Irreversible GitHub PR/issue action detected. Confirm intent and target.")
    if exe == "git":
        return _classify_git(core)
    if exe == "rm":
        return _classify_rm(core)
    return None


def classify_command(cmd: str) -> tuple[str, str] | None:
    if not cmd.strip():
        return None
    ask_hit: tuple[str, str] | None = None
    for seg in _split_segments(cmd):
        verdict = _classify_segment(seg)
        if verdict is None:
            continue
        if verdict[0] == "deny":
            return verdict
        if ask_hit is None:
            ask_hit = verdict
    return ask_hit


def _git_out(cwd: str, *args: str) -> tuple[int, str]:
    git_exe = shutil.which("git")
    if not cwd or not os.path.isdir(cwd) or not git_exe:
        return 1, ""
    try:
        proc = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
            [git_exe, "-C", cwd, *args], capture_output=True, text=True, timeout=2, check=False
        )
        return proc.returncode, proc.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def _log_friction(
    *, tool: str, cwd: str, target: str, error: str, phase: str = "post_tool"
) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rc, out = _git_out(cwd, "rev-parse", "--show-toplevel")
    root = out.strip() if (rc == 0 and out.strip()) else cwd
    entry = {
        "ts": ts,
        "phase": phase,
        "tool": tool,
        "cwd": root,
        "target": _scrub(target, 160),
        "error": _scrub(error, 240),
    }
    with (STATE_DIR / "friction.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")


def _pause_reason(payload: dict) -> str | None:
    cwd = str(payload.get("cwd") or "")
    if not cwd and isinstance(wps := payload.get("workspacePaths"), list) and wps:
        cwd = str(wps[0])
    if cwd and (pathlib.Path(cwd) / ".agents" / "PAUSE").exists():
        return ".agents/PAUSE kill-switch is active; wait for operator to remove it."
    return None


def _extract_transcript_cmd_error(transcript_path: str) -> str:
    if not transcript_path or not os.path.isfile(transcript_path):
        return ""
    try:
        with open(transcript_path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(transcript_path) - 8192), os.SEEK_SET)
            tail = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""
    for line in reversed(tail.splitlines()):
        if m := _EXIT_CODE_RE.search(line):
            code = int(m.group(1))
            return f"Command exited with code {code}" if code != 0 else ""
    return ""


def _extract_claude_error(payload: dict) -> str:
    if err := str(payload.get("error") or "").strip():
        return err
    resp = payload.get("tool_response") or payload.get("toolUseResult")
    if isinstance(resp, dict):
        if resp.get("is_error") or resp.get("error"):
            return str(resp.get("error") or resp.get("stderr") or "tool error").strip()
        if isinstance(code := resp.get("exit_code"), int) and code != 0:
            stderr = str(resp.get("stderr") or "").strip()
            return f"exit {code}: {stderr}" if stderr else f"exit {code}"
    return ""


def _diff_by_path(cwd: str, paths: list[str]) -> tuple[dict[str, str], str]:
    by_path: dict[str, str] = {}
    rc, out = _git_out(cwd, "diff", "-U0", "HEAD", "--", *paths)
    raw_diff = out if rc == 0 else ""
    cur: str | None = None
    buf: list[str] = []
    for line in raw_diff.splitlines():
        if line.startswith("+++ b/"):
            if cur is not None:
                by_path[cur] = "\n".join(buf)
            cur, buf = line[6:].strip(), []
        elif cur is not None and line.startswith("+"):
            buf.append(line)
    if cur is not None:
        by_path[cur] = "\n".join(buf)
    for rel in paths:
        if rel not in by_path:
            fpath = pathlib.Path(cwd) / rel
            if fpath.is_file() and fpath.stat().st_size <= 65536:
                text = fpath.read_text(encoding="utf-8", errors="replace")
                by_path[rel] = "\n".join(f"+{ln}" for ln in text.splitlines())
    material = "\n".join(sorted(paths)) + "\n--\n" + raw_diff + "\n" + repr(sorted(by_path.items()))
    return by_path, hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def _record_stop_seen(key: str) -> bool:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    seen_file = STATE_DIR / "stop-seen.json"
    with (STATE_DIR / "stop-seen.lock").open("a+", encoding="utf-8") as lfh:
        fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
        try:
            seen = json.loads(seen_file.read_text(encoding="utf-8"))
            seen = seen if isinstance(seen, list) else []
        except (OSError, json.JSONDecodeError):
            seen = []
        if key in seen:
            return False
        seen_file.write_text(json.dumps([*seen, key][-100:]), encoding="utf-8")
        return True


def _uncommitted_risk_reason(payload: dict, conv_key: str) -> str | None:
    cwd = str(payload.get("cwd") or "")
    rc, status_out = _git_out(cwd, "status", "--porcelain")
    if rc != 0 or not status_out.strip():
        return None
    paths = [ln[3:].strip().split(" -> ")[-1] for ln in status_out.splitlines() if len(ln) > 3]
    diff_map, digest = _diff_by_path(cwd, paths)
    surfaces = sr.classify_paths(paths, diff_text_by_path=diff_map)
    risky = sorted(s for s in surfaces if s in sr.HIGH_RISK_SURFACES)
    if not risky or not _record_stop_seen(f"{payload.get(conv_key) or cwd}:{digest}"):
        return None
    skills = ["/adversarial-audit", *(["/state-machine-audit"] if "state_machine" in risky else [])]
    return (
        f"Uncommitted high-risk surfaces ({', '.join(risky)}) in {', '.join(paths[:4])}. "
        f"Run `just preflight`, verify via {' and '.join(skills)}, and list Unknowns."
    )


def _claude_decision(decision: str, reason: str) -> dict:
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _ag_target(args: dict) -> str:
    for key in ("CommandLine", "Command", "TargetFile", "Path"):
        if val := args.get(key):
            return str(val)
    return ""


def _eval_pre_cmd(payload: dict, tool: str, cmd: str) -> tuple[str, str] | None:
    verdict = classify_command(cmd)
    if verdict is not None:
        d, r = verdict
        _log_friction(
            tool=tool,
            cwd=str(payload.get("cwd") or ""),
            target=cmd,
            error=f"{d}: {r}",
            phase="pre_tool_blocked",
        )
    return verdict


def _handle_antigravity_pre_tool(payload: dict) -> dict:
    if pause := _pause_reason(payload):
        return {"decision": "ask", "reason": pause}
    tc = payload.get("toolCall") or {}
    tname, args = str(tc.get("name") or ""), tc.get("args") or {}
    if tname not in ("", "run_command"):
        return {"decision": "allow"}
    cmd = str(args.get("CommandLine") or args.get("Command") or "")
    verdict = _eval_pre_cmd(payload, tname or "run_command", cmd)
    return (
        {"decision": "allow"} if verdict is None else {"decision": verdict[0], "reason": verdict[1]}
    )


def _handle_antigravity_post_tool(payload: dict) -> dict:
    tc = payload.get("toolCall") or {}
    tname, args = str(tc.get("name") or ""), tc.get("args") or {}
    err = str(payload.get("error") or "").strip()
    if not err and tname == "run_command":
        err = _extract_transcript_cmd_error(str(payload.get("transcriptPath") or ""))
    if err:
        _log_friction(
            tool=tname, cwd=str(payload.get("cwd") or ""), target=_ag_target(args), error=err
        )
    return {}


def _handle_antigravity_stop(payload: dict) -> dict:
    term = payload.get("terminationReason")
    if payload.get("continuationActive") or term not in (None, "", "NO_TOOL_CALL"):
        return {}
    reason = _uncommitted_risk_reason(payload, "conversationId")
    return {"decision": "continue", "reason": reason} if reason else {}


def _handle_claude_pre_tool(payload: dict) -> dict:
    if pause := _pause_reason(payload):
        return _claude_decision("ask", pause)
    cmd = str((payload.get("tool_input") or {}).get("command") or "")
    verdict = _eval_pre_cmd(payload, str(payload.get("tool_name") or "Bash"), cmd)
    return {} if verdict is None else _claude_decision(verdict[0], verdict[1])


def _handle_claude_post_tool(payload: dict) -> dict:
    if err := _extract_claude_error(payload):
        ti = payload.get("tool_input") or {}
        tool, cwd = str(payload.get("tool_name") or ""), str(payload.get("cwd") or "")
        _log_friction(
            tool=tool,
            cwd=cwd,
            target=str(ti.get("command") or ti.get("file_path") or ""),
            error=err,
        )
    return {}


def _handle_claude_stop(payload: dict) -> dict:
    if payload.get("stop_hook_active"):
        return {}
    reason = _uncommitted_risk_reason(payload, "session_id")
    return {"decision": "block", "reason": reason} if reason else {}


_HANDLERS = {
    "antigravity-pre-tool": _handle_antigravity_pre_tool,
    "antigravity-post-tool": _handle_antigravity_post_tool,
    "antigravity-stop": _handle_antigravity_stop,
    "claude-pre-tool": _handle_claude_pre_tool,
    "claude-post-tool": _handle_claude_post_tool,
    "claude-post-tool-failure": _handle_claude_post_tool,
    "claude-stop": _handle_claude_stop,
}


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] != "--harness":
        sys.stdout.write("{}\n")
        return 0
    mode = sys.argv[2]
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
        if not isinstance(payload, dict):
            raise json.JSONDecodeError("expected object", raw, 0)
    except json.JSONDecodeError:
        msg = "Malformed PreToolUse hook JSON; refusing fail-closed."
        fallbacks = {
            "antigravity-pre-tool": {"decision": "deny", "reason": msg},
            "claude-pre-tool": _claude_decision("deny", msg),
        }
        sys.stdout.write(json.dumps(fallbacks.get(mode, {})) + "\n")
        return 0
    handler = _HANDLERS.get(mode)
    sys.stdout.write(json.dumps(handler(payload) if handler else {}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
