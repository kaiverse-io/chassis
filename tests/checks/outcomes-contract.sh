#!/usr/bin/env bash
# chassis#43 / #96: OUTCOMES.md + docs/explanation/customers.md + check_outcomes.py enforcement.
set -euo pipefail

tmpdir="$1"

for f in "$tmpdir/scripts/pr_gate_evidence.py" "$tmpdir/OUTCOMES.md" "$tmpdir/docs/explanation/customers.md" "$tmpdir/scripts/check_outcomes.py"; do
  test -f "$f" || { echo "FAIL: missing $f"; exit 1; }
done
grep -q '^scripts/check_outcomes.py ' "$tmpdir/CODEOWNERS" || { echo "FAIL: scripts/check_outcomes.py not in CODEOWNERS"; exit 1; }
grep -q '^scripts/pr_gate_evidence.py ' "$tmpdir/CODEOWNERS" || { echo "FAIL: scripts/pr_gate_evidence.py not in CODEOWNERS"; exit 1; }
grep -qE '^    types: .*\bedited\b' "$tmpdir/.github/workflows/product-gate.yaml" || { echo "FAIL: product-gate.yaml does not re-run on PR body edits"; exit 1; }
grep -q '^OUTCOMES.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: OUTCOMES.md not in CODEOWNERS"; exit 1; }
grep -q '^docs/explanation/customers.md ' "$tmpdir/CODEOWNERS" || { echo "FAIL: customers.md not in CODEOWNERS"; exit 1; }
if grep -qE '^    if:' "$tmpdir/.github/workflows/product-gate.yaml"; then
  echo "FAIL: product-gate.yaml still uses job-level if: (causes Skipped noise)"
  exit 1
fi
grep -q 'python3 scripts/check_outcomes.py --pr-gate' "$tmpdir/.github/workflows/product-gate.yaml" || {
  echo "FAIL: product-gate.yaml does not invoke scripts/check_outcomes.py --pr-gate"
  exit 1
}

