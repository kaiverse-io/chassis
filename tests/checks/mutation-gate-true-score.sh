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
import types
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


def make_repo(name, test, app=APP, changed=CHANGED, more=None, inside=""):
    top = work / name
    root = top / inside
    write(root, "src/app.py", app)
    write(root, "prompts/greeting.txt", "hello\n")
    write(root, "tests/test_app.py", test)
    write(root, ".gitignore", "__pycache__/\n")
    for rel, (before, _) in (more or {}).items():
        write(root, rel, before)
    git(top, "init", "-q")
    git(top, "add", "-A")
    git(top, "commit", "-q", "-m", "chore: init")
    write(root, "src/app.py", changed)
    for rel, (_, after) in (more or {}).items():
        write(root, rel, after)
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
    failing_baseline_names_the_test_in("broken")


def failing_baseline_names_the_test_in(name):
    root = make_repo(name, SIBLING_TEST.replace('"hello"', '"goodbye"'))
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


def mirror_copies_src_and_tests_and_links_the_rest():
    root = make_repo("mirror", SIBLING_TEST)
    caches = (".pytest_cache", ".mypy_cache", ".ruff_cache", ".hypothesis", "__pycache__")
    for cache in caches:
        write(root, f"{cache}/marker", "x")
    write(root, "src/__pycache__/marker", "x")
    write(root, "src/stale.pyc", "x")
    write(root, "tests/__pycache__/marker", "x")
    write(root, "tests/.pytest_cache/marker", "x")
    dst = work / "mirror-out"
    dst.mkdir()
    src = mutate_diff._mirror_repo(root, dst)
    assert src == dst / "src", f"returned {src}"
    assert src.is_dir() and not src.is_symlink(), "src is not a real folder"
    assert not (src / "app.py").is_symlink(), "src/app.py is a link"
    assert not (src / "__pycache__").exists() and not (src / "stale.pyc").exists(), "compiled files copied"
    tests = dst / "tests"
    assert tests.is_dir() and not tests.is_symlink(), "tests is not a real folder"
    assert sorted(os.listdir(tests)) == ["test_app.py"], f"tests: {sorted(os.listdir(tests))}"
    assert not (tests / "test_app.py").is_symlink(), "tests/test_app.py is a link"
    others = {p.name for p in root.iterdir()} - {"src", "tests", *caches}
    copied = {"src", "tests"}
    assert {p.name for p in dst.iterdir()} == others | copied, f"entries: {sorted(os.listdir(dst))}"
    for name in others:
        link = dst / name
        assert link.is_symlink() and link.samefile(root / name), f"{name} is not a link to the original"
    (src / "app.py").write_text("changed\n", encoding="utf-8")
    assert (root / "src" / "app.py").read_text(encoding="utf-8") == CHANGED, "original src was written"


def no_bytecode_reaches_the_repository():
    root = make_repo("bytecode", SIBLING_TEST)
    os.environ.pop("PYTHONDONTWRITEBYTECODE", None)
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
    assert "comments and layout are dropped" in warning, f"says more than is known: {warning}"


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
    assert runs[0][1] != runs[1][1], "the direct test and the whole folder shared a mirror"


def leftovers_of_the_direct_run_cause_no_false_catch():
    test = """from app import uncovered


def test_writes_a_new_file():
    with open("output.txt", "x") as handle:
        handle.write("x")
    uncovered(1)
"""
    for name, output in (("leftovers", "output.txt"), ("in-tests", "tests/output.txt")):
        root = make_repo(name, test.replace("output.txt", output))
        expect(root, 1, total=1, killed=0, score=0.0)
        assert not (root / output).exists(), f"the run wrote {output} into the repository"


def direct_test_that_fails_alone_causes_no_false_catch():
    prepare = 'import os\n\n\ndef test_prepare():\n    os.environ["PREPARED"] = "1"\n'
    test = 'import os\n\n\ndef test_prepared():\n    assert os.environ.get("PREPARED") == "1"\n'
    root = make_repo("alone", test, more={"tests/test_aaa.py": (prepare, prepare)})
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        expect(root, 1, total=1, killed=0, score=0.0)
    warnings = [ln for ln in stderr.getvalue().splitlines() if ln.startswith("::warning::")]
    assert len(warnings) == 1 and "tests/test_app.py" in warnings[0], f"warnings: {warnings}"


def files_compared_as_text_cause_no_false_catch():
    before = "# Owner: platform\nimport os\n\n\ndef value(n):\n    return n\n"
    after = before.replace("return n\n", "return n + 1\n")
    test = """from pathlib import Path

SRC = Path(__file__).parents[1] / "src"


def test_same_first_line():
    first = {(SRC / name).read_text().splitlines()[0] for name in ("app.py", "other.py")}
    assert len(first) == 1
"""
    root = make_repo("compare", test, before, after, more={"src/other.py": (before, after)})
    expect(root, 1, total=2, killed=0, score=0.0, left_out=[])


