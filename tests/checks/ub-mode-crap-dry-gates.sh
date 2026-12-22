#!/usr/bin/env bash
# T1 negative & positive checks for ub-mode skill and stdlib CRAP / DRY gates (#101).
set -euo pipefail
tmpdir="$1"

skill_dir="$tmpdir/.agents/skills/ub-mode"
for f in SKILL.md UPSTREAM.md LICENSE; do
  test -f "$skill_dir/$f" || { echo "FAIL: missing ub-mode/$f"; exit 1; }
done
lines=$(wc -l < "$skill_dir/SKILL.md")
[ "$lines" -le 100 ] || { echo "FAIL: ub-mode/SKILL.md has $lines lines (limit 100)"; exit 1; }
if grep -qiE 'push (straight |directly )?to `?main' "$skill_dir/SKILL.md" | grep -qvi 'never'; then
  echo "FAIL: ub-mode/SKILL.md conflicts with main-branch protection"
  exit 1
fi
grep -q '3da62bf3fcfd2034de41f30d920d2739e566171f' "$skill_dir/UPSTREAM.md" || {
  echo "FAIL: ub-mode/UPSTREAM.md missing pinned commit SHA"
  exit 1
}

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# 1. CRAP >= 10 negative exploit test (CC=9, 0% coverage -> CRAP=90.0)
mkdir -p "$work/src"
cat > "$work/src/risky.py" <<'PY'
def complex_untested(a, b, c, d, e, f, g, h):
    x = 0
    if a: x += 1
    if b: x += 1
    if c: x += 1
    if d: x += 1
    if e: x += 1
    if f: x += 1
    if g: x += 1
    if h: x += 1
    return x
PY
cat > "$work/coverage.json" <<'JSON'
{"files":{"src/risky.py":{"executed_lines":[],"missing_lines":[1,2,3,4,5,6,7,8,9,10,11]}}}
JSON
if python3 "$tmpdir/scripts/check_crap.py" --root "$work" --coverage coverage.json --require-coverage src >/dev/null 2>&1; then
  echo "FAIL: check_crap.py accepted CC=9 0%-coverage function (CRAP=90)"
  exit 1
fi
cat > "$work/coverage.json" <<'JSON'
{"files":{"src/risky.py":{"executed_lines":[1,2,3,4,5,6,7,8,9,10,11],"missing_lines":[]}}}
JSON
python3 "$tmpdir/scripts/check_crap.py" --root "$work" --coverage coverage.json --require-coverage src >/dev/null || {
  echo "FAIL: check_crap.py rejected fully covered CC=9 function (CRAP=9.0)"
  exit 1
}

# 2. DRY >= 0.8 negative exploit test (identical normalized AST bodies)
mkdir -p "$work/dry_bad"
cat > "$work/dry_bad/dup.py" <<'PY'
def alpha(items, limit, offset):
    result = []
    for entry in items:
        if entry is not None and entry > offset:
            val = entry * 2 + 1
            if val < limit:
                result.append(val)
    return result

def beta(records, cap, floor):
    out = []
    for row in records:
        if row is not None and row > floor:
            cur = row * 2 + 1
            if cur < cap:
                out.append(cur)
    return out
PY
if python3 "$tmpdir/scripts/check_dry.py" --root "$work/dry_bad" --threshold 0.8 . >/dev/null 2>&1; then
  echo "FAIL: check_dry.py accepted copy-pasted functions with similarity >= 0.8"
  exit 1
fi

echo "ok: ub-mode skill and stdlib CRAP/DRY negative exploit tests verified"
