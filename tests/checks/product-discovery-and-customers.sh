#!/usr/bin/env bash
# Verify OUTCOMES.md folds Working Backwards + ICP discovery guidance (now that standalone
# /product-discovery skill is retired) and _ci-outcomes enforces docs/explanation/customers.md
# when promoted from draft to active.
set -euo pipefail
tmpdir="$1"

grep -q 'Working backwards' "$tmpdir/OUTCOMES.md" || {
  echo "FAIL: OUTCOMES.md missing Working backwards section"
  exit 1
}
grep -q 'customers.md' "$tmpdir/OUTCOMES.md" || {
  echo "FAIL: OUTCOMES.md missing docs/explanation/customers.md link"
  exit 1
}
test ! -e "$tmpdir/.agents/skills/product-discovery" || {
  echo "FAIL: retired product-discovery skill should not be stamped"
  exit 1
}

# customers.md two-stage ratchet: active with placeholders or invalid evidence tag must fail.
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R "$tmpdir/." "$work/"
sed 's/^status: draft$/status: active/' "$work/docs/explanation/customers.md" > "$work/c.tmp"
mv "$work/c.tmp" "$work/docs/explanation/customers.md"
if (cd "$work" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted active customers.md with template placeholders"
  exit 1
fi

python3 - "$work/docs/explanation/customers.md" <<'PY'
import pathlib, re, sys
p = pathlib.Path(sys.argv[1])
text = re.sub(r"<!--.*?-->", "filled", p.read_text(), flags=re.DOTALL)
text = text.replace("| `hypothesis` |", "| `bogus_tag` |")
p.write_text(text)
PY
if (cd "$work" && just _ci-outcomes >/dev/null 2>&1); then
  echo "FAIL: _ci-outcomes accepted invalid evidence tag in customers.md"
  exit 1
fi

python3 - "$work/docs/explanation/customers.md" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1])
p.write_text(p.read_text().replace("| `bogus_tag` |", "| `observed` |"))
PY
(cd "$work" && just _ci-outcomes >/dev/null) || {
  echo "FAIL: _ci-outcomes rejected valid active customers.md"
  exit 1
}
echo "ok: product-discovery skill and customers.md ratchet passed"