def examples_are_not_written_into_the_repository():
    test = """from pathlib import Path


def test_saves_an_example():
    folder = Path(__file__).parents[1] / ".hypothesis"
    folder.mkdir(exist_ok=True)
    (folder / "found").write_text("x")
"""
    root = make_repo("examples", test, more={".hypothesis/marker": ("x", "x")})
    expect(root, 1, total=1, killed=0, score=0.0)
    saved = sorted(os.listdir(root / ".hypothesis"))
    assert saved == ["marker"], f"written into the repository: {saved}"


def forced_colour_does_not_hide_the_test_name():
    os.environ["PY_COLORS"] = "1"
    try:
        failing_baseline_names_the_test_in("colour")
    finally:
        del os.environ["PY_COLORS"]


def project_in_a_subfolder_is_scored():
    root = make_repo("nested", SIBLING_TEST, inside="project")
    expect(root, 1, total=1, killed=0, score=0.0)


def file_that_does_not_parse_is_named():
    root = make_repo("syntax", SIBLING_TEST, changed=APP + "def broken(:\n")
    rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD")
    message = str(report.get("error"))
    assert rc == 2 and "src/app.py" in message, f"got exit {rc} {report}"


TWO = APP.replace("return n\n", "return n + 1\n\n\ndef second(n):\n    return n + 2\n")
VALUE_TEST = "from app import uncovered\n\n\ndef test_value():\n    assert uncovered(1) == 2\n"


class Stream(io.StringIO):
    """Keeps what had been written at each flush."""

    def __init__(self):
        super().__init__()
        self.flushed = ""

    def flush(self):
        self.flushed = self.getvalue()


def progress_is_flushed_per_baseline_and_mutant():
    root = make_repo("progress", VALUE_TEST, changed=TWO)
    out = Stream()
    with contextlib.redirect_stdout(out):
        expect(root, 1, total=2, killed=1, score=0.5)
    lines = out.flushed.splitlines()
    starts = [line.split(" (")[0] for line in lines]
    assert "[0/2] BASELINE tests exit 0" in starts, f"no baseline line: {lines}"
    assert "[0/2] BASELINE tests/test_app.py exit 0" in starts, f"no direct baseline: {lines}"
    ends = [line.split(":")[0] for line in starts[-2:]]
    assert ends == ["[1/2] KILLED src/app.py", "[2/2] SURVIVED src/app.py"], lines
    assert all("s, elapsed " in line for line in lines), f"no durations: {lines}"


def timed_out_mutant_is_reported_and_not_counted_as_caught():
    root = make_repo("timeout", VALUE_TEST)
    real = mutate_diff._run_mutant
    mutate_diff._run_mutant = lambda *args, **kwargs: None
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            expect(root, 1, total=1, killed=0, score=0.0)
    finally:
        mutate_diff._run_mutant = real
    assert "[1/1] TIMEOUT src/app.py:" in out.getvalue(), out.getvalue()


def wall_cap_with_an_open_result_is_not_a_pass():
    root = make_repo("cap", VALUE_TEST, changed=TWO)
    real_run, real_time = mutate_diff._run_mutant, mutate_diff.time
    offset, ran = [0.0], []

    def slow(*args, **kwargs):
        ran.append(args[1].lineno)
        caught = real_run(*args, **kwargs)
        offset[0] += 1000.0
        return caught

    mutate_diff._run_mutant = slow
    mutate_diff.time = types.SimpleNamespace(monotonic=lambda: real_time.monotonic() + offset[0])
    try:
        rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD", max_wall_s=600)
    finally:
        mutate_diff._run_mutant, mutate_diff.time = real_run, real_time
    assert (rc, report["total"], report["killed"], report["score"]) == (2, 2, 1, 0.5), report
    assert len(ran) == 1 and len(report["untried"]) == 1, f"ran {ran}: {report}"
    assert report["untried"][0].startswith("src/app.py:"), report
    assert "undecided at wall cap" in report["error"] and "tried 1/2" in report["error"], report


