#!/usr/bin/env bash
# Stamped CI: checks and tests run in parallel, mutation follows tests, the required `CI` job
# cannot pass without all three,
# gitleaks scans once per run, and Python output is unbuffered.
set -euo pipefail
tmpdir="$1"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -a "$tmpdir/." "$work/"
cd "$work"

ci=.github/workflows/ci.yaml
for wf in "$ci" .github/workflows/adlc-gate.yaml; do
  grep -qE '^  PYTHONUNBUFFERED: "1"$' "$wf" || { echo "FAIL: $wf does not set PYTHONUNBUFFERED"; exit 1; }
done

[ "$(grep -c 'gitleaks detect' "$ci")" -eq 1 ] || { echo "FAIL: $ci does not run gitleaks detect exactly once"; exit 1; }
grep -qE '^ +GITLEAKS_SCANNED: "1"$' "$ci" || { echo "FAIL: $ci lets the lint step scan a second time"; exit 1; }
grep -qF '"${GITLEAKS_SCANNED:-}" != "1" ]; then gitleaks detect' justfile || {
  echo "FAIL: the lint recipe does not scan on its own when the workflow has not"; exit 1
}
grep -q -- '--durations=25' justfile || { echo "FAIL: the test recipe does not list slow tests"; exit 1; }

python3 - "$ci" "$work/gate.sh" <<'PY'
import pathlib, re, sys, textwrap

text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
parts = re.split(r"(?m)^  (\w+):\n(?=    name: )", text.split("\njobs:\n", 1)[1])
jobs = dict(zip(parts[1::2], parts[2::2]))
assert list(jobs) == ["checks", "tests", "mutation", "ci"], f"FAIL: jobs are {list(jobs)}"
assert "needs:" not in jobs["checks"] + jobs["tests"], "FAIL: checks and tests are not parallel"
need = {
    "checks": ["run: python3 scripts/ocr_preview.py"],
    "tests": ["        run: just ci-test\n", "        run: just ci-crap\n", "CRAP_BASE: "],
    "mutation": ["    needs: [tests]\n", "    if: github.event_name == 'pull_request'\n", "--max-wall-seconds 900"],
    "ci": ["    name: CI\n", "    needs: [checks, tests, mutation]\n", "    if: always()\n"],
}
for job, needles in need.items():
    for needle in needles:
        assert needle in jobs[job], f"FAIL: {job} job is missing {needle!r}"
assert jobs["tests"].index("just ci-test") < jobs["tests"].index("just ci-crap")
assert "-artifact@" not in text, "FAIL: coverage no longer needs an artifact"
gate = jobs["ci"]
uses = re.findall(r"uses: ([^@\s]+)@", gate)
assert uses == ["step-security/harden-runner"], f"FAIL: CI job uses {uses}"
assert len(re.findall(r"(?m)^ +run:", gate)) == 1, "FAIL: CI job must be one shell step"
for banned in ("checkout", "uv ", "install"):
    assert banned not in gate.lower(), f"FAIL: CI job mentions {banned!r}"
for var, expr in (("CHECKS", "needs.checks.result"), ("TESTS", "needs.tests.result"),
                  ("MUTATION", "needs.mutation.result"), ("EVENT", "github.event_name")):
    assert f"{var}: ${{{{ {expr} }}}}\n" in gate, f"FAIL: {var} is not wired to {expr}"
pathlib.Path(sys.argv[2]).write_text(textwrap.dedent(gate.split("        run: |\n", 1)[1]), encoding="utf-8")
PY

for checks in success failure cancelled skipped; do
  for tests in success failure cancelled skipped; do
    for mutation in success failure cancelled skipped; do
      for event in push pull_request; do
        want=1
        if [ "$checks/$tests/$mutation" = success/success/success ]; then want=0; fi
        if [ "$checks/$tests/$mutation/$event" = success/success/skipped/push ]; then want=0; fi
        got=0
        CHECKS=$checks TESTS=$tests MUTATION=$mutation EVENT=$event bash -e "$work/gate.sh" >/dev/null || got=1
        [ "$got" = "$want" ] || { echo "FAIL: CI gate exit $got for $checks/$tests/$mutation on $event"; exit 1; }
      done
    done
  done
