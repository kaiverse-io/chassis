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

echo "ok: anti-slop, enforcer map, mutation gate, formal sync, and preflight verified"
