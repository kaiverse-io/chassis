#!/usr/bin/env bash
# Every skill a stamp ships must be a valid SKILL.md for strict harnesses (chassis#20, #21):
# frontmatter with name (= folder), description, and required metadata, parseable by a real YAML
# parser, a bounded body (<= 120 lines), and no .mcp.json inside a skill.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
tmpdir="$1"

resolve_yaml_python() {
  local cand
  for cand in \
    "$tmpdir/.venv/bin/python" \
    "$(dirname "$(realpath "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null || echo /nonexistent)")/python" \
    "$(head -n1 "$(command -v copier 2>/dev/null || echo /nonexistent)" 2>/dev/null | sed 's/^#!//' | awk '{print $1}')" \
    "python3"; do
    if [ -n "$cand" ] && [ -x "$cand" ] && "$cand" -c "import yaml" 2>/dev/null; then
      printf '%s\n' "$cand"
      return 0
    fi
  done
  if command -v uv >/dev/null 2>&1; then
    printf '%s\n' "uv run --with pyyaml python3"
    return 0
  fi
  echo "FAIL: no Python interpreter with PyYAML available" >&2
  return 1
}

yaml_py="$(resolve_yaml_python)"

validate_with_pyyaml() { # <stamp dir>
  # shellcheck disable=SC2086
  $yaml_py - "$1" <<'PY'
import pathlib, sys, yaml
root = pathlib.Path(sys.argv[1]) / ".agents/skills"
for skill in sorted(p for p in root.iterdir() if p.is_dir()):
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{skill.name}: no frontmatter"
    block = text.split("\n---\n", 1)[0][4:]
    data = yaml.safe_load(block)
    assert isinstance(data, dict), f"{skill.name}: frontmatter is not a mapping"
    assert data.get("name") == skill.name, f"{skill.name}: name {data.get('name')!r} != folder"
    desc = data.get("description")
    assert isinstance(desc, str) and desc.strip() and len(desc) <= 1024, f"{skill.name}: bad description"
PY
}

# ── Default stamp ────────────────────────────────────────────────────────────
(cd "$tmpdir" && just _ci-skills) || { echo "FAIL: just _ci-skills fails on the default stamp"; exit 1; }
validate_with_pyyaml "$tmpdir" || { echo "FAIL: a default-stamp skill is not valid YAML frontmatter"; exit 1; }

# ── All opt-in skills on (include_docs_drafter=true + has_cli=true) ──────────
on="$(mktemp -d)"
bad="$(mktemp -d)"
trap 'rm -rf "$on" "$bad"' EXIT
copier copy "$repo_root" "$on" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data "project_name=SkillsProject" --data "python_package_name=skills_project" \
  --data "description=skills frontmatter check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "include_docs_drafter=true" --data "has_cli=true" \
  --overwrite --quiet >/dev/null 2>&1 || { echo "FAIL: stamping with all opt-in skills failed"; exit 1; }
for s in adversarial-audit dev-coach research state-machine-audit docs-drafter skills-project; do
  test -f "$on/.agents/skills/$s/SKILL.md" || { echo "FAIL: $s missing from the opted-in stamp"; exit 1; }
done
(cd "$on" && just _ci-skills) || { echo "FAIL: just _ci-skills fails with opt-in skills enabled"; exit 1; }
validate_with_pyyaml "$on" || { echo "FAIL: an opted-in skill is not valid YAML frontmatter"; exit 1; }

