#!/usr/bin/env bash
# chassis#47: has_runtime_agent is opt-in. The default stamp (the $1 argument) carries none of the
# runtime-agent contract (incl. test_agent_contract_hardening.py & runtime-agent-safety.yaml);
# the `true` stamp carries all of it and passes YAML, ci-arch, eval-runtime, and contract + hardening tests.
# Full strict mypy + opengrep + coverage runs once in `just accept`'s combined Plane-2 `just ci` stamp.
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

for p in \
  src/*/agent_contract \
  evals/runtime \
  tests/test_agent_contract.py \
  tests/test_agent_contract_hardening.py \
  tests/test_agent_contract_ifc_and_passk.py \
  tests/test_agent_contract_telemetry.py \
  .opengrep/rules/runtime-agent-safety.yaml \
  docs/explanation/runtime-agent-contract.md; do
  compgen -G "$tmpdir/$p" >/dev/null && { echo "FAIL: default stamp contains $p (zero overhead when false)"; exit 1; }
done
grep -q 'has_runtime_agent: false' "$tmpdir/.copier-answers.yml" || { echo "FAIL: answer not recorded as false"; exit 1; }
grep -qE 'agent_contract|eval-runtime' "$tmpdir/AGENTS.md" "$tmpdir/justfile" "$tmpdir/CODEOWNERS" "$tmpdir/.github/workflows/adlc-gate.yaml" \
  && { echo "FAIL: default stamp mentions the runtime-agent contract"; exit 1; }

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
copier copy "$repo_root" "$work/s" --vcs-ref=HEAD --defaults --skip-tasks --trust \
  --data project_name=RuntimeAgent --data python_package_name=runtime_agent --data description=x \
  --data author_name=T --data author_email=t@e.com --data github_owner=kaiverse-io \
  --data license=Proprietary --data has_runtime_agent=true --overwrite --quiet
cd "$work/s"
for p in \
  src/runtime_agent/agent_contract/policy.py \
  src/runtime_agent/agent_contract/definition.py \
  src/runtime_agent/agent_contract/sandbox.py \
  src/runtime_agent/agent_contract/mcp_guard.py \
  src/runtime_agent/agent_contract/ifc.py \
  src/runtime_agent/agent_contract/ifc_types.py \
  src/runtime_agent/agent_contract/telemetry.py \
  .opengrep/rules/runtime-agent-safety.yaml \
  evals/runtime/passk_gate.py \
  evals/runtime/README.md \
  tests/test_agent_contract.py \
  tests/test_agent_contract_hardening.py \
  tests/test_agent_contract_ifc_and_passk.py \
  tests/test_agent_contract_telemetry.py \
  docs/explanation/runtime-agent-contract.md; do
  test -f "$p" || { echo "FAIL: has_runtime_agent=true did not stamp $p"; exit 1; }
done
grep -q 'agent_contract' CODEOWNERS || { echo "FAIL: CODEOWNERS does not cover agent_contract"; exit 1; }
grep -q 'passk_gate.py' .github/workflows/adlc-gate.yaml || { echo "FAIL: adlc-gate does not run the pass^k gate"; exit 1; }

yaml_py="$(resolve_yaml_python)"
# shellcheck disable=SC2086
$yaml_py - ".github/workflows/adlc-gate.yaml" <<'PY' || { echo "FAIL: adlc-gate.yaml is not valid YAML with has_runtime_agent=true"; exit 1; }
import pathlib, sys, yaml
data = yaml.safe_load(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
assert isinstance(data, dict) and "jobs" in data, data
PY

grep -q 'agent_contract/\*\*' .github/workflows/adlc-gate.yaml || { echo "FAIL: adlc-gate does not watch agent_contract/"; exit 1; }
grep -q 'OUTCOMES.md' CODEOWNERS || { echo "FAIL: CODEOWNERS does not cover OUTCOMES.md"; exit 1; }
just --show eval-runtime >/dev/null || { echo "FAIL: no eval-runtime recipe"; exit 1; }
if just eval-runtime >/dev/null 2>&1; then echo "FAIL: empty runtime evals must fail closed by default"; exit 1; fi
python3 evals/runtime/passk_gate.py --allow-empty 2>&1 | grep -q 'no-op' || { echo "FAIL: --allow-empty is not a documented no-op"; exit 1; }
if python3 evals/runtime/passk_gate.py --allow-empty --require-provenance >/dev/null 2>&1; then
  echo "FAIL: --allow-empty --require-provenance must still fail closed"
  exit 1
fi

if [ -x "$tmpdir/.venv/bin/python" ]; then
  PYTHONPATH="$work/s/src:$work/s" "$tmpdir/.venv/bin/python" -m ruff check . \
    && PYTHONPATH="$work/s/src:$work/s" "$tmpdir/.venv/bin/python" -m ruff format --check . \
    && PYTHONPATH="$work/s/src:$work/s" "$tmpdir/.venv/bin/python" -m pytest -q --no-cov -o addopts= tests/test_agent_contract.py tests/test_agent_contract_hardening.py tests/test_agent_contract_ifc_and_passk.py tests/test_agent_contract_telemetry.py \
    || { echo "FAIL: stamped agent contract + hardening lint/tests failed"; exit 1; }
fi

just ci-arch || { echo "FAIL: ci-arch rejects the agent_contract component"; exit 1; }
cat > evals/runtime/golden/flaky.json <<'JSON'
{"k":2,"min_pass_hat_k":0.9,"cases":[{"id":"c1","trials":[true,false,true]}]}
JSON
if just eval-runtime >/dev/null 2>&1; then echo "FAIL: pass^k gate passed a flaky agent"; exit 1; fi
echo "ok: runtime-agent contract is opt-in and green when enabled"
