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

# 3. CI wiring & diff-scoped CRAP (--base ignores baseline on touched functions)
grep -qE '^ci:.*ci-crap' "$tmpdir/justfile" || {
  echo "FAIL: justfile ci: recipe missing ci-crap"
  exit 1
}
grep -q 'run: just ci-crap' "$tmpdir/.github/workflows/ci.yaml" || {
  echo "FAIL: ci.yaml missing just ci-crap"
  exit 1
}
grep -q 'mutate_diff.py --base "\$BASE_SHA"' "$tmpdir/.github/workflows/ci.yaml" || {
  echo "FAIL: ci.yaml missing PR-scoped mutate_diff.py --base \$BASE_SHA"
  exit 1
}

# Unmeasured function must fail when --require-coverage is set even if coverage.json is non-empty.
cat > "$work/coverage_unrelated.json" <<'JSON'
{"files":{"src/other.py":{"executed_lines":[1],"missing_lines":[]}}}
JSON
if python3 "$tmpdir/scripts/check_crap.py" --root "$work" --coverage coverage_unrelated.json --require-coverage src >/dev/null 2>&1; then
  echo "FAIL: check_crap.py --require-coverage accepted unmeasured src/risky.py function"
  exit 1
fi

crap_git="$work/crap_git"
mkdir -p "$crap_git/src"
cat > "$crap_git/src/mod.py" <<'PY'
def legacy_ok(a, b, c, d, e, f, g, h, i):
    if a and b:
        return 1
    if c:
        return 2
    if d:
        return 3
    if e:
        return 4
    if f:
        return 5
    if g:
        return 6
    if h:
        return 7
    if i:
        return 8
    def nested(x, y, z):
        if x:
            if y:
                if z:
                    return 1
        return 0
    return nested(a, b, c)
PY
printf 'src/mod.py\tlegacy_ok\t100.0\n' > "$crap_git/.crap-baseline.txt"
cat > "$crap_git/coverage.json" <<'JSON'
{"files":{"src/mod.py":{"executed_lines":[18,19,20,21,22,23,24],"missing_lines":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17]}}}
JSON
(cd "$crap_git" && git init -q && git config user.email t@e.c && git config user.name T && git add -A && git commit -q -m init)
python3 "$tmpdir/scripts/check_crap.py" --root "$crap_git" --coverage coverage.json --base HEAD src >/dev/null || {
  echo "FAIL: check_crap.py rejected untouched baseline-exempt function"
  exit 1
}
printf '\n# touched\n' >> "$crap_git/src/mod.py"
cat > "$crap_git/src/mod.py" <<'PY'
def legacy_ok(a, b, c, d, e, f, g, h, i):
    if a and b:
        return 11
    if c:
        return 2
    if d:
        return 3
    if e:
        return 4
    if f:
        return 5
    if g:
        return 6
    if h:
        return 7
    if i:
        return 8
    def nested(x, y, z):
        if x:
            if y:
                if z:
                    return 1
        return 0
    return nested(a, b, c)
PY
if python3 "$tmpdir/scripts/check_crap.py" --root "$crap_git" --coverage coverage.json --base HEAD src >/dev/null 2>&1; then
  echo "FAIL: check_crap.py --base allowed touched function to hide behind .crap-baseline.txt"
  exit 1
fi

# Non-finite baseline ceiling must fail closed (exit 2).
printf 'src/mod.py\tlegacy_ok\tnan\n' > "$crap_git/.crap-baseline.txt"
if python3 "$tmpdir/scripts/check_crap.py" --root "$crap_git" --coverage coverage.json src >/dev/null 2>&1; then
  echo "FAIL: check_crap.py allowed NaN baseline ceiling"
  exit 1
else
  nb_rc=$?
  [ "$nb_rc" -eq 2 ] || { echo "FAIL: check_crap.py NaN baseline exited $nb_rc (expected 2)"; exit 1; }
fi

# Stub functions (@overload / Protocol pass / ...) pass --require-coverage; non-stub pragma fails.
stub_dir="$work/stub_dir"
mkdir -p "$stub_dir/src"
cat > "$stub_dir/src/stubs.py" <<'PY'
from typing import Protocol, overload

@overload
def f(x: int) -> int: ...
@overload
def f(x: str) -> str: ...
def f(x: int | str) -> int | str:
    return x

class P(Protocol):
    def run(self) -> None:
        ...
PY
cat > "$stub_dir/coverage.json" <<'JSON'
{"files":{"src/stubs.py":{"executed_lines":[7,8],"missing_lines":[]}}}
JSON
python3 "$tmpdir/scripts/check_crap.py" --root "$stub_dir" --coverage coverage.json --require-coverage src >/dev/null || {
  echo "FAIL: check_crap.py rejected @overload/Protocol stub under --require-coverage"
  exit 1
}
cat > "$stub_dir/src/stubs.py" <<'PY'
def hidden(x: int) -> int:  # pragma: no cover
    if x > 0:
        return 1
    return 0
PY
if python3 "$tmpdir/scripts/check_crap.py" --root "$stub_dir" --coverage coverage.json --require-coverage src >/dev/null 2>&1; then
  echo "FAIL: check_crap.py accepted unmeasured non-stub function under --require-coverage"
  exit 1
fi

echo "ok: ub-mode skill and stdlib CRAP/DRY negative exploit tests verified"
