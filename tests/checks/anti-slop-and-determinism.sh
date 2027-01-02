#!/usr/bin/env bash
# End-to-end verification of the anti-slop & deterministic verification stack:
# - scripts/check_anti_slop.py (AST-SLOP-001..003, TOK-SLOP-004..006, MD-SLOP-007, AST-SLOP-008, PROSE-SLOP-009)
# - scripts/mutate_diff.py (exposes assertion-theatre tests on changed src/ hunks)
# - scripts/check_formal_models.py (sync_commit drift + deterministic .fsm.json -> .mmd compilation)
# - just _ci-rule-enforcers, just _ci-commits, and sub-second `just preflight`
set -euo pipefail

tmpdir="$1"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -a "$tmpdir/." "$work/"
cd "$work"

export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@e.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@e.com
git config commit.gpgsign false
git add -A && git commit -q -m "chore: baseline stamp" || true

# 1. Clean default stamp must pass check_anti_slop.py, _ci-rule-enforcers, _ci-commits, and preflight.
python3 scripts/check_anti_slop.py
just _ci-rule-enforcers
just _ci-commits
just preflight

pkg=$(sed -n 's/^python_package_name: //p' .copier-answers.yml)

# 2. Every anti-slop rule ID must trigger on its corresponding slop defect.
slop=$(mktemp -d)
trap 'rm -rf "$work" "$slop"' EXIT
cp -a "$work/." "$slop/"
mkdir -p "$slop/src/$pkg" "$slop/tests"

cat > "$slop/src/$pkg/sloppy.py" <<'PY'
import time

# ----------------------------------------
# TODO: clean this up eventually
# HACK: temporary bypass
# Step 1: narrate obvious code
def compute_value() -> int:
    # Return one
    # Repeat comment a
    # Repeat comment b
    # Repeat comment c
    # Repeat comment d
    time.sleep(0.01)  # noqa
    x = 1  # type: ignore
    y = x + 1
    z = y + 1
    a = z + 1
    b = a + 1
    c = b + 1
    d = c + 1
    e = d + 1
    f = e + 1
    g = f + 1
    h = g + 1
    i = h + 1
    j = i + 1
    k = j + 1
    m = k + 1
    n = m + 1
    p = n + 1
    q = p + 1
    r = q + 1
    s = r + 1
    t = s + 1
    u = t + 1
    v = u + 1
    w = v + 1
    x2 = w + 1
    y2 = x2 + 1
    z2 = y2 + 1
    a2 = z2 + 1
    b2 = a2 + 1
    return b2
PY

cat > "$slop/tests/test_theatre.py" <<'PY'
from unittest.mock import MagicMock


def test_no_assert() -> None:
    m = MagicMock()
    m.run()


def test_tautology() -> None:
    assert True
PY

printf '# Stray notes\n' > "$slop/NOTES.md"
printf '\n- We delve into a vibrant tapestry in order to utilize context.\n' >> "$slop/AGENTS.md"

set +e
slop_out=$(cd "$slop" && python3 scripts/check_anti_slop.py 2>&1)
slop_rc=$?
set -e
[ "$slop_rc" -ne 0 ] || { echo "FAIL: check_anti_slop.py passed on synthetic slop corpus"; exit 1; }
for code in AST-SLOP-001 AST-SLOP-002 AST-SLOP-003 TOK-SLOP-004 TOK-SLOP-005 TOK-SLOP-006 MD-SLOP-007 AST-SLOP-008 PROSE-SLOP-009; do
  grep -q "$code" <<<"$slop_out" || {
    echo "FAIL: check_anti_slop.py missed $code"
    echo "$slop_out"
    exit 1
  }
done

# 2b. .anti-slop-baseline.txt diff-ratchet: tolerates locked legacy counts, fails on new slop.
(cd "$slop" && python3 scripts/check_anti_slop.py --write-baseline)
test -f "$slop/.anti-slop-baseline.txt" || { echo "FAIL: --write-baseline did not create baseline"; exit 1; }
(cd "$slop" && python3 scripts/check_anti_slop.py)
printf '# Stray notes 2\n' > "$slop/NOTES2.md"
if (cd "$slop" && python3 scripts/check_anti_slop.py >/dev/null 2>&1); then
  echo "FAIL: check_anti_slop.py baseline ratchet missed newly added NOTES2.md"
  exit 1
