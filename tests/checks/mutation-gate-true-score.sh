#!/usr/bin/env bash
# mutate_diff.py scores mutants in a folder shaped like the repository, so only src/ differs.
set -euo pipefail

tmpdir="$1"
py="$(cd "$tmpdir" && uv run python -c 'import sys; print(sys.executable)')"

"$py" - "$tmpdir/scripts" <<'PY'
import atexit
import contextlib
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import mutate_diff

scratch = tempfile.TemporaryDirectory(prefix="mutation_gate_check_")
atexit.register(scratch.cleanup)
work = Path(scratch.name).resolve()

APP = """from pathlib import Path


def greeting():
    return (Path(__file__).parents[1] / "prompts" / "greeting.txt").read_text().strip()


def uncovered(n):
    return n
"""
CHANGED = APP.replace("return n\n", "return n + 1\n")
SIBLING_TEST = """from app import greeting


def test_greeting():
    assert greeting() == "hello"
"""


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def git(root, *args):
    base = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@e.com"]
    subprocess.run([*base, "-c", "commit.gpgsign=false", *args], check=True)


def make_repo(name, test, app=APP, changed=CHANGED):
    root = work / name
    write(root, "src/app.py", app)
    write(root, "prompts/greeting.txt", "hello\n")
    write(root, "tests/test_app.py", test)
    write(root, ".gitignore", "__pycache__/\n")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "chore: init")
    write(root, "src/app.py", changed)
    # Stands in for an editable install: the real src/ stays importable behind the copy.
    os.environ["PYTHONPATH"] = str(root / "src")
    return root


def expect(root, rc, **want):
    got_rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD")
    got = {k: report.get(k) for k in want}
    assert (got_rc, got) == (rc, want), f"expected exit {rc} {want}, got exit {got_rc} {report}"
    assert "error" not in report, f"unexpected error: {report['error']}"


def recorded_runs(action):
    runs = []
    real_run = subprocess.run

    def spy(cmd, **kwargs):
        runs.append((cmd, kwargs["cwd"], kwargs["env"]))
        return real_run(cmd, **kwargs)

    mutate_diff.subprocess.run = spy
    try:
        return action(), runs
    finally:
        mutate_diff.subprocess.run = real_run


def assert_inside_mirror(root, run, target):
    cmd, cwd, env = run
    cwd = Path(cwd)
    assert cwd != root, "pytest ran in the real repository folder"
    first = env["PYTHONPATH"].split(os.pathsep)[0]
    assert first == str(cwd / "src"), f"copied src is not first on PYTHONPATH: {first}"
    assert cmd[-1] == str(cwd / target), f"pytest target is outside the mirror: {cmd[-1]}"


def sibling_folder_causes_no_false_catch():
    root = make_repo("sibling", SIBLING_TEST)
    expect(root, 1, total=1, killed=0, score=0.0)
    assert (root / "prompts" / "greeting.txt").is_file(), "the run removed a repository file"


def useless_test_scores_below_floor():
    test = "from app import uncovered\n\n\ndef test_call():\n    uncovered(1)\n"
    expect(make_repo("useless", test), 1, total=1, killed=0, score=0.0)


def real_test_catches_the_mutant():
    test = "from app import uncovered\n\n\ndef test_value():\n    assert uncovered(1) == 2\n"
    expect(make_repo("real", test), 0, total=1, killed=1, score=1.0)


def failing_baseline_names_the_test():
    root = make_repo("broken", SIBLING_TEST.replace('"hello"', '"goodbye"'))
    rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD")
    message = str(report.get("error"))
    assert rc == 2, f"expected exit 2, got exit {rc} {report}"
    assert "FAILED tests/test_app.py::test_greeting" in message, f"test not named: {message}"
    assert "rewrit" not in message, f"a test that fails by itself is blamed on the rewrite: {message}"


def baseline_runs_in_the_mirror():
    root = make_repo("baseline", SIBLING_TEST)
    (error, _), runs = recorded_runs(
        lambda: mutate_diff._run_baseline_pytest(root, sys.executable, timeout_s=60)
    )
    assert error is None, f"baseline failed: {error}"
    [run] = runs
    assert_inside_mirror(root, run, "tests")


def mirror_copies_src_and_links_the_rest():
    root = make_repo("mirror", SIBLING_TEST)
    caches = (".pytest_cache", ".mypy_cache", ".ruff_cache", "__pycache__")
    for cache in caches:
        write(root, f"{cache}/marker", "x")
    write(root, "src/__pycache__/marker", "x")
    write(root, "src/stale.pyc", "x")
    dst = work / "mirror-out"
    dst.mkdir()
    src = mutate_diff._mirror_repo(root, dst)
    assert src == dst / "src", f"returned {src}"
    assert src.is_dir() and not src.is_symlink(), "src is not a real folder"
    assert not (src / "app.py").is_symlink(), "src/app.py is a link"
    assert not (src / "__pycache__").exists() and not (src / "stale.pyc").exists(), "compiled files copied"
    others = {p.name for p in root.iterdir()} - {"src", *caches}
    assert {p.name for p in dst.iterdir()} == others | {"src"}, f"entries: {sorted(os.listdir(dst))}"
    for name in others:
        link = dst / name
        assert link.is_symlink() and link.samefile(root / name), f"{name} is not a link to the original"
    (src / "app.py").write_text("changed\n", encoding="utf-8")
    assert (root / "src" / "app.py").read_text(encoding="utf-8") == CHANGED, "original src was written"


