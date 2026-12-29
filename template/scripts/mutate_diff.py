#!/usr/bin/env python3
"""Zero-dependency diff-scoped AST mutation gate to expose coverage-theatre tests."""

from __future__ import annotations

import argparse
import ast
import copy
import functools
import importlib.util
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_SECRET_ENV_RE = re.compile(
    r"(?i)TOKENS?(?:_|$)|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|ACCESS_KEY|PRIVATE_KEY|COOKIE"
    r"|(?:^|_)O?AUTH(?:_|$)"
)
_CMP_SWAPS: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
}
_BOOL_SWAPS: dict[type[ast.boolop], type[ast.boolop]] = {
    ast.And: ast.Or,
    ast.Or: ast.And,
}
_CACHE_DIRS = frozenset({".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__"})
_LEFT_OUT_ENV = "MUTATE_DIFF_LEFT_OUT"


@dataclass(frozen=True)
class Mutant:
    rel_path: str
    lineno: int
    description: str
    mutated_source: str


class PytestExecutionError(RuntimeError):
    """Raised when pytest fails to collect/execute rather than failing an assertion."""


def _resolve_bin(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"required executable not found on PATH: {name}")
    return path


def _select_python(root: Path) -> str:
    if importlib.util.find_spec("pytest") is not None:
        return sys.executable
    vpy = root / ".venv" / "bin" / "python"
    if vpy.is_file():
        return str(vpy)
    return sys.executable


def _load_min_score(root: Path) -> float:
    pyproject = root / "pyproject.toml"
    if not pyproject.is_file():
        return 0.75
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    pkg = str(data.get("project", {}).get("name", "")).strip().replace("-", "_")
    cfg = data.get("tool", {}).get(pkg, {}).get("anti_slop", {}) if pkg else {}
    raw = cfg.get("min_diff_mutation_score", 0.75)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"invalid min_diff_mutation_score: {raw!r} (expected float in (0, 1])")
    score = float(raw)
    if not math.isfinite(score) or not (0.0 < score <= 1.0):
        raise ValueError(
            f"invalid min_diff_mutation_score: {raw!r} (expected finite float in (0, 1])"
        )
    return score


def _add_untracked_src_lines(
    root: Path, git_exe: str, changed: dict[str, set[int]], targets: tuple[str, ...] = ("src",)
) -> None:
    cmd = [git_exe, "-C", str(root), "ls-files", "--others", "--exclude-standard", "-z", "--"]
    untracked = subprocess.run([*cmd, *targets], capture_output=True, check=False)  # noqa: S603 -- git resolved via shutil.which
    if untracked.returncode != 0:
        return
    for raw in untracked.stdout.split(b"\x00"):
        if not raw:
            continue
        rel = raw.decode("utf-8", errors="replace")
        fpath = root / rel
        if rel.endswith(".py") and fpath.is_file():
            nlines = len(fpath.read_text(encoding="utf-8", errors="replace").splitlines())
            if nlines > 0:
                changed.setdefault(rel, set()).update(range(1, nlines + 1))


def changed_lines_by_file(
    root: Path, base_ref: str, *, targets: tuple[str, ...] = ("src",)
) -> dict[str, set[int]]:
    git_exe = _resolve_bin("git")
    cmd = [git_exe, "-c", "core.quotepath=false", "-C", str(root), "diff", "-U0", "-M", "--text"]
    cmd += ["--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/", base_ref, "--"]
    res = subprocess.run([*cmd, *targets], capture_output=True, text=True, check=False)  # noqa: S603 -- git resolved via shutil.which
    if res.returncode != 0:
        detail = res.stderr.strip() or f"git diff exit code {res.returncode}"
        raise RuntimeError(f"failed to diff {targets} against {base_ref!r}: {detail}")
    changed: dict[str, set[int]] = {}
    current: str | None = None
    for line in res.stdout.splitlines():
        if line.startswith("diff --git "):
            current = None
        elif line.startswith("+++ b/"):
            rel = line[6:].strip()
            current = rel if rel.endswith(".py") else None
        elif current and (m := _HUNK_RE.match(line)):
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) is not None else 1
            if count > 0:
                changed.setdefault(current, set()).update(range(start, start + count))
            else:
                changed.setdefault(current, set()).add(max(1, start))
    _add_untracked_src_lines(root, git_exe, changed, targets)
    return changed


def _annotation_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        anns: list[ast.AST] = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is not None:
            anns.append(node.returns)
        elif isinstance(node, (ast.arg, ast.AnnAssign)) and node.annotation is not None:
            anns.append(node.annotation)
        for ann in anns:
            ids.update(id(sub) for sub in ast.walk(ann))
    return ids


