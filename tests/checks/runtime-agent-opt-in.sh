#!/usr/bin/env bash
# chassis#47: has_runtime_agent is opt-in. The default stamp (the $1 argument) carries none of the
# runtime-agent contract; the `true` stamp carries all of it and its own tests/lint/type-check pass.
set -euo pipefail
tmpdir="$1"

for p in src/*/agent_contract evals/runtime tests/test_agent_contract.py docs/explanation/runtime-agent-contract.md; do
  compgen -G "$tmpdir/$p" >/dev/null && { echo "FAIL: default stamp contains $p (zero overhead when false)"; exit 1; }
done
grep -q 'has_runtime_agent: false' "$tmpdir/.copier-answers.yml" || { echo "FAIL: answer not recorded as false"; exit 1; }
grep -qE 'agent_contract|eval-runtime' "$tmpdir/AGENTS.md" "$tmpdir/justfile" "$tmpdir/CODEOWNERS" "$tmpdir/.github/workflows/adlc-gate.yaml" \
  && { echo "FAIL: default stamp mentions the runtime-agent contract"; exit 1; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
copier copy "$(git -C "$(dirname "$0")" rev-parse --show-toplevel)" "$work/s" --vcs-ref=HEAD --defaults --trust \
  --data project_name=RuntimeAgent --data python_package_name=runtime_agent --data description=x \
  --data author_name=T --data author_email=t@e.com --data github_owner=kaiverse-io \
  --data license=Proprietary --data has_runtime_agent=true --overwrite --quiet
cd "$work/s"
for p in src/runtime_agent/agent_contract/policy.py src/runtime_agent/agent_contract/definition.py \
  src/runtime_agent/agent_contract/sandbox.py src/runtime_agent/agent_contract/mcp_guard.py \
  src/runtime_agent/agent_contract/ifc.py src/runtime_agent/agent_contract/telemetry.py \
  evals/runtime/passk_gate.py evals/runtime/README.md \
  tests/test_agent_contract.py docs/explanation/runtime-agent-contract.md; do
  test -f "$p" || { echo "FAIL: has_runtime_agent=true did not stamp $p"; exit 1; }
done
grep -q 'agent_contract' CODEOWNERS || { echo "FAIL: CODEOWNERS does not cover agent_contract"; exit 1; }
grep -q 'passk_gate.py' .github/workflows/adlc-gate.yaml || { echo "FAIL: adlc-gate does not run the pass^k gate"; exit 1; }
if python3 -c "import yaml" 2>/dev/null; then
  python3 -c "import yaml; yaml.safe_load(open('.github/workflows/adlc-gate.yaml'))" \
    || { echo "FAIL: adlc-gate.yaml is not valid YAML with the flag on"; exit 1; }
else
  echo "note: PyYAML unavailable, skipped adlc-gate.yaml parse"
fi
grep -q 'agent_contract/\*\*' .github/workflows/adlc-gate.yaml || { echo "FAIL: adlc-gate does not watch agent_contract/"; exit 1; }
grep -q 'OUTCOMES.md' CODEOWNERS || { echo "FAIL: CODEOWNERS does not cover OUTCOMES.md"; exit 1; }
just --show eval-runtime >/dev/null || { echo "FAIL: no eval-runtime recipe"; exit 1; }
just eval-runtime 2>&1 | grep -q 'no-op' || { echo "FAIL: empty runtime evals are not a documented no-op"; exit 1; }
uv run ruff check . && uv run ruff format --check . && uv run mypy src/ \
  && uv run pytest -q tests/test_agent_contract.py || { echo "FAIL: stamped agent contract lint/type/tests"; exit 1; }
just ci-arch || { echo "FAIL: ci-arch rejects the agent_contract component"; exit 1; }
cat > evals/runtime/golden/flaky.json <<'JSON'
{"k":2,"min_pass_hat_k":0.9,"cases":[{"id":"c1","trials":[true,false,true]}]}
JSON
if just eval-runtime >/dev/null 2>&1; then echo "FAIL: pass^k gate passed a flaky agent"; exit 1; fi
echo "ok: runtime-agent contract is opt-in and green when enabled"
