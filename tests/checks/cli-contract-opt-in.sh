#!/usr/bin/env bash
# chassis#60: has_cli is opt-in (defaults to false). Default stamp carries zero agent_cli
# files/gates/docs; has_cli=true stamps src/<pkg>/agent_cli/, gen_cli_ref.py, tests, and CI gate.
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -n "${1:-}" ]; then
  tmpdir="$1"
else
  tmpdir="$work/default"
  copier copy "$repo_root" "$tmpdir" --vcs-ref=HEAD --defaults --trust \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default stamp check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite --quiet >/dev/null
fi

# ── Default stamp (has_cli=false): zero agent_cli overhead ────────────────────
for p in \
  src/*/agent_cli \
  scripts/gen_cli_ref.py \
  scripts/gen_llms_txt.py \
  tests/test_agent_cli_contract.py \
  tests/test_agent_cli_hardening.py \
  schemas/cli \
  docs/operator-rules.md \
  docs/explanation/agent-friendly-cli.md \
  docs/tutorials/give-your-agent-*.md \
  .agents/skills/default-project \
  .agents/skills/default_project; do
  if compgen -G "$tmpdir/$p" >/dev/null; then
    echo "FAIL: default stamp contains $p (zero overhead when has_cli=false)"
    exit 1
  fi
done
grep -q 'has_cli: false' "$tmpdir/.copier-answers.yml" || {
  echo "FAIL: .copier-answers.yml missing has_cli: false"
  exit 1
}
if grep -qE 'agent_cli|_ci-cli-contract|gen_cli_ref|gen_llms_txt|operator-rules|schemas/cli' \
  "$tmpdir/AGENTS.md" "$tmpdir/justfile" "$tmpdir/CODEOWNERS" \
  "$tmpdir/ARCHITECTURE.md" "$tmpdir/pyproject.toml"; then
  echo "FAIL: default stamp mentions agent_cli when has_cli=false"
  exit 1
fi

# ── Opt-in stamp (has_cli=true): full contract, lint, strict mypy, pytest ─────
s="$work/s"
copier copy "$repo_root" "$s" --vcs-ref=HEAD --defaults --trust \
  --data "project_name=CliProject" --data "python_package_name=cli_project" \
  --data "description=Agent-CLI contract stamp check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_cli=true" --overwrite --quiet >/dev/null

cd "$s"
for p in \
  src/cli_project/agent_cli/__init__.py \
  src/cli_project/agent_cli/cliout.py \
  src/cli_project/agent_cli/schemas.py \
  src/cli_project/agent_cli/manifest.py \
  src/cli_project/agent_cli/guard.py \
  src/cli_project/agent_cli/_guard_shell.py \
  src/cli_project/agent_cli/_guard_writes.py \
  src/cli_project/agent_cli/playbooks.py \
  src/cli_project/agent_cli/doctor.py \
  src/cli_project/agent_cli/mcp.py \
  src/cli_project/agent_cli/plugin.py \
  src/cli_project/agent_cli/cli_wiring.py \
  scripts/gen_cli_ref.py \
  scripts/gen_llms_txt.py \
  schemas/cli/README.md \
  .agents/skills/cli-project/SKILL.md \
  docs/operator-rules.md \
  docs/explanation/agent-friendly-cli.md \
  docs/tutorials/give-your-agent-cli_project.md \
  tests/test_agent_cli_contract.py \
  tests/test_agent_cli_hardening.py \
  tests/test_agent_cli_hardening_part2.py; do
  test -f "$p" || { echo "FAIL: has_cli=true did not stamp $p"; exit 1; }
done

grep -q 'agent_cli/' CODEOWNERS || { echo "FAIL: CODEOWNERS missing agent_cli/"; exit 1; }
grep -q 'scripts/gen_cli_ref.py' CODEOWNERS || {
  echo "FAIL: CODEOWNERS missing scripts/gen_cli_ref.py"
  exit 1
}
grep -q 'scripts/gen_llms_txt.py' CODEOWNERS || {
  echo "FAIL: CODEOWNERS missing scripts/gen_llms_txt.py"
  exit 1
}
grep -q 'schemas/cli/' CODEOWNERS || { echo "FAIL: CODEOWNERS missing schemas/cli/"; exit 1; }
grep -q 'docs/operator-rules.md' CODEOWNERS || {
  echo "FAIL: CODEOWNERS missing docs/operator-rules.md"
  exit 1
}
grep -q '^\[tool\.cli_project\.agent_cli\]' pyproject.toml || {
  echo "FAIL: pyproject.toml missing [tool.cli_project.agent_cli]"
  exit 1
}

uv run ruff check .
uv run ruff format --check .
uv run mypy src/
uv run pytest -q tests/test_agent_cli_contract.py tests/test_agent_cli_hardening.py
just ci-arch
just _ci-file-size
just _ci-agents-size
just _ci-skills
if command -v lychee >/dev/null 2>&1; then
  just ci-docs
fi
just _ci-gate-integrity
just _ci-cli-contract

# ── Exercise a temporary sample CLI end-to-end ────────────────────────────────
cat > src/cli_project/sample_cli.py <<'PY'
"""Temporary sample CLI for verifying live agent_cli contract wiring."""

from __future__ import annotations

import argparse
import sys

from cli_project.agent_cli import cliout
from cli_project.agent_cli.cli_wiring import register_standard_commands
from cli_project.agent_cli.manifest import declare


def build_parser() -> argparse.ArgumentParser:
    """Build a sample CLI parser with read and person commands."""
    ap = argparse.ArgumentParser(prog="sample_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    register_standard_commands(sub, root_parser=ap, engine_name="sample_cli", package_name="cli_project")

    p_status = declare(
        sub.add_parser("status", help="Inspect current state"),
        effect="read",
        mcp=True,
        schema={"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
    )
    p_status.add_argument("id")
    p_status.add_argument("--json", action="store_true")
    p_status.set_defaults(
        _handler=lambda a: cliout.report(a, {"id": a.id}, cliout.OK, [a.id], engine="sample_cli")
    )

    p_approve = declare(sub.add_parser("approve", help="Human sign-off"), effect="person")
    p_approve.add_argument("--json", action="store_true")
    p_approve.set_defaults(_handler=lambda _a: cliout.OK)
    return ap


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = build_parser().parse_args(argv)
    return int(args._handler(args))


if __name__ == "__main__":
    sys.exit(main())
PY

python3 - <<'PY'
import pathlib

p = pathlib.Path("pyproject.toml")
p.write_text(
    p.read_text(encoding="utf-8").replace(
        'parser_factory = ""',
        'parser_factory = "cli_project.sample_cli:build_parser"',
    ),
    encoding="utf-8",
)
PY

uv run python scripts/gen_cli_ref.py
uv run python scripts/gen_cli_ref.py --check
uv run python scripts/gen_llms_txt.py
uv run python scripts/gen_llms_txt.py --check
grep -q 'docs/operator-rules.md' llms.txt || { echo "FAIL: llms.txt missing docs/operator-rules.md"; exit 1; }
grep -q '.agents/skills/cli-project/SKILL.md' llms.txt || {
  echo "FAIL: llms.txt missing cli-project router skill"
  exit 1
}
just _ci-cli-contract

# Validate schemas/cli/*.schema.json and live MCP outputSchema attachment
cat > schemas/cli/status.schema.json <<'JSON'
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "required": ["id"],
  "properties": {
    "id": {"type": "string"}
  }
}
JSON
just _ci-cli-contract

cat > schemas/cli/broken.schema.json <<'JSON'
{"properties": {"id": {"type": "string"}}}
JSON
if just _ci-cli-contract >/dev/null 2>&1; then
  echo "FAIL: _ci-cli-contract accepted schema without \$schema or type"
  exit 1
fi
rm -f schemas/cli/broken.schema.json

# Verify llms.txt drift fails _ci-cli-contract when llms.txt exists
printf 'stale\n' > llms.txt
if just _ci-cli-contract >/dev/null 2>&1; then
  echo "FAIL: _ci-cli-contract accepted stale llms.txt"
  exit 1
fi
uv run python scripts/gen_llms_txt.py

# Guard must exit 3 on person command and protected path, and 0 on read command
set +e
printf '{"tool_input":{"command":"sample_cli approve"}}' | uv run python -m cli_project.sample_cli guard >/dev/null
rc_person=$?
printf '{"tool_input":{"file_path":"OUTCOMES.md"}}' | uv run python -m cli_project.sample_cli guard >/dev/null
rc_path=$?
printf '{"tool_input":{"command":"sample_cli status item-1"}}' | uv run python -m cli_project.sample_cli guard >/dev/null
rc_ok=$?
set -e
[ "$rc_person" -eq 3 ] || { echo "FAIL: guard allowed person command (rc=$rc_person)"; exit 1; }
[ "$rc_path" -eq 3 ] || { echo "FAIL: guard allowed protected path (rc=$rc_path)"; exit 1; }
[ "$rc_ok" -eq 0 ] || { echo "FAIL: guard blocked read command (rc=$rc_ok)"; exit 1; }

# MCP tools/list must include read mcp=True tool with outputSchema and never person command
mcp_reply=$(printf '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n' | uv run python -m cli_project.sample_cli mcp)
echo "$mcp_reply" | grep -q 'sample_cli_status' || { echo "FAIL: MCP missing sample_cli_status"; exit 1; }
echo "$mcp_reply" | grep -q '"outputSchema"' || { echo "FAIL: MCP missing outputSchema"; exit 1; }
if echo "$mcp_reply" | grep -q 'approve'; then
  echo "FAIL: MCP exposed person command"
  exit 1
fi

# Plugin export --for all + MANIFEST.json verification
uv run python -m cli_project.sample_cli plugin export --for all --out dist/plugins --json >/dev/null
uv run python - <<'PY'
import pathlib
from cli_project.agent_cli.plugin import HARNESSES, verify_plugin_manifest

for harness in HARNESSES:
    pdir = pathlib.Path("dist/plugins") / harness
    assert pdir.is_dir(), f"missing {pdir}"
    assert verify_plugin_manifest(pdir, expected_version="0.1.0") == []

tamper = pathlib.Path("dist/plugins/claude/rules/AGENTS.md")
tamper.write_text("tampered\n", encoding="utf-8")
assert "changed: rules/AGENTS.md" in verify_plugin_manifest(
    pathlib.Path("dist/plugins/claude"), expected_version="0.1.0"
)
PY

echo "ok: agent-CLI contract is opt-in, linted, typed, and verified end-to-end"
