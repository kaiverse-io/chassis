# CHASSIS-OWNED (has_cli): stamped by chassis — extend via product slots, do not edit here.
"""Private shell write/redirect/in-place/python-c mutation checks for agent_cli.guard."""

from __future__ import annotations

import ast
import posixpath
import re
from collections.abc import Callable, Sequence
from pathlib import Path

_REDIRECT_OPS = frozenset({">", ">>", ">|", "&>", "&>>", "1>", "1>>", "<>"})
_WRITE_ALL_BINS = frozenset({"tee", "truncate", "rm", "unlink"})
_WRITE_DEST_BINS = frozenset({"cp", "mv", "install", "ln"})
_INPLACE_EDIT_BINS = frozenset({"sed", "perl", "ruby", "awk", "gawk"})
_DEST_VAL_FLAGS: dict[str, frozenset[str]] = {
    "cp": frozenset({"-S", "--suffix", "-t", "--target-directory", "--preserve", "--reflink"}),
    "mv": frozenset({"-S", "--suffix", "-t", "--target-directory"}),
    "ln": frozenset({"-S", "--suffix", "-t", "--target-directory"}),
    "install": frozenset(
        {
            "-S",
            "--suffix",
            "-t",
            "--target-directory",
            "-m",
            "--mode",
            "-o",
            "--owner",
            "-g",
            "--group",
        }
    ),
}
_PY_ARG_FLAGS = frozenset({"-X", "-W"})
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
    "truncate",
    "chmod",
    "symlink",
    "link",
    "touch",
    "makedirs",
    "mkdir",
)


def extract_python_c_snippet(core: Sequence[str]) -> str | None:
    """Extract Python source passed via `-c` (skipping `-W`/`-X` flags and attached `-c...`)."""
    if not core or not _PY_BIN_RE.match(Path(core[0]).name):
        return None
    idx = 1
    while idx < len(core):
        tok = core[idx]
        if tok == "--" or not tok.startswith("-"):
            return None
        if tok in _PY_ARG_FLAGS and idx + 1 < len(core):
            idx += 2
            continue
        if tok == "-c":
            return core[idx + 1] if idx + 1 < len(core) else ""
        if tok.startswith("-c") and len(tok) > 2:
            return tok[2:]
        if not tok.startswith("--") and "c" in tok[1:]:
            pos = tok.find("c")
            return (
                tok[pos + 1 :]
                if pos + 1 < len(tok)
                else (core[idx + 1] if idx + 1 < len(core) else "")
            )
        idx += 1
    return None


def _fold_str_expr(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _fold_str_expr(node.left), _fold_str_expr(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def extract_python_exec_payloads(snippet: str) -> list[str]:
    """Extract shell/command strings passed to os.system or subprocess.* in Python -c code."""
    payloads = [m.group(2) for m in _PY_EXEC_STR_RE.finditer(snippet)]
    try:
        tree = ast.parse(snippet)
    except SyntaxError:
        return payloads
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        first = node.args[0]
        if (folded := _fold_str_expr(first)) is not None:
            payloads.append(folded)
        elif isinstance(first, ast.List | ast.Tuple):
            parts = [_fold_str_expr(elt) for elt in first.elts]
            if parts and all(p is not None for p in parts):
                payloads.append(" ".join(str(p) for p in parts))
    return payloads


def _folded_strings_in_snippet(snippet: str) -> list[str]:
    try:
        tree = ast.parse(snippet)
    except SyntaxError:
        return [snippet]
    found: list[str] = [snippet]
    for node in ast.walk(tree):
        if (folded := _fold_str_expr(node)) is not None:
            found.append(folded)
    return found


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


def _dest_positionals(exe: str, args: Sequence[str]) -> list[str]:
    val_flags = _DEST_VAL_FLAGS.get(exe, frozenset())
    pos: list[str] = []
    after_dd = False
    idx = 0
    while idx < len(args):
        tok = args[idx]
        if after_dd:
            pos.append(tok)
            idx += 1
            continue
        if tok == "--":
            after_dd = True
            idx += 1
            continue
        if tok in val_flags and idx + 1 < len(args):
            idx += 2
            continue
        if tok.startswith("-"):
            idx += 1
            continue
        pos.append(tok)
        idx += 1
    return pos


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
    for idx, arg in enumerate(args):
        if arg == "--in-place" or arg.startswith("--in-place="):
            return True
        if arg.startswith("-") and not arg.startswith("--") and "i" in arg[1:]:
            return True
        if arg == "-i" and idx + 1 < len(args) and "inplace" in args[idx + 1]:
            return True
    return False


def _check_python_c_mutation(core: Sequence[str], protected: Sequence[str]) -> str | None:
    snippet = extract_python_c_snippet(core)
    if snippet is None:
        return None
    low = snippet.lower()
    if not any(w in low for w in _PY_WRITE_WORDS):
        return None
    candidates = [s.lower() for s in _folded_strings_in_snippet(snippet)]
    for entry in protected:
        norm = posixpath.normpath(entry.strip().replace("\\", "/").lstrip("./").rstrip("/")).lower()
        if norm and any(norm in cand for cand in candidates):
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
    unwrap_fn: Callable[[Sequence[str], set[str]], list[str]],
) -> str | None:
    """Return a denial reason if `tokens` mutates, deletes, links, or redirects protected paths."""
    if not protected or not tokens:
        return None
    if redir := _check_redirect_tokens(tokens, matcher):
        return redir
    core = unwrap_fn(tokens, cli_names)
    if not core:
        return None
    exe = Path(core[0]).name
    rest = core[1:]
    if exe in _WRITE_ALL_BINS:
        return _first_match([a for a in rest if not a.startswith("-")], matcher, exe)
    if exe in _WRITE_DEST_BINS:
        tdirs = _target_dir_candidates(rest)
        pos = _dest_positionals(exe, rest)
        is_install_dir = exe == "install" and any(
            a == "-d"
            or a == "--directory"
            or (a.startswith("-") and not a.startswith("--") and "d" in a[1:])
            for a in rest
        )
        if exe == "mv" or is_install_dir:
            return _first_match([*tdirs, *pos], matcher, exe)
        cands = [*tdirs, *pos] if tdirs else pos[-1:]
        return _first_match(cands, matcher, exe)
    if exe == "dd":
        dd_targets = [arg[3:] for arg in rest if arg.startswith("of=")]
        return _first_match(dd_targets, matcher, "dd")
    if exe in _INPLACE_EDIT_BINS and _has_inplace_flag(rest):
        return _first_match([a for a in rest if not a.startswith("-")], matcher, f"{exe} -i")
    return _check_python_c_mutation(core, protected)
