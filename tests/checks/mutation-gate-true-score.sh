#!/usr/bin/env bash
# mutate_diff.py scores mutants in a folder shaped like the repository, so only src/ differs.
set -euo pipefail

tmpdir="$1"
py="$(cd "$tmpdir" && uv run python -c 'import sys; print(sys.executable)')"

"$py" - "$tmpdir/scripts" <<'PY'
import atexit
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


def baseline_runs_in_the_mirror():
    root = make_repo("baseline", SIBLING_TEST)
    runs = []
    real_run = subprocess.run

    def spy(cmd, **kwargs):
        runs.append((cmd, kwargs["cwd"], kwargs["env"]))
        return real_run(cmd, **kwargs)

    mutate_diff.subprocess.run = spy
    try:
        error, _ = mutate_diff._run_baseline_pytest(root, sys.executable, timeout_s=60)
    finally:
        mutate_diff.subprocess.run = real_run
    assert error is None, f"baseline failed: {error}"
    [(cmd, cwd, env)] = runs
    cwd = Path(cwd)
    assert cwd != root, "baseline ran in the real repository folder"
    first = env["PYTHONPATH"].split(os.pathsep)[0]
    assert first == str(cwd / "src"), f"copied src is not first on PYTHONPATH: {first}"
    assert cmd[-1] == str(cwd / "tests"), f"baseline tests are outside the mirror: {cmd[-1]}"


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


cases = (
    sibling_folder_causes_no_false_catch,
    useless_test_scores_below_floor,
    real_test_catches_the_mutant,
    failing_baseline_names_the_test,
    baseline_runs_in_the_mirror,
    mirror_copies_src_and_links_the_rest,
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