def no_bytecode_reaches_the_repository():
    root = make_repo("bytecode", SIBLING_TEST)
    expect(root, 1, total=1, killed=0, score=0.0)
    written = sorted(str(p.relative_to(root)) for p in root.rglob("__pycache__"))
    assert not written, f"the run wrote into the repository: {written}"


HEADER = "# SPDX-License-Identifier: MIT\n"
READS_TEXT = """from pathlib import Path

from app import uncovered

SOURCE = Path(__file__).parents[1] / "src" / "app.py"


def test_header():
    assert SOURCE.read_text().startswith("# SPDX-License-Identifier")
"""
REAL_TEST_SHARING_THE_PREFIX = """

def test_header_value():
    assert uncovered(1) == 2
"""
SECOND_TEXT_TEST = """

def test_layout():
    assert "\\n\\n\\ndef uncovered" in SOURCE.read_text()
"""


def scores_without(name, test, rc, killed, left_out):
    root = make_repo(name, test, app=HEADER + APP, changed=HEADER + CHANGED)
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        expect(root, rc, total=1, killed=killed, score=float(killed), left_out=left_out)
    [warning] = [ln for ln in stderr.getvalue().splitlines() if ln.startswith("::warning::")]
    assert all(test_id in warning for test_id in left_out), f"not named: {warning}"


def test_reading_src_as_text_causes_no_false_catch():
    scores_without("as-text", READS_TEXT, 1, 0, ["tests/test_app.py::test_header"])


def only_the_text_test_is_left_out():
    test = READS_TEXT + REAL_TEST_SHARING_THE_PREFIX
    scores_without("prefix", test, 0, 1, ["tests/test_app.py::test_header"])


def every_text_test_is_left_out():
    ids = ["tests/test_app.py::test_header", "tests/test_app.py::test_layout"]
    scores_without("two-text", READS_TEXT + SECOND_TEXT_TEST, 1, 0, ids)


def cannot_score(name, test, *wanted):
    root = make_repo(name, test, app=HEADER + APP, changed=HEADER + CHANGED)
    rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD")
    message = str(report.get("error"))
    assert (rc, report["killed"]) == (2, 0), f"expected exit 2, got exit {rc} {report}"
    assert all(part in message for part in wanted), f"expected {wanted}: {message}"


def rewrite_failure_without_a_test_id_is_not_scored():
    test = READS_TEXT.replace("def test_header():\n    assert", "assert") + "\n\ndef test_x():\n    pass\n"
    cannot_score("no-id", test, "no test id")


def rewrite_failure_with_an_unusable_test_id_is_not_scored():
    mark = 'import pytest\n\n\n@pytest.mark.parametrize("n", [1], ids=["a - b"])\ndef test_header(n):'
    cannot_score("bad-id", READS_TEXT.replace("def test_header():", mark), "still fail")


def logged_error_is_not_taken_for_the_test():
    test = """import logging


def test_logs_then_fails():
    logging.getLogger("app").error("a record, not a test")
    assert False
"""
    rc, report = mutate_diff.evaluate_diff(make_repo("logged", test), base_ref="HEAD")
    message = str(report.get("error"))
    assert rc == 2, f"expected exit 2, got exit {rc} {report}"
    assert "FAILED tests/test_app.py::test_logs_then_fails" in message, f"not named: {message}"


def mutant_runs_in_the_mirror():
    test = "from app import uncovered\n\n\ndef test_value():\n    assert uncovered(1) == 1\n"
    root = make_repo("mutant", test, changed=APP)
    source = (root / "src" / "app.py").read_text(encoding="utf-8")
    mutant = mutate_diff.Mutant("src/app.py", 1, "noop", source)
    caught, runs = recorded_runs(
        lambda: mutate_diff._run_mutant(root, mutant, py_exe=sys.executable, timeout_s=60)
    )
    assert not caught, "an unchanged source was reported as caught"
    assert len(runs) == 2, f"expected the direct test and the whole folder, saw {len(runs)} runs"
    assert_inside_mirror(root, runs[0], "tests/test_app.py")
    assert_inside_mirror(root, runs[1], "tests")


cases = (
    sibling_folder_causes_no_false_catch,
    useless_test_scores_below_floor,
    real_test_catches_the_mutant,
    failing_baseline_names_the_test,
    baseline_runs_in_the_mirror,
    mirror_copies_src_and_links_the_rest,
    no_bytecode_reaches_the_repository,
    test_reading_src_as_text_causes_no_false_catch,
    only_the_text_test_is_left_out,
    every_text_test_is_left_out,
    rewrite_failure_without_a_test_id_is_not_scored,
    rewrite_failure_with_an_unusable_test_id_is_not_scored,
    logged_error_is_not_taken_for_the_test,
    mutant_runs_in_the_mirror,
)
failed = 0
for number, case in enumerate(cases, start=1):
    try:
        case()
    except Exception as exc:
        failed += 1
        print(f"FAIL: case {number} {case.__name__}: {type(exc).__name__}: {exc}", flush=True)
    else:
        print(f"pass: case {number} {case.__name__}", flush=True)
sys.exit(1 if failed else 0)
PY

echo "ok: mutate_diff scores mutants in a mirror of the repository"
