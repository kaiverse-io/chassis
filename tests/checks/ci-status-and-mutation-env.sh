#!/usr/bin/env bash
# ci-remote --status reports pass/fail/pending for HEAD, and mutate_diff.py hides credentials from tests.
set -euo pipefail

tmpdir="$1"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# 1. ci-remote --status exit codes and failed log tail, against a stub gh.
mkdir -p "$work/bin" "$work/repo"
cat > "$work/bin/gh" <<'SH'
#!/usr/bin/env bash
if [ "$1 $2" = "run list" ]; then
  [ -z "$STUB_RUNS" ] || printf '%b\n' "$STUB_RUNS"
elif [ "$1 $2" = "run view" ]; then
  echo "log tail for $3"
fi
SH
chmod +x "$work/bin/gh"
git -C "$work/repo" init -q
git -C "$work/repo" -c user.name=t -c user.email=t@e.com -c commit.gpgsign=false commit -q --allow-empty -m "chore: init"

expect_status() {
  local want="$1" runs="$2" got=0
  (cd "$work/repo" && PATH="$work/bin:$PATH" STUB_RUNS="$runs" bash "$tmpdir/scripts/ci-remote" --status) >"$work/out" 2>&1 || got=$?
  [ "$got" -eq "$want" ] || { echo "FAIL: ci-remote --status exited $got, expected $want for: $runs"; cat "$work/out"; exit 1; }
}
ok='1\tcompleted\tsuccess\tCI\tu1'
skipped='2\tcompleted\tskipped\tDispatch\tu2'
failed='3\tcompleted\tfailure\tGate\tu3'
held='4\tcompleted\taction_required\tGate\tu4'
pending='5\tin_progress\t-\tImage\tu5'
expect_status 0 "$ok\n$skipped"
expect_status 8 "$ok\n$pending"
expect_status 8 ""
expect_status 1 "$held"
expect_status 1 "$failed\n$pending\n$ok"
grep -q 'log tail for 3' "$work/out" || { echo "FAIL: ci-remote --status omitted the failed log tail"; exit 1; }
grep -q 'Image' "$work/out" || { echo "FAIL: ci-remote --status stopped at the first failure"; exit 1; }

# 2. Test subprocesses started by mutate_diff.py must not see credential-named variables.
GH_TOKEN=x OPENAI_API_KEY=x PGPASSWORD=x AWS_SECRET_ACCESS_KEY=x SSH_AUTH_SOCK=x MY_SERVICE_TOKEN=x \
  AUTHOR=keep TOKENIZERS_PARALLELISM=keep PYTHONPATH=/keep \
  python3 - "$tmpdir/scripts" <<'PY'
import pathlib
import sys

sys.path.insert(0, sys.argv[1])
import mutate_diff

env = mutate_diff._scrubbed_test_env(pathlib.Path("/shadow"))
leaked = {
    "GH_TOKEN", "OPENAI_API_KEY", "PGPASSWORD", "AWS_SECRET_ACCESS_KEY", "SSH_AUTH_SOCK", "MY_SERVICE_TOKEN",
} & env.keys()
assert not leaked, f"FAIL: credentials reach test subprocesses: {sorted(leaked)}"
assert env["AUTHOR"] == env["TOKENIZERS_PARALLELISM"] == "keep", "FAIL: scrub removed unrelated variables"
assert env["PYTHONPATH"] == "/shadow:/keep", f"FAIL: PYTHONPATH={env['PYTHONPATH']!r}"
assert "PATH" in env, "FAIL: scrub removed PATH"

calls = []
real_run = mutate_diff.subprocess.run


def spy(*args, **kwargs):
    calls.append(kwargs.get("env"))
    return mutate_diff.subprocess.CompletedProcess(args[0], 1, "", "")


mutate_diff.subprocess.run = spy
root = pathlib.Path(sys.argv[1]).parent
source = next((root / "src").rglob("*.py"))
mutant = mutate_diff.Mutant(str(source.relative_to(root)), 1, "noop", source.read_text(encoding="utf-8"))
mutate_diff._run_baseline_pytest(root, sys.executable, timeout_s=5)
mutate_diff._run_mutant(root, mutant, py_exe=sys.executable, timeout_s=5)
mutate_diff.subprocess.run = real_run
assert len(calls) >= 2, f"FAIL: expected baseline and mutant runs, saw {len(calls)}"
assert all(e is not None and "GH_TOKEN" not in e for e in calls), "FAIL: a pytest run inherits credentials"
PY

echo "ok: ci-remote --status exit contract and mutate_diff credential scrubbing verified"