fi

# 2c. Hardened bypass regressions (#93): custom fixture/parametrize/patch, sleep aliases,
# core/adapters, foo_test.py, tautologies, single-digit citations, prose growth, BiDi U+202E.
bypass=$(mktemp -d)
trap 'rm -rf "$work" "$slop" "$bypass"' EXIT
cp -a "$work/." "$bypass/"
mkdir -p "$bypass/src/$pkg/core/adapters" "$bypass/tests"
cat > "$bypass/src/$pkg/core/adapters/sleepy.py" <<'PY'
from time import sleep


def wait_a() -> None:
    # Single-digit #1 should not count as a citation
    sleep(0.01)


def wait_b() -> None:
    import time as t
    t.sleep(0.01)
PY
cat > "$bypass/src/$pkg/bidi.py" <<'PY'
def check() -> str:
    return "ok"
PY
python3 - "$bypass/src/$pkg/bidi.py" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
p.write_text('def check() -> str:\n    # \u202e hidden bidi\n    return "ok"\n', encoding="utf-8")
PY
cat > "$bypass/tests/foo_test.py" <<'PY'
from unittest.mock import patch


def test_patch_only(custom_fixture: object) -> None:
    with patch("pkg.fn") as m:
        m.return_value = 1


def test_const_tautology() -> None:
    assert 1


def test_const_cmp_tautology() -> None:
    assert 1 != 2
PY
set +e
bypass_out=$(cd "$bypass" && python3 scripts/check_anti_slop.py 2>&1)
bypass_rc=$?
set -e
[ "$bypass_rc" -ne 0 ] || { echo "FAIL: check_anti_slop.py missed #93 bypass corpus"; exit 1; }
for code in AST-SLOP-003 AST-SLOP-008 SEC-SLOP-010; do
  grep -q "$code" <<<"$bypass_out" || {
    echo "FAIL: check_anti_slop.py missed $code on #93 bypass corpus"
    echo "$bypass_out"
    exit 1
  }
done
grep -q "foo_test.py" <<<"$bypass_out" || {
  echo "FAIL: check_anti_slop.py did not scan tests/foo_test.py"
  echo "$bypass_out"
  exit 1
}
# TOK-SLOP-006 baseline growth must fail when prose comments increase beyond locked baseline.
printf '# extra prose line 1\n# extra prose line 2\n' >> "$slop/src/$pkg/sloppy.py"
if (cd "$slop" && python3 scripts/check_anti_slop.py >/dev/null 2>&1); then
  echo "FAIL: TOK-SLOP-006 baseline ratchet missed prose comment growth"
  exit 1
fi

# 3. _ci-rule-enforcers must reject a phantom enforcer ID in AGENTS.md.
bad_enforcer=$(mktemp -d)
trap 'rm -rf "$work" "$slop" "$bad_enforcer"' EXIT
cp -a "$work/." "$bad_enforcer/"
python3 - "$bad_enforcer/AGENTS.md" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
p.write_text(
    p.read_text().replace(
        "| Significant architectural",
        "| Fake check | `opengrep:nonexistent-phantom-rule` |\n| Significant architectural",
    )
)
PY
if (cd "$bad_enforcer" && just _ci-rule-enforcers >/dev/null 2>&1); then
  echo "FAIL: _ci-rule-enforcers accepted nonexistent opengrep rule ID"
  exit 1
fi

# 4. _ci-commits must reject Co-authored-by trailers and non-conventional subjects.
git checkout -q -b feat/test-gates
base_sha=$(git rev-parse HEAD)
printf 'x\n' > docs/note.md
git add docs/note.md
git commit -q -m $'feat: add note\n\nCo-authored-by: Bot <bot@example.com>'
if BASE_SHA="$base_sha" just _ci-commits >/dev/null 2>&1; then
  echo "FAIL: _ci-commits accepted Co-authored-by trailer"
  exit 1
fi
git reset -q --hard "$base_sha"