(cd "$tmpdir" && just _ci-outcomes >/dev/null) || { echo "FAIL: _ci-outcomes failed on draft stamp"; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# 1. Half-active split must fail.
half="$work/half"
cp -a "$tmpdir/." "$half/"
sed 's/^status: draft$/status: active/' "$half/OUTCOMES.md" > "$half/o.tmp" && mv "$half/o.tmp" "$half/OUTCOMES.md"
if (cd "$half" && python3 scripts/check_outcomes.py >/dev/null 2>&1); then
  echo "FAIL: accepted half-active OUTCOMES.md / draft customers.md"
  exit 1
fi

# 2. Valid active OUTCOMES.md + customers.md fixture passes, and --pr-gate enforces real refs.
act="$work/active"
cp -a "$tmpdir/." "$act/"
cat > "$act/docs/explanation/customers.md" <<'MD'
---
kind: explanation
status: active
audience: developer
last_reviewed: "2026-12-21"
---
# Customers
## Ideal Customer Profile (ICP)
- **Primary segment:** Solo founders shipping Python services (`observed`)
- **Non-ICP:** Zero-code static sites
## Personas
| Persona | Stage / Horizon | Core pain | Success signal | What they reject |
| --- | --- | --- | --- | --- |
| **Developer** | H0 | Slow setup | Green first PR | Broken docs |
## Discovery & Assumption Log
| ID | Assumption | Persona | Evidence | Validation test / signal | Outcome & date |
| --- | --- | --- | --- | --- | --- |
| A1 | Fast CI drives adoption | Developer | `observed` | CI telemetry | Confirmed 2026-12-21 |
## Evolution Log
| Date | Change to ICP, personas, or scope | Evidence that triggered it |
| --- | --- | --- |
| 2026-12-21 | Initial baseline | `observed` |
MD
cat > "$act/OUTCOMES.md" <<'MD'
---
kind: outcomes-contract
status: active
last_reviewed: "2026-12-21"
---
# Outcomes
## Working backwards
Developers need reliable guardrails from commit 1 without boilerplate drift. See [docs/explanation/customers.md](docs/explanation/customers.md).
## ICP & personas
- **Target ICP:** Solo founders shipping Python services
- **Non-ICP:** Zero-code static sites
| Persona | Job to be done | Primary surface | Evidence |
| --- | --- | --- | --- |
| **Developer** | Ship safely | CLI | `observed` |
## North Star
- **North Star:** Time to first green PR
## KPIs (3–5, HEART)
| KPI | Persona | HEART | Measured by | Baseline | Target | By |
| --- | --- | --- | --- | --- | --- | --- |
| **Setup time** | Developer | Adoption | CI wall-clock | `unknown` | 15m | 2027-03-31 |
## Guardrail counter-metrics (1–3, pre-committed)
| Guardrail | Floor / ceiling | Measured by | On breach |
| --- | --- | --- | --- |
| **CI latency** | <= 180s | GitHub Actions | Revert |
## Discovery & assumption log
| Assumption | Persona | Evidence | Test / Signal | Status / Changed |
| --- | --- | --- | --- | --- |
| Fast CI matters | Developer | `hypothesis` | Survey | Open |
## Sunset and prune triggers
- Remove unused KPIs after 2 cycles.
MD
(cd "$act" && python3 scripts/check_outcomes.py >/dev/null) || { echo "FAIL: rejected valid active fixtures"; exit 1; }

# Undefined Persona in OUTCOMES.md must fail.
bad_p="$work/bad_p"
cp -a "$act/." "$bad_p/"
sed 's/| \*\*Developer\*\* | Ship safely/| GhostPersona | Ship safely/' "$bad_p/OUTCOMES.md" > "$bad_p/o.tmp" && mv "$bad_p/o.tmp" "$bad_p/OUTCOMES.md"
if (cd "$bad_p" && python3 scripts/check_outcomes.py >/dev/null 2>&1); then
  echo "FAIL: accepted undefined Persona in OUTCOMES.md"
  exit 1
fi

witness='- **Blind Witness:** APPROVE 1a2b3c4 (independent reviewer model)'
uat_head='## Scenario UAT'$'\n''| Scenario / Persona | Surface | Hard Validation / Eval | Visual / Artifact Proof | Not Tested |'$'\n''| --- | --- | --- | --- | --- |'$'\n'
uat_row='| Developer sets up | CLI | exit 0, 12 tests | non-visual: terminal only | Windows hosts |'
uat="$uat_head$uat_row"

# --pr-gate checks: draft feat fails, N/A fails, fake Persona fails, empty fix fails, bot/draft skip, filled fix & feat pass.
if out="$(cd "$tmpdir" && PR_TITLE="feat(x): y" PR_BODY="## Summary"$'\n'"Add x."$'\n\n'"## Customer & Outcome"$'\n'"- **Target Persona:** Developer"$'\n'"- **OUTCOMES.md KPI / Guardrail:** Setup time"$'\n\n'"## Verification & Safety"$'\n'"- [x] just verify passed"$'\n'"$witness"$'\n\n'"$uat" python3 scripts/check_outcomes.py --pr-gate 2>&1)"; then
  echo "FAIL: --pr-gate allowed feat: PR on draft OUTCOMES.md"
  exit 1
fi
case "$out" in
  *"require active OUTCOMES.md"*) ;;
  *) echo "FAIL: draft-contract feat PR rejected for the wrong reason: $out"; exit 1 ;;
esac
if (cd "$act" && PR_TITLE="fix(x): y" PR_BODY="" python3 scripts/check_outcomes.py --pr-gate >/dev/null 2>&1); then
  echo "FAIL: --pr-gate allowed empty non-feat PR body"
  exit 1
fi
for bot in "dependabot[bot]" "renovate[bot]" "release-please[bot]"; do
  (cd "$act" && PR_TITLE="chore(deps): bump" PR_AUTHOR="$bot" PR_BODY="" python3 scripts/check_outcomes.py --pr-gate >/dev/null) || { echo "FAIL: --pr-gate blocked bot $bot"; exit 1; }
done
# release-please PRs opened with GITHUB_TOKEN pass; author, title and branch must all match.
release_gate() {
  (cd "$act" && PR_AUTHOR="$1" PR_TITLE="$2" PR_HEAD_REF="$3" PR_BODY="" python3 scripts/check_outcomes.py --pr-gate >/dev/null 2>&1)
}
rp_branch="release-please--branches--main"
release_gate "github-actions[bot]" "chore(main): release 1.2.3" "$rp_branch" || { echo "FAIL: --pr-gate blocked a release-please PR"; exit 1; }
if release_gate "github-actions[bot]" "chore(main): release 1.2.3" "feature/x" ||
  release_gate "github-actions[bot]" "fix(x): y" "$rp_branch" ||
  release_gate "octocat" "chore(main): release 1.2.3" "$rp_branch"; then
  echo "FAIL: --pr-gate release-please exemption is too broad"
  exit 1