# ── Fixtures: each broken skill must fail for the stated reason; valid variants must pass ───
fixture() { # <skill SKILL.md content, printf format> -> fresh copy of the skills in $bad
  rm -rf "${bad:?}"/* "${bad:?}"/.[!.]* 2>/dev/null || true
  cp "$tmpdir/justfile" "$bad/justfile"
  mkdir -p "$bad/.agents"
  cp -rL "$tmpdir/.agents/skills" "$bad/.agents/skills"
  mkdir -p "$bad/.agents/skills/fixture-skill"
  # shellcheck disable=SC2059
  printf -- "$1" > "$bad/.agents/skills/fixture-skill/SKILL.md"
}
expect_fail() { # <label> <expected message fragment> <printf content>
  fixture "$3"
  out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: just _ci-skills accepted a skill with $1"; exit 1; }
  grep -qF -- "$2" <<<"$out" || { echo "FAIL: '$1' failed for the wrong reason (wanted '$2')"; echo "$out"; exit 1; }
}
expect_pass() { # <label> <printf content>
  fixture "$2"
  out=$(cd "$bad" && just _ci-skills 2>&1) || { echo "FAIL: just _ci-skills rejected valid frontmatter: $1"; echo "$out"; exit 1; }
  # shellcheck disable=SC2086
  $yaml_py - "$bad/.agents/skills/fixture-skill/SKILL.md" <<'PY' || { echo "FAIL: fixture '$1' is not valid for PyYAML, so the test itself is wrong"; exit 1; }
import pathlib, sys, yaml
text = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
d = yaml.safe_load(text.split("\n---\n", 1)[0][4:])
assert isinstance(d["name"], str) and isinstance(d["description"], str), d
PY
}

hdr='---\nname: fixture-skill\n'
meta='metadata:\n  owner: "chassis"\n  last_reviewed: "2026-12-07"\n  state: "established"\n'

# Verify PyYAML is genuinely loaded and actually rejects unquoted ': ' (not ModuleNotFoundError!).
# shellcheck disable=SC2086
$yaml_py -c 'import yaml' || { echo "FAIL: PyYAML interpreter check failed"; exit 1; }
# shellcheck disable=SC2086
if $yaml_py -c 'import yaml; yaml.safe_load("description: Use when: the user asks")' 2>/dev/null; then
  echo "FAIL: fixture assumption wrong, PyYAML accepts an unquoted ': '"
  exit 1
fi

expect_fail "no frontmatter" "no frontmatter block" '# Example\n'
expect_fail "an unquoted ': ' in the description" "quote it" "${hdr}description: Use when: the user asks\n${meta}---\n\nbody\n"
expect_fail "a reserved leading character" "quote it" "${hdr}description: \`foo\`\n${meta}---\n\nbody\n"
expect_fail "a boolean description" "bool, null or number" "${hdr}description: true\n${meta}---\n\nbody\n"
expect_fail "a null description" "bool, null or number" "${hdr}description: ~\n${meta}---\n\nbody\n"
expect_fail "a date description" "bool, null or number" "${hdr}description: 2024-01-01\n${meta}---\n\nbody\n"
expect_fail "a sexagesimal description" "bool, null or number" "${hdr}description: 1:30\n${meta}---\n\nbody\n"
expect_fail "a tab after the colon" "not a top-level key" "${hdr}description:\tok\n${meta}---\n\nbody\n"
expect_fail "a duplicate key" "duplicate key" "${hdr}description: one\ndescription: two\n${meta}---\n\nbody\n"
expect_fail "a list description" "quote it" "${hdr}description: [a, b]\n${meta}---\n\nbody\n"
expect_fail "a name that is not the folder name" "must equal the folder name" "---\nname: other\ndescription: ok\n${meta}---\n\nbody\n"
expect_fail "a missing description" "no usable 'description'" "${hdr}${meta}---\n\nbody\n"
expect_fail "missing metadata" "metadata" "${hdr}description: ok\n---\n\nbody\n"
expect_fail "a tab-indented line" "tab" "${hdr}description: ok\n\tfoo: bar\n${meta}---\n\nbody\n"
expect_fail "an over-long description" "limit 1024" "${hdr}description: $(printf 'x%.0s' $(seq 1 1025))\n${meta}---\n\nbody\n"
expect_fail "a 121-line body" "limit 120" "${hdr}description: ok\n${meta}---\n$(awk 'BEGIN{for(i=0;i<121;i++)printf "line\\n"}')\n"

fixture "${hdr}description: ok\n${meta}---\n\nbody\n"; echo '{}' > "$bad/.agents/skills/fixture-skill/.mcp.json"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted a skill with its own .mcp.json"; exit 1; }
grep -qF 'must not carry its own .mcp.json' <<<"$out" || { echo "FAIL: .mcp.json failed for the wrong reason"; echo "$out"; exit 1; }

fixture "${hdr}description: ok\n${meta}---\n\nbody\n"; mkdir "$bad/.agents/skills/empty"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted a skill folder with no SKILL.md"; exit 1; }
grep -qF 'no SKILL.md' <<<"$out" || { echo "FAIL: empty folder failed for the wrong reason"; echo "$out"; exit 1; }

fixture "${hdr}description: ok\n${meta}---\n\nbody\n"; ln -s /nonexistent-skill-target "$bad/.agents/skills/ghost"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted a dangling skill symlink"; exit 1; }
grep -qF 'dangling symlink' <<<"$out" || { echo "FAIL: dangling symlink failed for the wrong reason"; echo "$out"; exit 1; }

expect_pass "quoted value with a trailing comment" "${hdr}description: \"ok\" # note\n${meta}---\n\nbody\n"
expect_pass "plain name with a trailing comment" "---\nname: fixture-skill  # the folder\ndescription: ok\n${meta}---\n\nbody\n"
expect_pass "metadata with quoted strings" "${hdr}description: ok\n${meta}---\n\nbody\n"
expect_fail "unquoted date in metadata" "bool, null or number" "${hdr}description: ok\nmetadata:\n  owner: \"chassis\"\n  last_reviewed: 2026-11-30\n  state: \"established\"\n---\n\nbody\n"
expect_fail "invalid metadata.state" "must be one of" "${hdr}description: ok\nmetadata:\n  owner: \"chassis\"\n  last_reviewed: \"2026-12-07\"\n  state: \"bogus\"\n---\n\nbody\n"
expect_fail "allowed-tools as a list" "quote it" "${hdr}description: ok\nallowed-tools: [Bash, Read]\n${meta}---\n\nbody\n"

fixture "${hdr}description: ok\n${meta}---\n\nbody\n"; echo "Adapted from example" > "$bad/.agents/skills/fixture-skill/UPSTREAM.md"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted UPSTREAM.md without LICENSE"; exit 1; }
grep -qF 'must also include a LICENSE file' <<<"$out" || { echo "FAIL: UPSTREAM.md check failed for wrong reason"; echo "$out"; exit 1; }

# ── SKILL.md outside .agents/skills: loader rules only, found through git ────
elsewhere="prompts/x/skills/demo/SKILL.md"
long_body="$(awk 'BEGIN{for(i=0;i<350;i++)print "line"}')"
[ "$(wc -l <<<"$long_body")" -eq 350 ] || { echo "FAIL: the long-skill fixture is not 350 lines"; exit 1; }
fixture "${hdr}description: ok\n${meta}---\n\nbody\n"
git -C "$bad" init -q
mkdir -p "$bad/$(dirname "$elsewhere")"
printf -- '---\nname: demo\ndescription: Use when: the user asks\n---\n\nbody\n' > "$bad/$elsewhere"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted invalid YAML in $elsewhere"; exit 1; }
grep -qF -- "$elsewhere" <<<"$out" && grep -qF 'not valid YAML' <<<"$out" || { echo "FAIL: $elsewhere failed without being named"; echo "$out"; exit 1; }
printf -- '---\nname: demo\ndescription: ok\n---\n%s\n' "$long_body" > "$bad/$elsewhere"
out=$(cd "$bad" && just _ci-skills 2>&1) || { echo "FAIL: rejected a long skill without metadata at $elsewhere"; echo "$out"; exit 1; }
grep -qF '1 other SKILL.md' <<<"$out" || { echo "FAIL: $elsewhere was not discovered"; echo "$out"; exit 1; }
printf -- '---\nname: fixture-skill\ndescription: ok\n---\n%s\n' "$long_body" > "$bad/.agents/skills/fixture-skill/SKILL.md"
out=$(cd "$bad" && just _ci-skills 2>&1) && { echo "FAIL: accepted the same long skill under .agents/skills"; exit 1; }
grep -qF 'limit 120' <<<"$out" && grep -qF "requires a 'metadata' mapping" <<<"$out" || { echo "FAIL: long skill failed for the wrong reason"; echo "$out"; exit 1; }
(cd "$repo_root" && just _ci-skills >/dev/null) || { echo "FAIL: chassis root _ci-skills fails"; exit 1; }

expect_pass "comment line inside the frontmatter" "${hdr}# a note\ndescription: ok\n${meta}---\n\nbody\n"
expect_pass "single-quoted value" "${hdr}description: 'it''s ok: really'\n${meta}---\n\nbody\n"
expect_pass "folded block" "${hdr}description: >\n  first line\n  second line\n${meta}---\n\nbody\n"
exit 0
