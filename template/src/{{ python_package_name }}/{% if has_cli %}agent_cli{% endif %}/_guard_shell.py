# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Private shell tokenization, subshell/pipe extraction, and wrapper stripping for guard.py."""

from __future__ import annotations

import posixpath
import re
import shlex
from collections.abc import Callable, Sequence
from pathlib import Path

_SHELL_SEPARATORS = frozenset(";\n\r()|&`") | {"&&", "||"}
_PIPE_SEPARATORS = frozenset({"|", "|&"})
_STMT_SEPARATORS = frozenset(";\n\r()&`") | {"&&", "||"}
_SHELL_EXECUTABLES = frozenset({"sh", "bash", "zsh", "dash", "ksh"})
_REDIRECT_OPS = frozenset({">", ">>", ">|", "&>", "&>>", "1>", "1>>", "<>"})
_WRITE_ALL_BINS = frozenset({"tee", "truncate", "rm", "unlink"})
_WRITE_DEST_BINS = frozenset({"cp", "mv", "install", "ln"})
_INPLACE_EDIT_BINS = frozenset({"sed", "perl", "ruby"})
_UV_B1 = ("-q", "--quiet", "-v", "--verbose", "--no-sync", "--isolated", "--frozen", "--locked")
_UV_B2 = ("--offline", "--no-cache", "--managed-python", "--no-managed-python", "--all-extras")
_UV_BOOL_FLAGS = frozenset((*_UV_B1, *_UV_B2, "--no-dev", "--no-default-groups"))
_UV_A1 = ("-p", "--python", "--with", "--with-editable", "--directory", "--project")
_UV_ARG_FLAGS = frozenset(
    (*_UV_A1, "--extra", "--group", "--package", "--env-file", "-C", "--from")
)
_PY_ARG_FLAGS = frozenset({"-X", "-W"})
_SHELL_ARG_FLAGS = frozenset({"-o", "+o"})
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_PY_BIN_RE = re.compile(r"^python(?:3(?:\.\d+)?)?$")
_PY_EXEC_STR_RE = re.compile(r"""(?:os\.system|subprocess\.\w+)\s*\(\s*(['"])(.+?)\1""")
_PY_WRITE_WORDS = (
    "write",
    "open(",
    "unlink",
    "replace",
    "remove",
    "rename",
    "copy",
    "move",
    "rmtree",
)


