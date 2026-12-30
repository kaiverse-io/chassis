#!/usr/bin/env bash
set -euo pipefail

dest="$1"

[ -f "$dest/CONSTITUTION.md" ] || {
    echo "FAIL: CONSTITUTION.md not stamped"
    exit 1
}

grep -qE '^CONSTITUTION\.md[[:space:]]+@' "$dest/CODEOWNERS" || {
    echo "FAIL: CONSTITUTION.md is not protected by CODEOWNERS"
    exit 1
}

grep -q 'CONSTITUTION\.md' "$dest/AGENTS.md" || {
    echo "FAIL: AGENTS.md does not reference CONSTITUTION.md"
    exit 1
}

lines=$(wc -l < "$dest/CONSTITUTION.md" | tr -d ' ')
[ "$lines" -le 40 ] || {
    echo "FAIL: CONSTITUTION.md has $lines lines (limit 40)"
    exit 1
}

grep -q 'Metrics Observe, Never Target' "$dest/CONSTITUTION.md" || {
    echo "FAIL: CONSTITUTION.md missing 'Metrics Observe, Never Target' invariant"
    exit 1
}

grep -q 'Explicit Absence Over Silent Pass' "$dest/CONSTITUTION.md" || {
    echo "FAIL: CONSTITUTION.md missing 'Explicit Absence Over Silent Pass' invariant"
    exit 1
}

# Stamped core invariants must stay secular, concise, and free of literary/scriptural references.
if grep -qiE 'gita|upanishad|vedic|sanskrit|nyaya|arthashastra|sutra|patanjali|mimamsa|sun tzu' "$dest/CONSTITUTION.md"; then
    echo "FAIL: CONSTITUTION.md must express abstract engineering principles without literary citations"
    exit 1
fi