# 4b. _ci-commits must allow GitHub's auto-appended github-actions[bot] trailer on release-please commits.
printf 'y\n' > docs/note.md
git add docs/note.md
git commit -q -m $'chore(main): release 1.0.0 (#10)\n\nCo-authored-by: github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>'
if ! just _ci-commits >/dev/null 2>&1; then
  echo "FAIL: _ci-commits rejected github-actions[bot] trailer on release-please commit"
  exit 1
fi
git reset -q --hard "$base_sha"

# 4c. _ci-commits must still reject non-bot Co-authored-by trailers on release-please commits.
printf 'z\n' > docs/note.md
git add docs/note.md
git commit -q -m $'chore(main): release 1.0.0 (#10)\n\nCo-authored-by: Bot <bot@example.com>'
if just _ci-commits >/dev/null 2>&1; then
  echo "FAIL: _ci-commits accepted non-bot Co-authored-by trailer on release-please commit"
  exit 1
fi
git reset -q --hard "$base_sha"

# 5. mutate_diff.py must fail weak tests and pass strong boundary assertions.
cat > "src/$pkg/pricing.py" <<'PY'
"""Pricing boundary check."""


def eligible_for_discount(spend: int) -> bool:
    """Return True when spend reaches 100."""
    return spend >= 100
PY
cat > tests/test_pricing.py <<PY
from $pkg.pricing import eligible_for_discount


def test_weak_coverage_only() -> None:
    assert isinstance(eligible_for_discount(150), bool)
PY
git add "src/$pkg/pricing.py" tests/test_pricing.py
git commit -q -m "feat: add pricing module"

if uv run python scripts/mutate_diff.py --base "$base_sha" >/dev/null 2>&1; then
  echo "FAIL: mutate_diff.py passed weak coverage-theatre test"
  exit 1
fi

cat > tests/test_pricing.py <<PY
from $pkg.pricing import eligible_for_discount


def test_exact_boundary() -> None:
    assert eligible_for_discount(100) is True
    assert eligible_for_discount(99) is False
PY
git add tests/test_pricing.py
git commit -q -m "test: pin exact discount boundary"
uv run python scripts/mutate_diff.py --base "$base_sha" >/dev/null

# 6. check_formal_models.py compiles .fsm.json -> .mmd and detects sync_commit drift.
sync_sha=$(git rev-parse HEAD)
mkdir -p docs/models
cat > docs/models/order.fsm.json <<JSON
{
  "covers": ["src/$pkg/pricing.py"],
  "sync_commit": "$sync_sha",
  "initial": "Pending",
  "terminal": ["Settled"],
  "transitions": [
    {"from": "Pending", "to": "Settled", "action": "capture", "guard": "eligible"}
  ]
}
JSON
if python3 scripts/check_formal_models.py >/dev/null 2>&1; then
  echo "FAIL: check_formal_models.py passed when compiled .mmd chart was missing"
  exit 1
fi
python3 scripts/check_formal_models.py --write-charts
test -f docs/models/order.mmd || { echo "FAIL: order.mmd was not compiled"; exit 1; }
python3 scripts/check_formal_models.py
git add docs/models/order.fsm.json docs/models/order.mmd
git commit -q -m "docs: add formal order FSM"

printf '\n# [Why: ADR-001] boundary constant\n' >> "src/$pkg/pricing.py"
git add "src/$pkg/pricing.py"
git commit -q -m "refactor: touch covered pricing module"
if python3 scripts/check_formal_models.py >/dev/null 2>&1; then
  echo "FAIL: check_formal_models.py missed sync_commit drift after covered src/ change"
  exit 1
fi

# 7. Hardened mutate_diff.py & check_formal_models.py regressions (#93).
if python3 scripts/mutate_diff.py --base nonexistent-ref-999999 >/dev/null 2>&1; then
  echo "FAIL: mutate_diff.py exited 0 on invalid --base ref"
  exit 1
else
  m_rc=$?
  [ "$m_rc" -eq 2 ] || { echo "FAIL: mutate_diff.py invalid --base exited $m_rc (expected 2)"; exit 1; }
fi
cat > "src/$pkg/untracked_mod.py" <<'PY'
def is_pos(x: int) -> bool:
    return x > 0
PY
if uv run python scripts/mutate_diff.py --base "$base_sha" >/dev/null 2>&1; then
  echo "FAIL: mutate_diff.py passed with untested untracked src/ module"
  exit 1