def generate_mutants(rel_path: str, source: str, lines: set[int], *, cap: int) -> list[Mutant]:
    tree = ast.parse(source, filename=rel_path)
    ann_ids = _annotation_node_ids(tree)
    nodes = list(ast.walk(tree))
    mutants: list[Mutant] = []
    for idx, node in enumerate(nodes):
        if id(node) in ann_ids:
            continue
        lineno = getattr(node, "lineno", -1)
        end_lineno = getattr(node, "end_lineno", lineno) or lineno
        if lineno <= 0 or not any(lineno <= ln <= end_lineno for ln in lines):
            continue
        variant = _mutate_at_index(tree, idx)
        if variant is None:
            continue
        desc, new_tree = variant
        ast.fix_missing_locations(new_tree)
        mutants.append(
            Mutant(
                rel_path=rel_path,
                lineno=lineno,
                description=desc,
                mutated_source=ast.unparse(new_tree) + "\n",
            )
        )
        if len(mutants) >= cap:
            break
    return mutants


def _mutate_at_index(tree: ast.Module, target_idx: int) -> tuple[str, ast.Module] | None:
    cloned = copy.deepcopy(tree)
    target = list(ast.walk(cloned))[target_idx]
    if isinstance(target, ast.Compare) and len(target.ops) == 1:
        op_cls = type(target.ops[0])
        if op_cls in _CMP_SWAPS:
            new_cls = _CMP_SWAPS[op_cls]
            target.ops[0] = new_cls()
            return f"{op_cls.__name__} -> {new_cls.__name__}", cloned
    if isinstance(target, ast.BoolOp):
        b_cls = type(target.op)
        if b_cls in _BOOL_SWAPS:
            nb_cls = _BOOL_SWAPS[b_cls]
            target.op = nb_cls()
            return f"{b_cls.__name__} -> {nb_cls.__name__}", cloned
    if isinstance(target, ast.Constant) and isinstance(target.value, bool):
        old = target.value
        target.value = not old
        return f"{old} -> {not old}", cloned
    if (
        isinstance(target, ast.Return)
        and target.value is not None
        and not (isinstance(target.value, ast.Constant) and target.value.value is None)
    ):
        target.value = ast.Constant(value=None)
        return "return value -> return None", cloned
    return None


def _scrubbed_test_env(extra_pythonpath: Path | None = None) -> dict[str, str]:
    """Copy the environment for pytest subprocesses without credential-named variables."""
    env = {k: v for k, v in os.environ.items() if not _SECRET_ENV_RE.search(k)}
    # [Why: tests/ is a link, so cached bytecode would land in the real repository]
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_pythonpath is not None:
        inherited = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(extra_pythonpath), inherited)))
    return env


def _mirror_repo(root: Path, dst: Path) -> Path:
    """Shape dst like root: a real copy of src/, links to the other top-level entries."""
    for entry in root.iterdir():
        if entry.name != "src" and entry.name not in _CACHE_DIRS:
            (dst / entry.name).symlink_to(entry.absolute(), target_is_directory=entry.is_dir())
    ignore = shutil.ignore_patterns("__pycache__", "*.py[cod]")
    return Path(shutil.copytree(root / "src", dst / "src", ignore=ignore))


def _summary_lines(stdout: str) -> list[str]:
    """The FAILED and ERROR lines of pytest's last short test summary."""
    lines = stdout.splitlines()
    marks = [i for i, ln in enumerate(lines) if "short test summary info" in ln]
    summary = lines[marks[-1] :] if marks else []
    return [ln for ln in summary if ln.startswith(("FAILED ", "ERROR "))]


def _summary_ids(stdout: str) -> tuple[str, ...]:
    ids = (ln.split(" ", 1)[1].split(" - ", 1)[0].strip() for ln in _summary_lines(stdout))
    return tuple(dict.fromkeys(i for i in ids if "::" in i))


def pytest_collection_modifyitems(items: list[Any]) -> None:
    """Pytest hook, active under -p: drop exactly the ids that _leave_out named."""
    left_out = os.environ.get(_LEFT_OUT_ENV, "").split("\n")
    items[:] = [item for item in items if item.nodeid not in left_out]


def _leave_out(env: dict[str, str], left_out: tuple[str, ...]) -> list[str]:
    """Load this file as a pytest plugin, because --deselect also drops longer names."""
    if not left_out:
        return []
    env[_LEFT_OUT_ENV] = "\n".join(left_out)
    scripts = str(Path(__file__).resolve().parent)
    env["PYTHONPATH"] = os.pathsep.join((env["PYTHONPATH"], scripts))
    return ["-p", Path(__file__).stem]