def tokenize_shell(command: str) -> list[str]:
    """Tokenize a shell string while preserving redirect, pipe, and separator operators."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";|&()`><")
        lexer.whitespace = " \t"
        return list(lexer)
    except ValueError:
        return re.sub(r"([;\n\r|&()`><])", r" \1 ", command).split()


def extract_subshells(text: str) -> list[str]:
    """Extract balanced `$(...)` and backtick command-substitution bodies from `text`."""
    found: list[str] = []
    idx = 0
    n = len(text)
    while idx < n:
        ch = text[idx]
        if ch == "\\":
            idx += 2
            continue
        if ch == "$" and idx + 1 < n and text[idx + 1] == "(":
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
        left = unwrap_prefix(stages[idx])
        right = unwrap_prefix(stages[idx + 1])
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
    core = unwrap_prefix(tokens)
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
    nested = [*extract_subshells(command), *_extract_piped_shell_inputs(raw_tokens)]
    for tok in raw_tokens:
        nested.extend(extract_subshells(tok))
    for seg in segments:
        nested.extend(_extract_herestring_payloads(seg))
        if py_snip := _extract_python_c_snippet(unwrap_prefix(seg)):
            nested.extend(m.group(2) for m in _PY_EXEC_STR_RE.finditer(py_snip))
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


_WRAPPER_FLAGS: dict[str, tuple[set[str], set[str]]] = {
    "env": ({"-u", "-C", "-S"}, {"-i", "-0", "-v"}),
    "sudo": ({"-u", "-g", "-C"}, {"-n", "-E", "-H", "-s"}),
    "exec": ({"-a"}, {"-c", "-l"}),
    "nice": ({"-n"}, set()),
    "stdbuf": ({"-i", "-o", "-e"}, set()),
}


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
            tokens, idx + 1, {"-k", "-s"}, {"-v", "--foreground", "--preserve-status"}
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
            and not _PY_BIN_RE.match(Path(tokens[idx + 1]).name)
        ):
            idx += 2
        else:
            idx += 1
    return idx


def unwrap_uv(tokens: Sequence[str], cli_names: set[str]) -> list[str]:
    """Unwrap `uv run ...`, `uv tool run ...`, and `uvx ...` invocations."""
    core = unwrap_prefix(tokens)
    if not core:
        return []
    head = Path(core[0]).name
    if head == "uvx":
        j = _skip_uv_args(core, 1, cli_names)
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
    """Extract `<script>` from `sh -c <script>` / `bash -lc <script>` invocations."""
    core = unwrap_prefix(tokens)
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


def _extract_python_c_snippet(core: Sequence[str]) -> str | None:
    if not core or not _PY_BIN_RE.match(Path(core[0]).name):
        return None
    for idx, tok in enumerate(core[1:], start=1):
        if tok == "--" or not tok.startswith("-"):
            return None
        if tok == "-c" or (not tok.startswith("--") and tok.endswith("c")):
            return core[idx + 1] if idx + 1 < len(core) else ""
    return None


def _target_dir_candidates(args: Sequence[str]) -> list[str]:
    targets: list[str] = []
    for idx, tok in enumerate(args):
        if tok in ("-t", "--target-directory") and idx + 1 < len(args):
            targets.append(args[idx + 1])
        elif tok.startswith("--target-directory="):
            targets.append(tok.split("=", 1)[1])
        elif tok.startswith("-t") and not tok.startswith("--") and len(tok) > 2:
            targets.append(tok[2:])
    return targets


def _check_redirect_tokens(
    tokens: Sequence[str],
    matcher: Callable[[str], str | None],
) -> str | None:
    for idx, tok in enumerate(tokens):
        target: str | None = None
        if tok in _REDIRECT_OPS and idx + 1 < len(tokens):
            target = tokens[idx + 1]
        elif tok.startswith((">>", ">")) and len(tok) > 1 and tok not in _REDIRECT_OPS:
            target = tok.lstrip(">|&")
        if target and (hit := matcher(target)) is not None:
            return f"refused shell redirect to protected path '{hit}' ({target})"
    return None


def _has_inplace_flag(args: Sequence[str]) -> bool:
    return any(
        a == "--in-place"
        or a.startswith("--in-place=")
        or (a.startswith("-") and not a.startswith("--") and "i" in a[1:])
        for a in args
    )


def _check_python_c_mutation(core: Sequence[str], protected: Sequence[str]) -> str | None:
    snippet = _extract_python_c_snippet(core)
    if snippet is None or not any(w in snippet for w in _PY_WRITE_WORDS):
        return None
    for entry in protected:
        norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/"))
        if norm and norm in snippet:
            return f"refused inline python mutation referencing protected path '{entry}'"
    return None


def _first_match(
    cands: Sequence[str], matcher: Callable[[str], str | None], verb: str
) -> str | None:
    for cand in cands:
        if (hit := matcher(cand)) is not None:
            return f"refused `{verb}` mutation of protected path '{hit}' ({cand})"
    return None


def check_shell_protected_writes(
    tokens: Sequence[str],
    protected: Sequence[str],
    cli_names: set[str],
    matcher: Callable[[str], str | None],
) -> str | None:
    """Return a denial reason if `tokens` mutates, deletes, links, or redirects protected paths."""
    if not protected or not tokens:
        return None
    if redir := _check_redirect_tokens(tokens, matcher):
        return redir
    core = unwrap_uv(tokens, cli_names)
    if not core:
        return None
    exe = Path(core[0]).name
    rest = core[1:]
    non_flags = [a for a in rest if not a.startswith("-")]
    if exe in _WRITE_ALL_BINS:
        return _first_match(non_flags, matcher, exe)
    if exe in _WRITE_DEST_BINS:
        tdirs = _target_dir_candidates(rest)
        return _first_match(tdirs if tdirs else non_flags[-1:], matcher, exe)
    if exe == "dd":
        dd_targets = [arg[3:] for arg in rest if arg.startswith("of=")]
        return _first_match(dd_targets, matcher, "dd")
    if exe in _INPLACE_EDIT_BINS and _has_inplace_flag(rest):
        return _first_match(non_flags, matcher, f"{exe} -i")
    return _check_python_c_mutation(core, protected)
