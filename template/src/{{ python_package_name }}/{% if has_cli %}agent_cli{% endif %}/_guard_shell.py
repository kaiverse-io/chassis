# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Private shell tokenization, subshell/pipe extraction, and wrapper stripping for guard.py."""

from __future__ import annotations

import re
import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

from ._guard_writes import (
    check_shell_protected_writes as _check_writes_impl,
)
from ._guard_writes import (
    extract_python_c_snippet,
    extract_python_exec_payloads,
)

_SHELL_SEPARATORS = frozenset(";\n\r()|&`") | {"&&", "||"}
_PIPE_SEPARATORS = frozenset({"|", "|&"})
_STMT_SEPARATORS = frozenset(";\n\r()&`") | {"&&", "||"}
_SHELL_EXECUTABLES = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_UV_B1 = ("-q", "--quiet", "-v", "--verbose", "--no-sync", "--isolated", "--frozen", "--locked")
_UV_B2 = ("--offline", "--no-cache", "--managed-python", "--no-managed-python", "--all-extras")
_UV_BOOL_FLAGS = frozenset((*_UV_B1, *_UV_B2, "--no-dev", "--no-default-groups"))
_UV_A1 = ("-p", "--python", "--with", "--with-editable", "--directory", "--project")
_UV_ARG_FLAGS = frozenset(
    (*_UV_A1, "--extra", "--group", "--package", "--env-file", "-C", "--from")
)
_PY_ARG_FLAGS = frozenset({"-X", "-W"})
_SHELL_ARG_FLAGS = frozenset({"-o", "+o", "-O", "+O"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_PY_BIN_RE = re.compile(r"^python(?:3(?:\.\d+)?)?$")
_PUNCT_SPLIT_RE = re.compile(r"(<<<|&&|\|\||>>|>\||&>>|&>|1>>|1>|<>|[;\n\r|&()`<>])")
_ANSI_C_ESC = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "'": "'", '"': '"'}
_WRAPPER_FLAGS: dict[str, tuple[set[str], set[str]]] = {
    "env": ({"-u", "--unset", "-C", "--chdir"}, {"-i", "-0", "-v", "--ignore-environment"}),
    "sudo": ({"-u", "--user", "-g", "--group", "-C"}, {"-n", "-E", "-H", "-s"}),
    "exec": ({"-a"}, {"-c", "-l"}),
    "nice": ({"-n", "--adjustment"}, set()),
    "stdbuf": ({"-i", "--input", "-o", "--output", "-e", "--error"}, set()),
}


def _consume_ansi_c_escape(command: str, idx: int, n: int) -> tuple[str, int]:
    nxt = command[idx + 1]
    if nxt == "x" and idx + 3 < n:
        try:
            return chr(int(command[idx + 2 : idx + 4], 16)), idx + 4
        except ValueError:
            pass
    if nxt == "u" and idx + 5 < n:
        try:
            return chr(int(command[idx + 2 : idx + 6], 16)), idx + 6
        except ValueError:
            pass
    return _ANSI_C_ESC.get(nxt, nxt), idx + 2


def _decode_ansi_c_quotes(command: str) -> str:
    if "$'" not in command:
        return command
    out: list[str] = []
    idx, n = 0, len(command)
    while idx < n:
        if command[idx : idx + 2] == "$'":
            idx += 2
            buf: list[str] = []
            while idx < n and command[idx] != "'":
                if command[idx] == "\\" and idx + 1 < n:
                    ch, idx = _consume_ansi_c_escape(command, idx, n)
                    buf.append(ch)
                else:
                    buf.append(command[idx])
                    idx += 1
            if idx < n and command[idx] == "'":
                idx += 1
            out.append("'" + "".join(buf).replace("'", "'\\''") + "'")
            continue
        out.append(command[idx])
        idx += 1
    return "".join(out)


def _split_merged_token(tok: str) -> list[str]:
    if not tok or not any(ch in tok for ch in ";|&()`<>"):
        return [tok]
    if all(ch in ";|&()`<>" for ch in tok):
        parts = [p for p in _PUNCT_SPLIT_RE.split(tok) if p and not p.isspace()]
        return parts or [tok]
    return [tok]


def tokenize_shell(command: str) -> list[str]:
    """Tokenize a shell string while decoding ANSI-C quotes and splitting merged operators."""
    decoded = _decode_ansi_c_quotes(command)
    try:
        lexer = shlex.shlex(decoded, posix=True, punctuation_chars=";|&()`><")
        lexer.whitespace = " \t"
        raw = list(lexer)
    except ValueError:
        raw = _PUNCT_SPLIT_RE.sub(r" \1 ", decoded).split()
    tokens: list[str] = []
    for tok in raw:
        tokens.extend(_split_merged_token(tok))
    return tokens


def extract_subshells(text: str) -> list[str]:
    """Extract balanced `$(...)`, `>(...)`, `<(...)`, and backtick substitutions from `text`."""
    found: list[str] = []
    idx = 0
    n = len(text)
    while idx < n:
        ch = text[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch in ("$", ">", "<") and idx + 1 < n and text[idx + 1] == "(":
            body, idx = _consume_dollar_parens(text, idx + 2)
            if body.strip():
                found.append(body)
            continue
        if ch == "`":
            body, idx = _consume_backticks(text, idx + 1)
            if body.strip():
                found.append(body)
            continue
        idx += 1
    return found


def _consume_dollar_parens(text: str, start: int) -> tuple[str, int]:
    depth = 1
    idx = start
    quote: str | None = None
    while idx < len(text) and depth > 0:
        ch = text[idx]
        if ch == "\\" and quote != "'":
            idx += 2
            continue
        if quote is not None:
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start:idx], idx + 1
        idx += 1
    return text[start:idx], idx


def _consume_backticks(text: str, start: int) -> tuple[str, int]:
    idx = start
    buf: list[str] = []
    while idx < len(text):
        ch = text[idx]
        if ch == "\\" and idx + 1 < len(text) and text[idx + 1] in ("`", "\\", "$"):
            buf.append(text[idx + 1])
            idx += 2
            continue
        if ch == "`":
            return "".join(buf), idx + 1
        buf.append(ch)
        idx += 1
    return "".join(buf), idx


def _match_split_string_flag(tokens: Sequence[str], j: int) -> str | None:
    tok = tokens[j]
    if tok in ("-S", "--split-string") and j + 1 < len(tokens):
        return tokens[j + 1]
    if tok.startswith("--split-string="):
        return tok.split("=", 1)[1]
    if tok.startswith("-") and not tok.startswith("--") and "S" in tok[1:]:
        pos = tok.index("S", 1)
        if pos + 1 < len(tok):
            return tok[pos + 1 :]
        if j + 1 < len(tokens):
            return tokens[j + 1]
    return None


def _extract_env_split_string(tokens: Sequence[str]) -> str | None:
    idx = 0
    while idx < len(tokens) and _ENV_ASSIGN_RE.match(tokens[idx]):
        idx += 1
    if idx >= len(tokens) or Path(tokens[idx]).name != "env":
        return None
    j = idx + 1
    while j < len(tokens):
        tok = tokens[j]
        if tok == "--":
            return None
        if tok in ("-u", "--unset", "-C", "--chdir") and j + 1 < len(tokens):
            j += 2
            continue
        if tok.startswith(("-u", "-C")) and len(tok) > 2:
            j += 1
            continue
        if (val := _match_split_string_flag(tokens, j)) is not None:
            return val
        if tok.startswith("-"):
            j += 1
            continue
        return None
    return None


def _extract_piped_shell_inputs(tokens: Sequence[str]) -> list[str]:
    stages: list[list[str]] = []
    cur: list[str] = []
    for tok in tokens:
        if tok in _STMT_SEPARATORS or (tok and set(tok) <= {";", "&"}):
            if cur:
                stages.append(cur)
                cur = []
        elif tok in _PIPE_SEPARATORS:
            stages.append(cur)
            cur = []
        else:
            cur.append(tok)
    if cur:
        stages.append(cur)

    payloads: list[str] = []
    for idx in range(len(stages) - 1):
        left = unwrap_uv(stages[idx], set())
        right = unwrap_uv(stages[idx + 1], set())
        if (
            left
            and right
            and Path(right[0]).name in _SHELL_EXECUTABLES
            and Path(left[0]).name in ("echo", "printf")
        ):
            args = [a for a in left[1:] if not a.startswith("-")]
            if args:
                payloads.append(" ".join(args))
    return payloads


def _extract_herestring_payloads(tokens: Sequence[str]) -> list[str]:
    core = unwrap_uv(tokens, set())
    if not core or Path(core[0]).name not in _SHELL_EXECUTABLES:
        return []
    return [
        tokens[idx + 1] for idx, tok in enumerate(tokens) if tok == "<<<" and idx + 1 < len(tokens)
    ]


def _collect_nested_payloads(
    command: str,
    raw_tokens: Sequence[str],
    segments: Sequence[Sequence[str]],
) -> list[str]:
    decoded = _decode_ansi_c_quotes(command)
    nested = [*extract_subshells(decoded), *_extract_piped_shell_inputs(raw_tokens)]
    for tok in raw_tokens:
        nested.extend(extract_subshells(tok))
    for seg in segments:
        nested.extend(_extract_herestring_payloads(seg))
        if env_s := _extract_env_split_string(seg):
            nested.append(env_s)
        core = unwrap_uv(seg, set())
        if core and Path(core[0]).name == "eval" and len(core) > 1:
            nested.append(" ".join(core[1:]))
        if py_snip := extract_python_c_snippet(core):
            nested.extend(extract_python_exec_payloads(py_snip))
    return nested


def split_segments(command: str, *, depth: int = 0) -> list[list[str]]:
    """Split a shell command into atomic token segments, expanding subshells and piped shells."""
    raw_tokens = tokenize_shell(command)
    segments: list[list[str]] = []
    current: list[str] = []
    for tok in raw_tokens:
        if tok in _SHELL_SEPARATORS or (tok and set(tok) <= {";", "|", "&"}):
            if current:
                segments.append(current)
                current = []
            continue
        current.append(tok)
    if current:
        segments.append(current)
    if depth < 4:
        for inner in _collect_nested_payloads(command, raw_tokens, segments):
            segments.extend(split_segments(inner, depth=depth + 1))
    return segments


def _skip_flag_run(
    tokens: Sequence[str], idx: int, arg_flags: set[str], bool_flags: set[str]
) -> int:
    while idx < len(tokens):
        tok = tokens[idx]
        if tok == "--":
            return idx + 1
        if _ENV_ASSIGN_RE.match(tok) or tok in bool_flags or ("=" in tok and tok.startswith("-")):
            idx += 1
        elif tok in arg_flags and idx + 1 < len(tokens):
            idx += 2
        elif tok.startswith("-"):
            idx += 1
        else:
            break
    return idx


def _step_prefix(tokens: Sequence[str], idx: int) -> int | None:
    tok = tokens[idx]
    base = Path(tok).name
    if _ENV_ASSIGN_RE.match(tok) or base == "nohup":
        return idx + 1
    if spec := _WRAPPER_FLAGS.get(base):
        return _skip_flag_run(tokens, idx + 1, spec[0], spec[1])
    if base in ("command", "time"):
        if idx + 1 < len(tokens) and tokens[idx + 1] in ("-v", "-V"):
            return None
        return _skip_flag_run(tokens, idx + 1, set(), {"-p"})
    if base == "timeout":
        j = _skip_flag_run(
            tokens,
            idx + 1,
            {"-k", "--kill-after", "-s", "--signal"},
            {"-v", "--foreground", "--preserve-status"},
        )
        return (j + 1) if j < len(tokens) else j
    return None


def unwrap_prefix(tokens: Sequence[str]) -> list[str]:
    """Peel env assignments and execution wrappers (`env`, `sudo`, `command -p`, `timeout`)."""
    idx = 0
    while idx < len(tokens):
        nxt = _step_prefix(tokens, idx)
        if nxt is None:
            break
        idx = nxt
    return list(tokens[idx:])


def _skip_uv_args(tokens: Sequence[str], idx: int, cli_names: set[str]) -> int:
    while idx < len(tokens) and tokens[idx].startswith("-"):
        tok = tokens[idx]
        if tok == "--":
            return idx + 1
        if "=" in tok or tok in _UV_BOOL_FLAGS:
            idx += 1
        elif (tok in _UV_ARG_FLAGS and idx + 1 < len(tokens)) or (
            idx + 1 < len(tokens)
            and not tokens[idx + 1].startswith("-")
            and Path(tokens[idx + 1]).name not in cli_names
            and Path(tokens[idx + 1]).name not in _SHELL_EXECUTABLES
            and not _PY_BIN_RE.match(Path(tokens[idx + 1]).name)
        ):
            idx += 2
        else:
            idx += 1
    return idx


def unwrap_uv(tokens: Sequence[str], cli_names: set[str]) -> list[str]:
    """Unwrap `uv run ...`, `uv tool run ...`, `uvx ...`, and `pipx run ...` invocations."""
    core = unwrap_prefix(tokens)
    if not core:
        return []
    head = Path(core[0]).name
    if head == "uvx":
        j = _skip_uv_args(core, 1, cli_names)
        return list(core[j:]) if j < len(core) else []
    if head == "pipx" and len(core) >= 2 and core[1] == "run":
        j = _skip_uv_args(core, 2, cli_names)
        return list(core[j:]) if j < len(core) else []
    if head == "uv" and len(core) >= 2 and core[1] == "run":
        j = _skip_uv_args(core, 2, cli_names)
        return list(core[j:]) if j < len(core) else []
    if head == "uv" and len(core) >= 3 and core[1] == "tool" and core[2] == "run":
        j = _skip_uv_args(core, 3, cli_names)
        return list(core[j:]) if j < len(core) else []
    return core


def strip_cli_wrappers(tokens: Sequence[str], cli_names: set[str]) -> list[str] | None:
    """Return remaining argv tokens when `tokens` invokes one of `cli_names`, else None."""
    core = unwrap_uv(tokens, cli_names)
    if not core:
        return None
    head = Path(core[0]).name
    if head in cli_names:
        return list(core[1:])
    if _PY_BIN_RE.match(head):
        return _strip_python_module(core, 0, cli_names)
    return None


def _strip_python_module(tokens: Sequence[str], idx: int, cli_names: set[str]) -> list[str] | None:
    j = idx + 1
    while j < len(tokens):
        tok = tokens[j]
        if tok == "-m" and j + 1 < len(tokens):
            mod = tokens[j + 1].split(".", 1)[0]
            return list(tokens[j + 2 :]) if mod in cli_names else None
        if tok.startswith("-m") and not tok.startswith("--") and len(tok) > 2:
            mod = tok[2:].split(".", 1)[0]
            return list(tokens[j + 1 :]) if mod in cli_names else None
        if not tok.startswith("-") or tok == "--":
            return None
        j += 2 if (tok in _PY_ARG_FLAGS and j + 1 < len(tokens)) else 1
    return None


def extract_shell_c_payload(tokens: Sequence[str]) -> str | None:
    """Extract `<script>` from `sh -c <script>` / `bash -lc <script>` / `uv run sh -c`."""
    core = unwrap_uv(tokens, set())
    if not core or Path(core[0]).name not in _SHELL_EXECUTABLES:
        return None
    idx = 1
    while idx < len(core):
        tok = core[idx]
        if tok in _SHELL_ARG_FLAGS and idx + 1 < len(core):
            idx += 2
            continue
        if tok == "--" or not tok.startswith("-"):
            return None
        if not tok.startswith("--") and "c" in tok[1:]:
            return core[idx + 1] if idx + 1 < len(core) else None
        idx += 1
    return None


def check_shell_protected_writes(
    tokens: Sequence[str],
    protected: Sequence[str],
    cli_names: set[str],
    matcher: Callable[[str], str | None],
) -> str | None:
    """Return a denial reason if `tokens` mutates, deletes, links, or redirects protected paths."""
    return _check_writes_impl(tokens, protected, cli_names, matcher, unwrap_uv)
