"""Run pytest on a mirror of the repository for the diff mutation gate (mutate_diff.py)."""

from __future__ import annotations

import ast
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

_SECRET_ENV_RE = re.compile(
    r"(?i)TOKENS?(?:_|$)|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_?KEY|ACCESS_KEY|PRIVATE_KEY|COOKIE"
    r"|(?:^|_)O?AUTH(?:_|$)"
)
_CACHE_DIRS = frozenset(
    {".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", "__pycache__"}
)
_LEFT_OUT_ENV = "MUTATE_DIFF_LEFT_OUT"

# Called after each baseline run with what ran, how it ended and its duration.
OnRun = Callable[[str, float], None]


def _silent(detail: str, seconds: float) -> None:
    """The default for callers that want no progress output."""


@dataclass(frozen=True)
class Baseline:
    """What the unmutated runs showed, and how each mutant has to be run."""

    error: str | None = None
    seconds: float = 0.0
    rewrite: frozenset[str] = frozenset()
    left_out: tuple[str, ...] = ()
    failed_alone: frozenset[str] = frozenset()


def _scrubbed_test_env(extra_pythonpath: Path | None = None) -> dict[str, str]:
    """Copy the environment for pytest subprocesses without credential-named variables."""
    env = {k: v for k, v in os.environ.items() if not _SECRET_ENV_RE.search(k)}
    # [Why: top-level folders are links, so cached bytecode would land in the real repository]
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra_pythonpath is not None:
        inherited = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = os.pathsep.join(filter(None, (str(extra_pythonpath), inherited)))
    return env


def _mirror_repo(root: Path, dst: Path) -> Path:
    """Shape dst like root: real copies of src/ and tests/, links to the other entries."""
    for entry in root.iterdir():
        if entry.name not in ("src", "tests") and entry.name not in _CACHE_DIRS:
            (dst / entry.name).symlink_to(entry.absolute(), target_is_directory=entry.is_dir())
    ignore = shutil.ignore_patterns("__pycache__", "*.py[cod]", ".pytest_cache")
    # [Why: tests write beside themselves, and a leftover would fail the next mutant's run]
    if (root / "tests").is_dir():
        shutil.copytree(root / "tests", dst / "tests", ignore=ignore, ignore_dangling_symlinks=True)
    return Path(shutil.copytree(root / "src", dst / "src", ignore=ignore))


def _rewrite_sources(shadow_src: Path, rewrite: frozenset[str]) -> None:
    """Write each target file the way mutants are written: no comments or layout."""
    for rel in rewrite:
        path = shadow_src / Path(rel).relative_to("src")
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        path.write_text(ast.unparse(tree) + "\n", encoding="utf-8")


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


def _pytest_cmd(
    py_exe: str, env: dict[str, str], flags: tuple[str, ...], left_out: tuple[str, ...]
) -> list[str]:
    # [Why: colour codes would hide the FAILED and ERROR lines the baseline reads]
    cmd = [py_exe, "-m", "pytest", *flags, "-q", "--no-cov", "--color=no"]
    return [*cmd, *_leave_out(env, left_out)]


def _direct_test(rel_path: str) -> str:
    return f"tests/test_{Path(rel_path).stem}.py"


def _run_on_mirror(
    root: Path,
    rel_path: str,
    mutated_source: str,
    target: str,
    py_exe: str,
    timeout_s: float,
    baseline: Baseline,
) -> subprocess.CompletedProcess[str] | None:
    """One pytest run on a fresh mirror holding the mutant, as each baseline run gets."""
    with tempfile.TemporaryDirectory(prefix="mutate_diff_") as td:
        mirror = Path(td).resolve()
        shadow_src = _mirror_repo(root, mirror)
        _rewrite_sources(shadow_src, baseline.rewrite)
        target_file = shadow_src / Path(rel_path).relative_to("src")
        target_file.write_text(mutated_source, encoding="utf-8")
        env = _scrubbed_test_env(shadow_src)
        cmd = _pytest_cmd(py_exe, env, ("-x",), baseline.left_out)
        return _run_pytest([*cmd, str(mirror / target)], mirror, env, timeout_s)