def _run_pytest(
    cmd: list[str], cwd: Path, env: dict[str, str], timeout_s: float
) -> subprocess.CompletedProcess[str] | None:
    """Run pytest; the result is None when it times out."""
    try:
        return subprocess.run(  # noqa: S603 -- argv list, shell=False
            cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout_s, check=False
        )
    except subprocess.TimeoutExpired:
        return None


def _baseline_result(
    root: Path,
    py_exe: str,
    *,
    timeout_s: float,
    flags: tuple[str, ...] = ("-x",),
    rewrite: frozenset[str] = frozenset(),
    left_out: tuple[str, ...] = (),
) -> tuple[subprocess.CompletedProcess[str] | None, float]:
    """One pytest run over a fresh mirror, with its duration."""
    with tempfile.TemporaryDirectory(prefix="mutate_diff_") as td:
        mirror = Path(td).resolve()
        shadow_src = _mirror_repo(root, mirror)
        # [Why: mutants are ast.unparse output, so the baseline must pass on that form]
        for rel in rewrite:
            path = shadow_src / Path(rel).relative_to("src")
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
            path.write_text(ast.unparse(tree) + "\n", encoding="utf-8")
        env = _scrubbed_test_env(shadow_src)
        cmd = [py_exe, "-m", "pytest", *flags, "-q", "--no-cov", *_leave_out(env, left_out)]
        t0 = time.monotonic()
        res = _run_pytest([*cmd, str(mirror / "tests")], mirror, env, timeout_s)
        return res, time.monotonic() - t0


def _baseline_error(
    res: subprocess.CompletedProcess[str] | None, timeout_s: float, left_out: tuple[str, ...] = ()
) -> str | None:
    if res is None:
        return f"baseline pytest timed out after {timeout_s:.1f}s"
    if res.returncode == 0 or (res.returncode == 5 and left_out):
        return None
    detail = (res.stderr.strip() or res.stdout.strip()).splitlines()
    named = _summary_lines(res.stdout) or detail[-1:]
    tail = named[0] if named else f"exit code {res.returncode}"
    return f"baseline pytest failed with exit code {res.returncode}: {tail}"


def _run_baseline_pytest(root: Path, py_exe: str, *, timeout_s: float) -> tuple[str | None, float]:
    """Run the tests on the sources as they are."""
    if not (root / "tests").is_dir():
        return "tests/ directory is missing", 0.0
    res, elapsed = _baseline_result(root, py_exe, timeout_s=timeout_s)
    return _baseline_error(res, timeout_s), elapsed


def _establish_baseline(
    root: Path, py_exe: str, *, rewrite: frozenset[str], timeout_s: float
) -> tuple[str | None, float, tuple[str, ...]]:
    """Return (error, seconds, tests to leave out) for sources in the form mutants take."""
    run = functools.partial(_baseline_result, root, py_exe, timeout_s=timeout_s, rewrite=rewrite)
    rewritten, elapsed = run(flags=("--maxfail=0", "-rfE"))
    if _baseline_error(rewritten, timeout_s) is None:
        return None, elapsed, ()
    error, elapsed = _run_baseline_pytest(root, py_exe, timeout_s=timeout_s)
    if error:
        return error, elapsed, ()
    left_out = _summary_ids(rewritten.stdout) if rewritten else ()
    if not left_out:
        why = _baseline_error(rewritten, timeout_s)
        return f"tests fail only on rewritten sources and no test id can be read: {why}", 0.0, ()
    confirmed, elapsed = run(left_out=left_out)
    if error := _baseline_error(confirmed, timeout_s, left_out):
        return f"rewritten sources still fail with {', '.join(left_out)} left out: {error}", 0.0, ()
    print(
        "::warning::mutate_diff left out of the score, because they depend on comments or "
        f"layout of a changed file: {', '.join(left_out)}",
        file=sys.stderr,
    )
    return None, elapsed, left_out


def _check_pytest_rc(rc: int, stderr: str, *, may_be_empty: bool = False) -> bool:
    if rc == 0 or (rc == 5 and may_be_empty):
        return False
    if rc == 1 and "No module named pytest" not in stderr:
        return True
    raise PytestExecutionError(
        f"pytest aborted with exit code {rc}" + (f": {stderr.strip()}" if stderr.strip() else "")
    )


