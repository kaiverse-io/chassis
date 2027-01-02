#!/usr/bin/env python3
"""Zero-dependency diff-scoped AST mutation gate to expose coverage-theatre tests."""

from __future__ import annotations

import argparse
import ast
import copy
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
from typing import cast

from mutate_mirror import (
    Baseline,
    _direct_test,
    _establish_baseline,
    _mirror_repo,
    _pytest_cmd,
    _rewrite_sources,
    _run_pytest,
    _scrubbed_test_env,
)
from mutate_mirror import _run_baseline_pytest as _run_baseline_pytest

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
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
    cmd += ["--relative", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]
    res = subprocess.run(  # noqa: S603 -- git resolved via shutil.which
        [*cmd, base_ref, "--", *targets], capture_output=True, text=True, check=False
    )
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


def _check_pytest_rc(rc: int, stderr: str, *, may_be_empty: bool = False) -> bool:
    if rc == 0 or (rc == 5 and may_be_empty):
        return False
    if rc == 1 and "No module named pytest" not in stderr:
        return True
    raise PytestExecutionError(
        f"pytest aborted with exit code {rc}" + (f": {stderr.strip()}" if stderr.strip() else "")
    )


def _run_mutant(
    root: Path,
    mutant: Mutant,
    *,
    py_exe: str,
    timeout_s: float,
    baseline: Baseline | None = None,
) -> bool | None:
    """True when the tests caught the mutant, False when they passed, None on a timeout."""
    baseline = baseline or Baseline()
    with tempfile.TemporaryDirectory(prefix="mutate_diff_") as td:
        mirror = Path(td).resolve()
        shadow_src = _mirror_repo(root, mirror)
        _rewrite_sources(shadow_src, baseline.rewrite)
        rel_under_src = Path(mutant.rel_path).relative_to("src")
        (shadow_src / rel_under_src).write_text(mutant.mutated_source, encoding="utf-8")

        env = _scrubbed_test_env(shadow_src)
        pytest_cmd = _pytest_cmd(py_exe, env, ("-x",), baseline.left_out)
        name = _direct_test(mutant.rel_path)
        alone = (mirror / name).is_file() and name not in baseline.failed_alone
        for target in [mirror / name, mirror / "tests"] if alone else [mirror / "tests"]:
            res = _run_pytest([*pytest_cmd, str(target)], mirror, env, timeout_s)
            if res is None:
                return None
            empty = bool(baseline.left_out)
            if _check_pytest_rc(res.returncode, res.stderr, may_be_empty=empty):
                return True
        return False


def _select_mutants(root: Path, changed: dict[str, set[int]], max_mutants: int) -> list[Mutant]:
    per_file: list[list[Mutant]] = []
    for rel, lines in sorted(changed.items()):
        target = root / rel
        if not target.is_file():
            continue
        src = target.read_text(encoding="utf-8", errors="replace")
        try:
            file_muts = generate_mutants(rel, src, lines, cap=max_mutants)
        except SyntaxError as exc:
            raise RuntimeError(f"cannot parse {rel}: {exc.msg} (line {exc.lineno})") from exc
        if file_muts:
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


def _progress(done: int, total: int, detail: str, seconds: float, started: float) -> None:
    elapsed = time.monotonic() - started
    print(f"[{done}/{total}] {detail} ({seconds:.1f}s, elapsed {elapsed:.1f}s)", flush=True)


def _run_mutants(
    root: Path,
    mutants: list[Mutant],
    *,
    py_exe: str,
    timeout_s: float,
    baseline: Baseline,
    started: float,
    max_wall_s: float,
) -> tuple[int, list[str], list[str]]:
    """Count the catches and list the survivors, and the mutants the wall cap left untried."""
    killed = 0
    survived: list[str] = []
    for number, mut in enumerate(mutants, start=1):
        if max_wall_s > 0 and time.monotonic() - started > max_wall_s:
            rest = mutants[number - 1 :]
            untried = [f"{m.rel_path}:{m.lineno} ({m.description})" for m in rest]
            return killed, survived, untried
        t0 = time.monotonic()
        caught = _run_mutant(root, mut, py_exe=py_exe, timeout_s=timeout_s, baseline=baseline)
        word = "TIMEOUT" if caught is None else "KILLED" if caught else "SURVIVED"
        detail = f"{word} {mut.rel_path}:{mut.lineno}"
        _progress(number, len(mutants), detail, time.monotonic() - t0, started)
        if caught:
            killed += 1
        else:
            survived.append(f"{mut.rel_path}:{mut.lineno} ({mut.description})")
    return killed, survived, []


