#!/usr/bin/env python3
"""Stdlib-only Python CRAP score gate (CRAP = CC^2 * (1 - cov)^3 + CC)."""

from __future__ import annotations

import argparse
import ast
import json
import math
import pathlib
import sys
from dataclasses import dataclass

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from check_dry import _iter_py_files
from mutate_diff import changed_lines_by_file

_BASELINE_FILE = ".crap-baseline.txt"
_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
)


@dataclass(frozen=True)
class FuncMetric:
    rel_path: str
    qualname: str
    lineno: int
    end_lineno: int
    complexity: int
    coverage: float | None
    crap: float | None


def cyclomatic_complexity(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    """Compute PyCQA/mccabe-compatible cyclomatic complexity (excludes nested defs/classes)."""
    cc = 1
    stack = list(ast.iter_child_nodes(node))
    while stack:
        sub = stack.pop()
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(sub, _BRANCH_NODES) or (isinstance(sub, ast.Try) and sub.orelse):
            cc += 1
        elif isinstance(sub, ast.Match):
            cc += len(sub.cases)
        stack.extend(ast.iter_child_nodes(sub))
    return cc


def crap_score(complexity: int, coverage_ratio: float | None) -> float | None:
    """Savoia/Evans formula: CC^2 * (1 - cov)^3 + CC (cov in [0.0, 1.0])."""
    if coverage_ratio is None:
        return None
    cc = float(complexity)
    uncovered = max(0.0, min(1.0, 1.0 - float(coverage_ratio)))
    return round((cc * cc * uncovered * uncovered * uncovered) + cc, 4)


def _load_coverage_map(cov_path: pathlib.Path | None) -> dict[str, tuple[set[int], set[int]]]:
    if cov_path is None or not cov_path.is_file():
        return {}
    raw = json.loads(cov_path.read_text(encoding="utf-8"))
    files = raw.get("files", {}) if isinstance(raw, dict) else {}
    out: dict[str, tuple[set[int], set[int]]] = {}
    for key, info in files.items():
        if not isinstance(info, dict):
            continue
        executed = {int(n) for n in info.get("executed_lines", [])}
        missing = {int(n) for n in info.get("missing_lines", [])}
        norm = pathlib.PurePosixPath(str(key).replace("\\", "/")).as_posix().lstrip("./")
        out[norm] = (executed, missing)
    return out


def _is_stub_function(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Return True for @overload/@abstractmethod stubs or pass/ellipsis-only bodies."""
    for dec in node.decorator_list:
        name = (
            dec.id
            if isinstance(dec, ast.Name)
            else (dec.attr if isinstance(dec, ast.Attribute) else "")
        )
        if name in ("overload", "abstractmethod"):
            return True
    body = list(node.body)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    if not body:
        return False
    return all(
        isinstance(stmt, ast.Pass)
        or (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and stmt.value.value is Ellipsis
        )
        for stmt in body
    )


def _func_coverage(
    rel: str, start: int, end: int, cov_map: dict[str, tuple[set[int], set[int]]]
) -> float | None:
    entry = cov_map.get(rel)
    if entry is None:
        for k, val in cov_map.items():
            if k.endswith("/" + rel) or rel.endswith("/" + k):
                entry = val
                break
    if entry is None:
        return None
    executed, missing = entry
    exec_in = sum(1 for ln in executed if start <= ln <= end)
    miss_in = sum(1 for ln in missing if start <= ln <= end)
    total = exec_in + miss_in
    if total == 0:
        return None
    return exec_in / total


def _load_baseline(root: pathlib.Path) -> dict[tuple[str, str], float]:
    bf = root / _BASELINE_FILE
    if not bf.is_file():
        return {}
    out: dict[tuple[str, str], float] = {}
    for line in bf.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) == 3:
            try:
                val = float(parts[2])
            except ValueError as exc:
                raise RuntimeError(
                    f"invalid baseline ceiling {parts[2]!r} for {parts[0]}:{parts[1]}"
                ) from exc
            if not math.isfinite(val) or val <= 0.0:
                raise RuntimeError(
                    f"non-finite or non-positive baseline ceiling {parts[2]!r} "
                    f"for {parts[0]}:{parts[1]}"
                )
            out[(parts[0], parts[1])] = val
    return out


def _is_touched(rel: str, start: int, end: int, changed: dict[str, set[int]] | None) -> bool:
    if not changed:
        return False
    lines = changed.get(rel)
    if not lines:
        return False
    return any(start <= ln <= end for ln in lines)


def analyze(
    root: pathlib.Path,
    targets: list[str],
    *,
    cov_path: pathlib.Path | None,
    max_crap: float,
    require_coverage: bool,
    base_ref: str | None = None,
) -> tuple[list[FuncMetric], list[str]]:
    cov_map = _load_coverage_map(cov_path)
    errors: list[str] = []
    if require_coverage and not cov_map:
        return [], [f"::error::coverage report missing or empty ({cov_path})"]
    changed = changed_lines_by_file(root, base_ref, targets=tuple(targets)) if base_ref else None
    baseline = _load_baseline(root)
    metrics: list[FuncMetric] = []
    for fpath in _iter_py_files(root, targets):
        rel = fpath.relative_to(root).as_posix()
        try:
            tree = ast.parse(fpath.read_text(encoding="utf-8", errors="replace"), filename=rel)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if _is_stub_function(node):
                continue
            end_ln = node.end_lineno or node.lineno
            touch_start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            cc = cyclomatic_complexity(node)
            cov = _func_coverage(rel, node.lineno, end_ln, cov_map)
            score = crap_score(cc, cov)
            metrics.append(FuncMetric(rel, node.name, node.lineno, end_ln, cc, cov, score))
            touched = _is_touched(rel, touch_start, end_ln, changed)
            ceiling = max_crap if touched else baseline.get((rel, node.name), max_crap)
            if score is None:
                if require_coverage:
                    scope = " (touched)" if touched else ""
                    errors.append(
                        f"::error file={rel},line={node.lineno}::missing coverage data "
                        f"for `{node.name}`{scope} (--require-coverage)"
                    )
                continue
            if score >= ceiling:
                cov_pct = 0.0 if cov is None else cov * 100.0
                scope = " (touched)" if touched else ""
                errors.append(
                    f"::error file={rel},line={node.lineno}::CRAP {score:.2f} >= {ceiling:.1f} "
                    f"for `{node.name}`{scope} (CC={cc}, cov={cov_pct:.0f}%)"
                )
    return metrics, errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path("."))
    ap.add_argument("--coverage", type=pathlib.Path, default=pathlib.Path("coverage.json"))
    ap.add_argument("--max-crap", type=float, default=10.0)
    ap.add_argument("--require-coverage", action="store_true")
    ap.add_argument(
        "--base",
        default=None,
        help="Git ref; enforce max-crap without baseline on touched functions",
    )
    ap.add_argument("targets", nargs="*", default=["src"])
    args = ap.parse_args(argv)
    root = args.root.resolve()
    cov_path = args.coverage if args.coverage.is_absolute() else (root / args.coverage)
    try:
        metrics, errors = analyze(
            root,
            list(args.targets),
            cov_path=cov_path,
            max_crap=args.max_crap,
            require_coverage=args.require_coverage,
            base_ref=args.base,
        )
    except RuntimeError as exc:
        print(f"::error::check_crap failed closed — {exc}", file=sys.stderr)
        return 2
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"CRAP gate passed: {len(metrics)} function(s) under {args.max_crap:.1f}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