def _run_mutant(
    root: Path, mutant: Mutant, *, py_exe: str, timeout_s: float, left_out: tuple[str, ...] = ()
) -> bool:
    with tempfile.TemporaryDirectory(prefix="mutate_diff_") as td:
        mirror = Path(td).resolve()
        shadow_src = _mirror_repo(root, mirror)
        rel_under_src = Path(mutant.rel_path).relative_to("src")
        (shadow_src / rel_under_src).write_text(mutant.mutated_source, encoding="utf-8")

        env = _scrubbed_test_env(shadow_src)
        stem = Path(mutant.rel_path).stem
        direct_test = mirror / "tests" / f"test_{stem}.py"
        pytest_cmd = [py_exe, "-m", "pytest", "-x", "-q", "--no-cov", *_leave_out(env, left_out)]
        targets = [direct_test] if direct_test.is_file() else []
        for target in [*targets, mirror / "tests"]:
            res = _run_pytest([*pytest_cmd, str(target)], mirror, env, timeout_s)
            if res is None:
                return False
            if _check_pytest_rc(res.returncode, res.stderr, may_be_empty=bool(left_out)):
                return True
        return False


def _select_mutants(root: Path, changed: dict[str, set[int]], max_mutants: int) -> list[Mutant]:
    per_file: list[list[Mutant]] = []
    for rel, lines in sorted(changed.items()):
        target = root / rel
        if not target.is_file():
            continue
        src = target.read_text(encoding="utf-8", errors="replace")
        if file_muts := generate_mutants(rel, src, lines, cap=max_mutants):
            per_file.append(file_muts)
    mutants: list[Mutant] = []
    idx = 0
    while len(mutants) < max_mutants:
        added = False
        for bucket in per_file:
            if idx < len(bucket) and len(mutants) < max_mutants:
                mutants.append(bucket[idx])
                added = True
        if not added:
            break
        idx += 1
    return mutants


def _blocked(total: int, threshold: float, error: str) -> tuple[int, dict[str, object]]:
    """The exit code and report of a run that cannot score."""
    report = {"total": total, "killed": 0, "survived": [], "score": 0.0, "threshold": threshold}
    return 2, {**report, "error": error}


def evaluate_diff(
    root: Path,
    *,
    base_ref: str,
    max_mutants: int = 30,
    min_score: float | None = None,
    timeout_s: float = 10.0,
    baseline_timeout_s: float = 120.0,
) -> tuple[int, dict[str, object]]:
    threshold: float = min_score if min_score is not None else 0.0
    try:
        threshold = _load_min_score(root) if min_score is None else min_score
        if not math.isfinite(threshold) or not (0.0 < threshold <= 1.0):
            raise ValueError(f"invalid min_score: {threshold!r} (expected finite float in (0, 1])")
        changed = changed_lines_by_file(root, base_ref)
    except (RuntimeError, ValueError) as exc:
        print(f"::error::mutate_diff failed closed — {exc}", file=sys.stderr)
        return _blocked(0, threshold, str(exc))
    mutants = _select_mutants(root, changed, max_mutants)

    if not mutants:
        return 0, {"total": 0, "killed": 0, "survived": [], "score": 1.0, "threshold": threshold}

    py_exe = _select_python(root)
    targets = frozenset(m.rel_path for m in mutants)
    base_err, baseline_s, left_out = _establish_baseline(
        root, py_exe, rewrite=targets, timeout_s=baseline_timeout_s
    )
    if base_err:
        print(f"::error::mutate_diff cannot score mutants — {base_err}", file=sys.stderr)
        return _blocked(len(mutants), threshold, base_err)

    eff_timeout = max(timeout_s, baseline_s * 2.5 + 1.0)
    killed = 0
    survived: list[str] = []
    try:
        for mut in mutants:
            if _run_mutant(root, mut, py_exe=py_exe, timeout_s=eff_timeout, left_out=left_out):
                killed += 1
            else:
                survived.append(f"{mut.rel_path}:{mut.lineno} ({mut.description})")
    except PytestExecutionError as exc:
        print(f"::error::mutate_diff aborted — {exc}", file=sys.stderr)
        return _blocked(len(mutants), threshold, str(exc))
    score = killed / len(mutants)
    rc = 0 if score >= threshold else 1
    return rc, {
        "total": len(mutants),
        "killed": killed,
        "survived": survived,
        "score": round(score, 4),
        "threshold": threshold,
        "left_out": list(left_out),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--base", default="origin/main", help="Git diff base ref")
    ap.add_argument("--max-mutants", type=int, default=30)
    ap.add_argument("--min-score", type=float, default=None)
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--baseline-timeout", type=float, default=120.0)
    args = ap.parse_args(argv)

    rc, report = evaluate_diff(
        args.root.resolve(),
        base_ref=args.base,
        max_mutants=args.max_mutants,
        min_score=args.min_score,
        timeout_s=args.timeout,
        baseline_timeout_s=args.baseline_timeout,
    )
    print(
        f"Diff mutation check: killed {report['killed']}/{report['total']} "
        f"(score={report['score']:.1%}, floor={float(report['threshold']):.0%})"
    )
    for item in report["survived"]:  # type: ignore[union-attr] -- list[str] constructed above
        print(f"  survived: {item}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main())