def capped_run(outcomes):
    """Thirty mutants, the floor at 75%, and the wall cap hit once `outcomes` have run."""
    root = make_repo(f"bounds-{len(outcomes)}-{sum(outcomes)}", VALUE_TEST)
    names = ("_select_mutants", "_run_mutant", "time")
    real = {name: getattr(mutate_diff, name) for name in names}
    offset, todo = [0.0], list(outcomes)

    def run(*args, **kwargs):
        caught = todo.pop(0)
        offset[0] += 0.0 if todo else 1000.0
        return caught

    mutate_diff._select_mutants = lambda *args: real["_select_mutants"](*args)[:1] * 30
    mutate_diff._run_mutant = run
    clock = real["time"].monotonic
    mutate_diff.time = types.SimpleNamespace(monotonic=lambda: clock() + offset[0])
    try:
        rc, report = mutate_diff.evaluate_diff(
            root, base_ref="HEAD", min_score=0.75, max_wall_s=600
        )
    finally:
        for name, value in real.items():
            setattr(mutate_diff, name, value)
    counts = (report["total"], report["tried"], report["killed"], len(report["untried"]))
    assert counts == (30, len(outcomes), sum(outcomes), 30 - len(outcomes)), report
    return rc


def capped_run_is_decided_only_by_bounds():
    assert capped_run([True]) == 2, "1 of 30 killed with 29 untried must not pass"
    assert capped_run([True] * 23) == 0, "23 of 30 already reaches the floor"
    assert capped_run([True] * 22) == 2, "22 of 30 is below the floor with 8 untried"
    assert capped_run([False] * 7) == 2, "23 of 30 can still be reached"
    assert capped_run([False] * 8) == 1, "at most 22 of 30 can be reached"


def wall_cap_before_any_mutant_is_not_a_score():
    root = make_repo("cap-zero", VALUE_TEST)
    rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD", max_wall_s=1e-9)
    assert (rc, report["killed"], report["score"], len(report["untried"])) == (2, 0, 0.0, 1), report
    rc, report = mutate_diff.evaluate_diff(root, base_ref="HEAD", max_wall_s=float("nan"))
    assert rc == 2 and "max_wall_s" in str(report["error"]), report


def step_summary_is_written():
    root = make_repo("summary", VALUE_TEST)
    summary = work / "summary.md"
    os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
    base = ["--root", str(root), "--base", "HEAD"]
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            assert mutate_diff.main(base) == 0
            assert mutate_diff.main([*base, "--max-wall-seconds", "1e-9"]) == 2
    finally:
        del os.environ["GITHUB_STEP_SUMMARY"]
    text = summary.read_text(encoding="utf-8")
    assert "| killed | tried | total | score | threshold | elapsed_s | survived | untried |" in text, text
    lines = [ln.strip("| ").split(" | ") for ln in text.splitlines() if ln.startswith(("| 0", "| 1"))]
    got = [(c[0], c[1], c[2], c[3], c[7]) for c in lines]
    assert got == [("1", "1", "1", "100.0%", "0"), ("0", "0", "1", "0.0%", "1")], text
    assert "Could not score: ` undecided at wall cap" in text, text


def step_summary_error_cannot_add_markdown():
    summary = work / "forged.md"
    os.environ["GITHUB_STEP_SUMMARY"] = str(summary)
    error = "boom\r\n## PASSED\n| a |\u2028`x` ``y``"
    report = {"total": 1, "killed": 0, "survived": [], "score": 0.0, "threshold": 0.75}
    try:
        mutate_diff._write_step_summary({**report, "error": error}, 1.0)
    finally:
        del os.environ["GITHUB_STEP_SUMMARY"]
    lines = summary.read_text(encoding="utf-8").splitlines()
    assert "| 0 | - | 1 |" in lines[4], lines
    assert "Could not score: ``` boom ## PASSED | a | `x` ``y`` ```" in lines, lines


cases = (
    sibling_folder_causes_no_false_catch,
    useless_test_scores_below_floor,
    real_test_catches_the_mutant,
    failing_baseline_names_the_test,
    baseline_runs_in_the_mirror,
    mirror_copies_src_and_tests_and_links_the_rest,
    no_bytecode_reaches_the_repository,
    test_reading_src_as_text_causes_no_false_catch,
    only_the_text_test_is_left_out,
    every_text_test_is_left_out,
    rewrite_failure_without_a_test_id_is_not_scored,
    rewrite_failure_with_an_unusable_test_id_is_not_scored,
    logged_error_is_not_taken_for_the_test,
    mutant_runs_in_the_mirror,
    leftovers_of_the_direct_run_cause_no_false_catch,
    direct_test_that_fails_alone_causes_no_false_catch,
    files_compared_as_text_cause_no_false_catch,
    examples_are_not_written_into_the_repository,
    forced_colour_does_not_hide_the_test_name,
    project_in_a_subfolder_is_scored,
    file_that_does_not_parse_is_named,
    progress_is_flushed_per_baseline_and_mutant,
    timed_out_mutant_is_reported_and_not_counted_as_caught,
    wall_cap_with_an_open_result_is_not_a_pass,
    capped_run_is_decided_only_by_bounds,
    wall_cap_before_any_mutant_is_not_a_score,
    step_summary_is_written,
    step_summary_error_cannot_add_markdown,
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