fi
grep -q 'PR_HEAD_REF:' "$tmpdir/.github/workflows/product-gate.yaml" || { echo "FAIL: product-gate.yaml does not pass PR_HEAD_REF"; exit 1; }
(cd "$act" && PR_TITLE="fix(x): y" PR_DRAFT="true" PR_BODY="" python3 scripts/check_outcomes.py --pr-gate >/dev/null) || { echo "FAIL: --pr-gate blocked draft PR"; exit 1; }
(cd "$act" && PR_TITLE="fix(x): y" PR_BODY="## Summary"$'\n'"Fix bug."$'\n\n'"## Verification & Safety"$'\n'"- [x] just verify passed"$'\n'"$witness" python3 scripts/check_outcomes.py --pr-gate >/dev/null) || { echo "FAIL: --pr-gate failed filled non-feat PR"; exit 1; }
feat_body() { # <persona> <kpi>
  printf '## Summary\nAdd x.\n\n## Customer & Outcome\n- **Target Persona:** %s\n- **OUTCOMES.md KPI / Guardrail:** %s\n\n%s\n\n## Verification & Safety\n- [x] ok\n%s' "$1" "$2" "$uat" "$witness"
}
expect_ref_error() { # <persona> <kpi> <diagnostic>
  local out
  if out="$(cd "$act" && PR_TITLE="feat(x): y" PR_BODY="$(feat_body "$1" "$2")" python3 scripts/check_outcomes.py --pr-gate 2>&1)"; then
    echo "FAIL: --pr-gate accepted bad feat PR refs: $1 / $2"
    exit 1
  fi
  case "$out" in
    *"$3"*) ;;
    *) echo "FAIL: --pr-gate expected '$3', got: $out"; exit 1 ;;
  esac
}
expect_ref_error "N/A" "Setup time" "requires a real Target Persona"
expect_ref_error "Developer" "N/A" "requires a real KPI/Guardrail"
expect_ref_error "UnknownPersona" "Setup time" "does not match any Persona"
(cd "$act" && PR_TITLE="feat(x): y" PR_BODY="## Summary"$'\n'"Add x."$'\n\n'"## Customer & Outcome"$'\n'"- **Target Persona:** Developer"$'\n'"- **OUTCOMES.md KPI / Guardrail:** Setup time"$'\n\n'"## Verification & Safety"$'\n'"- [x] just verify passed"$'\n'"$witness"$'\n\n'"$uat" python3 scripts/check_outcomes.py --pr-gate >/dev/null) || {
  echo "FAIL: --pr-gate rejected valid feat PR"
  exit 1
}

# Scenario UAT (feat: only) and Blind Witness evidence (all non-skipped PRs).
gate() { # <title> <body>
  (cd "$act" && PR_TITLE="$1" PR_BODY="$2" python3 scripts/check_outcomes.py --pr-gate >/dev/null 2>&1)
}
head_ok="## Summary"$'\n'"Add x."$'\n\n'"## Customer & Outcome"$'\n'"- **Target Persona:** Developer"$'\n'"- **OUTCOMES.md KPI / Guardrail:** Setup time"$'\n\n'
safety() { printf '## Verification & Safety\n%s\n' "$1"; }
signed="$(safety "- [x] verified"$'\n'"$witness")"
expect_gate() { # <pass|fail> <label> <title> <body>
  local got=fail
  if gate "$3" "$4"; then got=pass; fi
  [ "$got" = "$1" ] || { echo "FAIL: --pr-gate expected $1: $2"; exit 1; }
}
expect_gate pass "filled UAT and APPROVE sha" "feat: y" "$head_ok$uat"$'\n\n'"$signed"
expect_gate pass "CRLF body" "feat: y" "$(printf '%s' "$head_ok$uat"$'\n\n'"$signed" | sed $'s/$/\r/')"
expect_gate fail "missing Scenario UAT" "feat: y" "$head_ok$signed"
expect_gate fail "header-only UAT table" "feat: y" "$head_ok$uat_head"$'\n'"$signed"
for cell in "" "N/A" "TBD"; do
  expect_gate fail "placeholder UAT cell '$cell'" "feat: y" "$head_ok$uat_head| Dev | CLI | exit 0 | log link | $cell |"$'\n\n'"$signed"