def evaluate_diff(
    root: Path,
    *,
    base_ref: str,
    max_mutants: int = 30,
    min_score: float | None = None,
    timeout_s: float = 10.0,
    baseline_timeout_s: float = 120.0,
    max_wall_s: float = 0.0,
) -> tuple[int, dict[str, object]]:
    started = time.monotonic()
    threshold: float = min_score if min_score is not None else 0.0
    try:
        threshold = _load_min_score(root) if min_score is None else min_score
        if not math.isfinite(threshold) or not (0.0 < threshold <= 1.0):
            raise ValueError(f"invalid min_score: {threshold!r} (expected finite float in (0, 1])")
        if not math.isfinite(max_wall_s) or max_wall_s < 0:
            raise ValueError(f"invalid max_wall_s: {max_wall_s!r} (expected 0 or more seconds)")
        changed = changed_lines_by_file(root, base_ref)
        mutants = _select_mutants(root, changed, max_mutants)
    except (RuntimeError, ValueError) as exc:
        print(f"::error::mutate_diff failed closed — {exc}", file=sys.stderr)
        return _blocked(0, threshold, str(exc))

    if not mutants:
        empty = {"total": 0, "tried": 0, "killed": 0, "survived": []}
        return 0, {**empty, "score": 1.0, "threshold": threshold}

    py_exe = _select_python(root)
    targets = frozenset(m.rel_path for m in mutants)

    def on_run(detail: str, seconds: float) -> None:
        _progress(0, len(mutants), f"BASELINE {detail}", seconds, started)

    baseline = _establish_baseline(
        root, py_exe, rewrite=targets, timeout_s=baseline_timeout_s, on_run=on_run
    )
    if baseline.error:
        print(f"::error::mutate_diff cannot score mutants — {baseline.error}", file=sys.stderr)
        return _blocked(len(mutants), threshold, baseline.error)

    eff_timeout = max(timeout_s, baseline.seconds * 2.5 + 1.0)
    try:
        killed, survived, untried = _run_mutants(
            root,
            mutants,
            py_exe=py_exe,
            timeout_s=eff_timeout,
            baseline=baseline,
            started=started,
            max_wall_s=max_wall_s,
        )
    except PytestExecutionError as exc:
        print(f"::error::mutate_diff aborted — {exc}", file=sys.stderr)
        return _blocked(len(mutants), threshold, str(exc))
    return _verdict(len(mutants), killed, survived, untried, threshold, baseline, max_wall_s)


def _verdict(
    total: int,
    killed: int,
    survived: list[str],
    untried: list[str],
    threshold: float,
    baseline: Baseline,
    max_wall_s: float,
) -> tuple[int, dict[str, object]]:
    """Pass or fail only when the untried mutants could not change the answer."""
    score = killed / total
    rc = 0 if score >= threshold else 1
    report: dict[str, object] = {
        "total": total,
        "tried": total - len(untried),
        "killed": killed,
        "survived": survived,
        "score": round(score, 4),
        "threshold": threshold,
        "left_out": list(baseline.left_out),
        "untried": untried,
    }
    if rc and (killed + len(untried)) / total >= threshold:
        ran = f"tried {report['tried']}/{total} mutants"
        error = f"undecided at wall cap of {max_wall_s:g}s — {ran}"
        print(f"::error::mutate_diff cannot score mutants — {error}", file=sys.stderr)
        return 2, {**report, "error": error}
    if untried:
        note = f"{len(untried)} of {total} mutants untried, which cannot change the result"
        print(f"::warning::mutate_diff wall cap of {max_wall_s:g}s: {note}", file=sys.stderr)
    return rc, report


def _code_span(text: str) -> str:
    """One line of Markdown code, so text taken from a test run cannot add formatting."""
    line = " ".join(text.split())
    fence = "`" * (1 + max(map(len, re.findall("`+", line)), default=0))
    return f"{fence} {line} {fence}"


def _write_step_summary(report: dict[str, object], elapsed_s: float) -> None:
    """Append the result table to the GitHub Actions job summary, when there is one."""
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    row = (
        report["killed"],
        report.get("tried", "-"),
        report["total"],
        f"{float(report['score']):.1%}",  # type: ignore[arg-type] -- float set by evaluate_diff
        f"{float(report['threshold']):.0%}",  # type: ignore[arg-type] -- float set by evaluate_diff
        f"{elapsed_s:.1f}",
        len(report["survived"]),  # type: ignore[arg-type] -- list[str] set by evaluate_diff
        len(report.get("untried", [])),  # type: ignore[arg-type] -- list[str] set by evaluate_diff
    )
    lines = [
        "### Diff mutation gate",
        "",
        "| killed | tried | total | score | threshold | elapsed_s | survived | untried |",
        "|---|---|---|---|---|---|---|---|",
        "| " + " | ".join(str(cell) for cell in row) + " |",
        "",
    ]
    if "error" in report:
        lines += [f"Could not score: {_code_span(str(report['error']))}", ""]
    with Path(path).open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=Path, default=Path("."))
    ap.add_argument("--base", default="origin/main", help="Git diff base ref")
    ap.add_argument("--max-mutants", type=int, default=30)
    ap.add_argument("--min-score", type=float, default=None)
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--baseline-timeout", type=float, default=120.0)
    ap.add_argument(
        "--max-wall-seconds",
        type=float,
        default=0.0,
        help="Start no new mutant after this many seconds (0 = unlimited)",
    )
    args = ap.parse_args(argv)

    started = time.monotonic()
    rc, report = evaluate_diff(
        args.root.resolve(),
        base_ref=args.base,
        max_mutants=args.max_mutants,
        min_score=args.min_score,
        timeout_s=args.timeout,
        baseline_timeout_s=args.baseline_timeout,
        max_wall_s=args.max_wall_seconds,
    )
    untried = cast("list[str]", report.get("untried", []))
    note = f"; {len(untried)} untried (wall cap)" if untried else ""
    print(
        f"Diff mutation check: killed {report['killed']}/{report['total']} "
        f"(score={report['score']:.1%}, floor={float(report['threshold']):.0%}){note}",
        flush=True,
    )
    for item in report["survived"]:  # type: ignore[union-attr] -- list[str] constructed above
        print(f"  survived: {item}", file=sys.stderr)
    for item in untried:
        print(f"  untried: {item}", file=sys.stderr)
    _write_step_summary(report, time.monotonic() - started)
    return rc


if __name__ == "__main__":
    sys.exit(main())