fi
rm -f "src/$pkg/untracked_mod.py"

bad_fsm=$(mktemp -d)
trap 'rm -rf "$work" "$slop" "$bypass" "$bad_enforcer" "$bad_fsm"' EXIT
cp -a "$work/." "$bad_fsm/"
rm -f "$bad_fsm/docs/models/order.fsm.json" "$bad_fsm/docs/models/order.mmd"
mkdir -p "$bad_fsm/docs/models"
bad_sha=$(cd "$bad_fsm" && git rev-parse HEAD)
cat > "$bad_fsm/docs/models/bad.fsm.json" <<JSON
{
  "covers": ["README.md"],
  "sync_commit": "$bad_sha",
  "initial": "A",
  "terminal": ["B"],
  "transitions": [{"from": "A", "to": "B", "action": "go", "guard": "ok"}]
}
JSON
cat > "$bad_fsm/docs/models/bad.mmd" <<'MMD'
stateDiagram-v2
    [*] --> A
    A --> B: go [ok]
    B --> [*]
MMD
bad_out=$(cd "$bad_fsm" && python3 scripts/check_formal_models.py 2>&1) && {
  echo "FAIL: check_formal_models.py accepted covers without any code path"
  exit 1
}
printf '%s' "$bad_out" | grep -q 'must include at least one code path' || {
  echo "FAIL: unexpected diagnostic for bad.fsm.json: $bad_out"
  exit 1
}

# Disguised non-code path (scripts/../README.md) must also be rejected with the exact diagnostic.
disguised_fsm="$work/disguised_fsm"
cp -a "$bad_fsm/." "$disguised_fsm/"
sed 's/"README.md"/"scripts\/..\/README.md"/' "$disguised_fsm/docs/models/bad.fsm.json" > "$disguised_fsm/d.tmp"
mv "$disguised_fsm/d.tmp" "$disguised_fsm/docs/models/bad.fsm.json"
disg_out=$(cd "$disguised_fsm" && python3 scripts/check_formal_models.py 2>&1) && {
  echo "FAIL: check_formal_models.py accepted disguised non-code covers path"
  exit 1
}
printf '%s' "$disg_out" | grep -q 'must include at least one code path' || {
  echo "FAIL: unexpected diagnostic for disguised_fsm: $disg_out"
  exit 1
}

# Arbitrary chart_file outside model directories must be rejected even with --write-charts.
evil_chart="$work/evil_chart"
cp -a "$bad_fsm/." "$evil_chart/"
cat > "$evil_chart/docs/models/evil.fsm.json" <<JSON
{
  "covers": ["src/$pkg/pricing.py"],
  "chart_file": ".git/config",
  "initial": "A",
  "terminal": ["B"],
  "transitions": [{"from": "A", "to": "B", "action": "go"}]
}
JSON
if (cd "$evil_chart" && python3 scripts/check_formal_models.py --write-charts >/dev/null 2>&1); then
  echo "FAIL: check_formal_models.py allowed chart_file=.git/config"
  exit 1
fi

# 8. Squash-safe covers_sha256 freshness + drift + optional real quint verification.
hash_fsm="$work/hash_fsm"
mkdir -p "$hash_fsm/src/$pkg" "$hash_fsm/docs/models"
cat > "$hash_fsm/src/$pkg/gate.py" <<'PY'
def allow(ok: bool) -> bool:
    return ok
PY
cat > "$hash_fsm/docs/models/gate.fsm.json" <<JSON
{
  "covers": ["src/$pkg/gate.py"],
  "covers_sha256": "0000000000000000000000000000000000000000000000000000000000000000",
  "initial": "Closed",
  "terminal": ["Open"],
  "transitions": [{"from": "Closed", "to": "Open", "action": "unlock", "guard": "ok"}]
}
JSON
(cd "$hash_fsm" && python3 "$tmpdir/scripts/check_formal_models.py" --write-charts >/dev/null 2>&1) || true
if (cd "$hash_fsm" && python3 "$tmpdir/scripts/check_formal_models.py" >/dev/null 2>&1); then
  echo "FAIL: check_formal_models.py accepted wrong covers_sha256"
  exit 1