done
expect_gate fail "4-column UAT table" "feat: y" "$head_ok## Scenario UAT"$'\n''| a1 | b1 | c1 | d1 |'$'\n''| --- | --- | --- | --- |'$'\n''| e1 | f1 | g1 | h1 |'$'\n\n'"$signed"
expect_gate fail "leftover UAT comment" "feat: y" "$head_ok$uat"$'\n''<!-- guidance -->'$'\n\n'"$signed"
expect_gate pass "fix: without UAT" "fix: y" "## Summary"$'\n'"Fix bug."$'\n\n'"$signed"
expect_gate pass "human-authored" "chore: y" "## Summary"$'\n'"Tidy up."$'\n\n'"$(safety '- [x] verified'$'\n''- **Blind Witness:** `human-authored`')"
for boxes in '- [ ] verified' '* [ ] verified' '1. [] verified'; do
  expect_gate fail "unchecked box '$boxes'" "fix: y" "## Summary"$'\n'"Fix bug."$'\n\n'"$(safety "$boxes"$'\n'"$witness")"
done
for bad in "" "APPROVE" "APPROVE <sha>" "APPROVE abc12" "APPROVE 0000000" "REQUEST_CHANGES 1a2b3c4" \
  "APPROVE pending, base 1a2b3c4" "not human-authored" "<!-- APPROVE 1a2b3c4 or human-authored -->"; do
  expect_gate fail "witness '$bad'" "fix: y" "## Summary"$'\n'"Fix bug."$'\n\n'"$(safety "- [x] verified"$'\n'"- **Blind Witness:** $bad")"
done
expect_gate fail "ticked prose without a Blind Witness line" "fix: y" "## Summary"$'\n'"Fix bug."$'\n\n'"$(safety '- [x] Blind Witness sign-off APPROVE 1a2b3c4 or human-authored')"

# Hidden or fenced evidence, duplicate sections, loose verdicts and malformed tables.
fix_head="## Summary"$'\n'"Fix bug."$'\n\n'
rejected="$(safety "- [ ] nope"$'\n'"- **Blind Witness:** REQUEST_CHANGES 1a2b3c4")"
fence='```'
expect_gate fail "commented-out good section" "fix: y" "$fix_head<!--"$'\n'"$signed"$'\n'"-->"$'\n'"$rejected"
expect_gate fail "fenced good section" "fix: y" "$fix_head$fence"$'\n'"$signed"$'\n'"$fence"
expect_gate fail "tilde-fenced good section" "fix: y" "$fix_head~~~"$'\n'"$signed"$'\n'"~~~"
expect_gate fail "fenced heading splits section" "fix: y" "$fix_head$signed"$'\n'"$fence"$'\n'"## out"$'\n'"$fence"$'\n'"- [ ] nope"
expect_gate fail "unterminated comment" "fix: y" "$fix_head## Verification & Safety"$'\n'"<!--"$'\n'"$witness"
expect_gate fail "empty comment form" "fix: y" "$fix_head$signed"$'\n'"<!-->"$'\n'"- [ ] nope"$'\n'"-->"
expect_gate fail "comment markers in code spans" "fix: y" "$fix_head$signed"$'\n\n''`<!--`'$'\n''- [ ] nope'$'\n''`-->`'
expect_gate fail "fenced UAT table" "feat: y" "$head_ok## Scenario UAT"$'\n'"$fence"$'\n'"${uat#*$'\n'}"$'\n'"$fence"$'\n\n'"$signed"
expect_gate pass "fenced unchecked example" "fix: y" "$fix_head$signed"$'\n\n'"$fence"$'\n'"- [ ] example"$'\n'"$fence"
expect_gate fail "duplicate safety section" "fix: y" "$fix_head$signed"$'\n'"$rejected"
expect_gate fail "duplicate UAT section" "feat: y" "$head_ok$uat"$'\n\n'"$uat"$'\n\n'"$signed"
witness_body() { printf '%s%s' "$fix_head" "$(safety "- [x] verified"$'\n'"$1")"; }
for bad in "APPROVE aAaAaAa" "APPROVE 1a2b3c4 withdrawn" 'APPROVE 1a2*b3c4' "APPROVE 1a2b3c4_suffix" \
  "human-authored? no" "human-authored or APPROVE"; do
  expect_gate fail "witness '$bad'" "fix: y" "$(witness_body "- **Blind Witness:** $bad")"