done
if command -v zizmor >/dev/null 2>&1; then
  zizmor --offline --min-severity medium .github/workflows >/dev/null || { echo "FAIL: zizmor rejects the stamped workflows"; exit 1; }
fi

just _ci-gate-integrity >/dev/null || { echo "FAIL: gate-integrity fails on a fresh stamp"; exit 1; }
grep -qF 'gitleaks: skipped in ci-lint' justfile || {
  echo "FAIL: the lint recipe says nothing when it skips the secret scan"; exit 1
}
cp "$ci" "$work/ci.orig"
for weaken in or-true exit-code if-after if-after-blank if-first continuation; do
  python3 - "$ci" "$weaken" <<'PY'
import pathlib, sys

p = pathlib.Path(sys.argv[1])
run = "        run: gitleaks detect --source . --verbose --redact\n"
name = "      - name: Secret scan (gitleaks)\n"
old, new = {
    "or-true": (run, run[:-1] + " || true\n"),
    "exit-code": (run, run[:-1] + " --exit-code 0\n"),
    "if-after": (run, run + "        if: github.event_name == 'never'\n"),
    "if-after-blank": (run, run + "\n        # off\n        if: github.event_name == 'never'\n"),
    "if-first": (name, "      - if: github.event_name == 'never'\n        name: Secret scan\n"),
    "continuation": (run, run + "          || true\n"),
}[sys.argv[2]]
text = p.read_text(encoding="utf-8")
assert text.count(old) == 1, f"FAIL: cannot apply {sys.argv[2]}"
p.write_text(text.replace(old, new), encoding="utf-8")
PY
  if just _ci-gate-integrity >/dev/null 2>&1; then
    echo "FAIL: gate-integrity passed with the secret scan weakened ($weaken)"; exit 1
  fi
  cp "$work/ci.orig" "$ci"
done

python3 - <<'PY'
import pathlib

p = pathlib.Path(".github/workflows/ci.yaml")
lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
p.write_text("".join(ln for ln in lines if "gitleaks detect" not in ln), encoding="utf-8")
PY
if just _ci-gate-integrity >/dev/null 2>&1; then
  echo "FAIL: gate-integrity passed with the secret scan removed and the recipe's scan switched off"; exit 1
fi

# A hung test ends the run with a traceback; TEST_ARGS overrides the 300 s limit.
grep -qF -- '-o faulthandler_timeout=300 -o faulthandler_exit_on_timeout=true ${TEST_ARGS:-}' justfile || {
  echo "FAIL: the test recipe has no hung-test timeout ahead of TEST_ARGS"; exit 1
}
grep -qF '"pytest>=9.0"' pyproject.toml || { echo "FAIL: faulthandler_exit_on_timeout needs pytest>=9.0"; exit 1; }
printf 'import time\n\n\ndef test_hangs() -> None:\n    time.sleep(60)\n' > tests/test_hang.py
SECONDS=0
if out=$(TEST_ARGS="-o faulthandler_timeout=2 tests/test_hang.py" just ci-test 2>&1); then
  echo "FAIL: a hung test did not fail the run"; exit 1
fi
[ "$SECONDS" -lt 50 ] || { echo "FAIL: the hung test ran to completion ($SECONDS s)"; exit 1; }
grep -qF 'Timeout (0:00:02)!' <<<"$out" && grep -qE 'test_hang\.py", line [0-9]+ in test_hangs' <<<"$out" || {
  echo "FAIL: no traceback for the hung test"; echo "$out" | tail -20; exit 1
}
rm tests/test_hang.py

echo "ok: stamped CI runs parallel jobs behind CI with a single secret scan"