fi
real_hash=$(cd "$hash_fsm" && python3 "$tmpdir/scripts/check_formal_models.py" --print-hashes | awk '{print $2}')
sed "s/0000000000000000000000000000000000000000000000000000000000000000/$real_hash/" "$hash_fsm/docs/models/gate.fsm.json" > "$hash_fsm/g.tmp"
mv "$hash_fsm/g.tmp" "$hash_fsm/docs/models/gate.fsm.json"
(cd "$hash_fsm" && python3 "$tmpdir/scripts/check_formal_models.py" >/dev/null) || {
  echo "FAIL: check_formal_models.py rejected matching covers_sha256"
  exit 1
}
printf '\n# drift\n' >> "$hash_fsm/src/$pkg/gate.py"
if (cd "$hash_fsm" && python3 "$tmpdir/scripts/check_formal_models.py" >/dev/null 2>&1); then
  echo "FAIL: check_formal_models.py missed covers_sha256 drift after covered edit"
  exit 1
fi

if command -v quint >/dev/null 2>&1; then
  qdir="$work/qtest"
  mkdir -p "$qdir/src/$pkg" "$qdir/docs/models"
  printf 'x = 1\n' > "$qdir/src/$pkg/counter.py"
  cat > "$qdir/docs/models/counter.qnt" <<QNT
// covers: src/$pkg/counter.py
// covers_sha256: 0000000000000000000000000000000000000000000000000000000000000000
module counter {
  var n: int
  action init = { n' = 0 }
  action step = { n' = if (n < 3) n + 1 else n }
  val inv_bounded = n >= 0 and n <= 3
}
QNT
  qhash=$(cd "$qdir" && python3 "$tmpdir/scripts/check_formal_models.py" --print-hashes | awk '{print $2}')
  sed "s/0000000000000000000000000000000000000000000000000000000000000000/$qhash/" "$qdir/docs/models/counter.qnt" > "$qdir/c.tmp"
  mv "$qdir/c.tmp" "$qdir/docs/models/counter.qnt"
  (cd "$qdir" && python3 "$tmpdir/scripts/check_formal_models.py" --require-quint >/dev/null) || {
    echo "FAIL: check_formal_models.py rejected valid Quint model"
    exit 1
  }
  sed 's/n <= 3/n <= 1/' "$qdir/docs/models/counter.qnt" > "$qdir/c.tmp"
  mv "$qdir/c.tmp" "$qdir/docs/models/counter.qnt"
  if (cd "$qdir" && python3 "$tmpdir/scripts/check_formal_models.py" --require-quint >/dev/null 2>&1); then
    echo "FAIL: check_formal_models.py passed broken Quint invariant"
    exit 1
  fi
fi

# 9. A pass prints one summary line: model count, and whether Quint invariants ran (#116).
sum_dir="$work/summary"
mkdir -p "$sum_dir/src" "$sum_dir/docs/models"
py=$(command -v python3)
summary() { (cd "$sum_dir" && PATH="$1" "$py" "$tmpdir/scripts/check_formal_models.py"); }
out=$(summary "$PATH")
[ "$out" = "Formal models check passed: 0 models." ] || { echo "FAIL: empty summary was: $out"; exit 1; }
printf 'x = 1\n' > "$sum_dir/src/m.py"
printf -- '// covers: src/m.py\n// covers_sha256: %064d\nmodule m {}\n' 0 > "$sum_dir/docs/models/m.qnt"
h=$(cd "$sum_dir" && "$py" "$tmpdir/scripts/check_formal_models.py" --print-hashes)
[ "$h" = "$(printf 'docs/models/m.qnt\t%s' "${h##*$'\t'}")" ] || { echo "FAIL: --print-hashes output changed: $h"; exit 1; }
printf -- '// covers: src/m.py\n// covers_sha256: %s\nmodule m {}\n' "${h##*$'\t'}" > "$sum_dir/docs/models/m.qnt"
out=$(summary /nonexistent-bin)
[ "$out" = "Formal models check passed: 1 models; invariants of 1 .qnt models were not run (quint not on PATH)." ] || {
  echo "FAIL: summary without quint was: $out"; exit 1
}

echo "ok: anti-slop, enforcer map, mutation gate, formal sync, and preflight verified"