done
expect_gate fail "spaced REQUEST CHANGES" "fix: y" "$(witness_body "$witness"$'\n'"- **Blind Witness:** REQUEST CHANGES")"
expect_gate fail "empty label with continuation" "fix: y" "$(witness_body "$witness"$'\n'"- **Blind Witness:**"$'\n'"  REQUEST_CHANGES")"
expect_gate fail "continued verdict" "fix: y" "$(witness_body "$witness"$'\n'"  withdrawn")"
expect_gate pass "reviewer attribution" "fix: y" "$(witness_body '- **Blind Witness:** `APPROVE 1a2b3c4` (Claude Opus + OpenAI Codex)')"
expect_gate fail "unchecked box '1) [ ]'" "fix: y" "$(witness_body "1) [ ] nope"$'\n'"$witness")"
uat_body() { printf '%s## Scenario UAT\n%s\n\n%s' "$head_ok" "$1" "$signed"; }
cols='| a1 | b1 | c1 | d1 | e1 |'
dashes='| --- | --- | --- | --- | --- |'
expect_gate fail "two header-only tables" "feat: y" "$(uat_body "$cols"$'\n'"$dashes"$'\n\n'"$cols"$'\n'"$dashes")"
expect_gate fail "1-column separator" "feat: y" "$(uat_body "$cols"$'\n'"| - |"$'\n'"$uat_row")"
expect_gate fail "6-cell row" "feat: y" "$(uat_body "$cols"$'\n'"$dashes"$'\n'"| Dev | CLI | a \| wc | log | | Windows |")"
for cell in "TBD later" "TBD." "N/A - none"; do
  expect_gate fail "prefix placeholder '$cell'" "feat: y" "$(uat_body "$cols"$'\n'"$dashes"$'\n'"| Dev | CLI | exit 0 | log link | $cell |")"
done
expect_gate pass "numeric results" "feat: y" "$(uat_body "$cols"$'\n'"$dashes"$'\n'"| Dev | CLI | 0 | 12 passed | Windows hosts |")"

# Indented comments, list-item fences, inline openers, spaced headings and repeated table headers.
body_of() { local IFS=$'\n'; printf '%s' "$*"; }
expect_gate fail "indented closed comment" "fix: y" "$(witness_body "$(body_of "$witness" ' <!-- done -->' '- **Blind Witness:** REQUEST_CHANGES 1a2b3c4' '- [ ] nope')")"
for mark in "$fence" '~~~'; do
  expect_gate fail "list-item $mark fence hides APPROVE" "fix: y" "$fix_head$(safety "$(body_of "- ${mark}md" "  $witness" "  $mark")")"
  expect_gate fail "box after list-item $mark fence" "feat: y" "$(body_of "$head_ok$uat" '' "$signed" "1. ${mark}text" '   sample' "   $mark" '- [ ] nope')"
done
expect_gate pass "list-item fence in Summary" "fix: y" "$(body_of '## Summary' 'Fix bug.' "- ${fence}text" '  log' "  $fence" '' "$signed")"
expect_gate fail "inline comment opener across blank line" "fix: y" "$(body_of "$fix_head$signed" '' 'use <!-- to open' '' '- [ ] nope' '' '-->')"
expect_gate fail "double-space duplicate safety heading" "fix: y" "$(body_of "$fix_head$signed" "${rejected/\#\# /##  }")"
expect_gate fail "double-space duplicate UAT heading" "feat: y" "$(body_of "$head_ok$uat" '' "${uat/\#\# /##  }" '' "$signed")"
expect_gate fail "ordered-list multiline witness" "fix: y" "$(witness_body "$(body_of "$witness" '' '1. Blind Witness:' '   REQUEST_CHANGES 1a2b3c4')")"
for boxes in '> - [ ] nope' '- - [ ] nope'; do
  expect_gate fail "unchecked box '$boxes'" "fix: y" "$(witness_body "$(body_of "$witness" "$boxes")")"
done
expect_gate fail "escaped pipe UAT row" "feat: y" "$(uat_body "$(body_of "$cols" "$dashes" '| Dev | CLI | exit 0 \| log | Windows |')")"
expect_gate fail "repeated UAT header" "feat: y" "$(uat_body "$(body_of "$cols" "$dashes" "$cols" "$dashes")")"
expect_gate pass "real phrase starting with a stub word" "feat: y" "$(uat_body "$(body_of "$cols" "$dashes" '| Todo list page | Placeholder text rendering | exit 0 | log link | None of the Windows paths were run |')")"

echo "ok: OUTCOMES.md, customers.md, cross-file Persona, and feat: PR gate verified"