def _baseline_result(
    root: Path,
    py_exe: str,
    *,
    timeout_s: float,
    flags: tuple[str, ...] = ("-x",),
    rewrite: frozenset[str] = frozenset(),
    left_out: tuple[str, ...] = (),
    target: str = "tests",
    on_run: OnRun = _silent,
) -> tuple[subprocess.CompletedProcess[str] | None, float]:
    """One pytest run over a fresh mirror, with its duration."""
    with tempfile.TemporaryDirectory(prefix="mutate_diff_") as td:
        mirror = Path(td).resolve()
        shadow_src = _mirror_repo(root, mirror)
        _rewrite_sources(shadow_src, rewrite)
        env = _scrubbed_test_env(shadow_src)
        cmd = _pytest_cmd(py_exe, env, flags, left_out)
        t0 = time.monotonic()
        res = _run_pytest([*cmd, str(mirror / target)], mirror, env, timeout_s)
        elapsed = time.monotonic() - t0
        ended = "timed out" if res is None else f"exit {res.returncode}"
        on_run(f"{target} {ended}", elapsed)
        return res, elapsed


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


def _run_baseline_pytest(
    root: Path, py_exe: str, *, timeout_s: float, on_run: OnRun = _silent
) -> tuple[str | None, float]:
    """Run the tests on the sources as they are."""
    if not (root / "tests").is_dir():
        return "tests/ directory is missing", 0.0
    res, elapsed = _baseline_result(root, py_exe, timeout_s=timeout_s, on_run=on_run)
    return _baseline_error(res, timeout_s), elapsed


def _suite_baseline(
    root: Path, py_exe: str, rewrite: frozenset[str], timeout_s: float, on_run: OnRun
) -> Baseline:
    """Run the whole tests folder on sources in the form mutants take."""
    run = functools.partial(
        _baseline_result, root, py_exe, timeout_s=timeout_s, rewrite=rewrite, on_run=on_run
    )
    rewritten, elapsed = run(flags=("--maxfail=0", "-rfE"))
    if _baseline_error(rewritten, timeout_s) is None:
        return Baseline(seconds=elapsed, rewrite=rewrite)
    error, _ = _run_baseline_pytest(root, py_exe, timeout_s=timeout_s, on_run=on_run)
    if error:
        return Baseline(error=error)
    left_out = _summary_ids(rewritten.stdout) if rewritten else ()
    if not left_out:
        why = _baseline_error(rewritten, timeout_s)
        return Baseline(
            error=f"tests fail only on rewritten sources and no test id can be read: {why}"
        )
    confirmed, elapsed = run(left_out=left_out)
    if error := _baseline_error(confirmed, timeout_s, left_out):
        names = ", ".join(left_out)
        return Baseline(error=f"rewritten sources still fail with {names} left out: {error}")
    print(
        "::warning::mutate_diff left out of the score, because they fail on the rewritten form "
        f"of a changed file (comments and layout are dropped): {', '.join(left_out)}",
        file=sys.stderr,
    )
    return Baseline(seconds=elapsed, rewrite=rewrite, left_out=left_out)


def _establish_baseline(
    root: Path,
    py_exe: str,
    *,
    rewrite: frozenset[str],
    timeout_s: float,
    on_run: OnRun = _silent,
) -> Baseline:
    """Baseline the folder, then each direct test file alone, as mutants will run it."""
    suite = _suite_baseline(root, py_exe, rewrite, timeout_s, on_run)
    if suite.error:
        return suite
    failed_alone: set[str] = set()
    for name in sorted({_direct_test(rel) for rel in rewrite}):
        if not (root / name).is_file():
            continue
        res, _ = _baseline_result(
            root,
            py_exe,
            timeout_s=timeout_s,
            rewrite=rewrite,
            left_out=suite.left_out,
            target=name,
            on_run=on_run,
        )
        if error := _baseline_error(res, timeout_s, suite.left_out):
            failed_alone.add(name)
            print(
                f"::warning::mutate_diff runs the whole tests folder instead of {name} alone, "
                f"because that file does not pass by itself: {error}",
                file=sys.stderr,
            )
    return replace(suite, failed_alone=frozenset(failed_alone))
