#!/usr/bin/env bash
# Verifies CaMeL/FIDES runtime IFC taint hardening:
#   - C4a: confidentiality enforced across ALL ToolEffect levels (incl. READ_ONLY / LOCAL_MUTATION)
#   - C4b: UNTRUSTED_EXTERNAL blocked on LOCAL_MUTATION unless opted in or cleared
#   - C4c: PolicyClearance bound to tool + optional args SHA-256 and consumed after max_uses
#   - F5/F6/F12: TaintContext.to_dict() / from_dict() strict round-trip and fail-closed validation
set -euo pipefail

repo_root="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ -n "${1:-}" ]; then
  default_dir="$1"
else
  default_dir="$work/default"
  copier copy "$repo_root" "$default_dir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
    --data "project_name=DefaultProject" --data "python_package_name=default_project" \
    --data "description=Default IFC zero-overhead check" --data "author_name=Test" \
    --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
    --data "license=Proprietary" --overwrite >/dev/null
fi

if compgen -G "$default_dir/src/*/agent_contract/ifc.py" >/dev/null; then
  echo "FAIL: default stamp contains agent_contract/ifc.py when has_runtime_agent=false"
  exit 1
fi

agent_dir="$work/agent"
copier copy "$repo_root" "$agent_dir" --vcs-ref=HEAD --defaults --skip-tasks --quiet \
  --data "project_name=IfcAgent" --data "python_package_name=ifc_agent" \
  --data "description=Runtime IFC taint check" --data "author_name=Test" \
  --data "author_email=test@example.com" --data "github_owner=kaiverse-io" \
  --data "license=Proprietary" --data "has_runtime_agent=true" --overwrite >/dev/null

ifc_py="$agent_dir/src/ifc_agent/agent_contract/ifc.py"
init_py="$agent_dir/src/ifc_agent/agent_contract/__init__.py"
test_py="$agent_dir/tests/test_agent_contract.py"

for f in "$ifc_py" "$init_py" "$test_py"; do
  test -f "$f" || { echo "FAIL: missing stamped file $f"; exit 1; }
done

PYTHONPATH="$agent_dir/src" python3 - "$ifc_py" "$init_py" "$test_py" <<'PY'
import json
import pathlib
import re
import sys

from ifc_agent.agent_contract import (
    ConfidentialityLevel,
    IFCViolation,
    InformationFlowError,
    PolicyClearance,
    TaintContext,
    TaintMetadata,
    ToolEffect,
    ToolSpec,
    TrustLabel,
    hash_tool_args,
    ifc,
    mint_clearance,
)

for raw_path in sys.argv[1:]:
    path = pathlib.Path(raw_path)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) <= 500, f"{path.name} exceeds 500 lines ({len(lines)})"
    too_long = [idx for idx, ln in enumerate(lines, 1) if len(ln) > 100]
    assert not too_long, f"{path.name} has lines > 100 chars: {too_long}"

ifc_lines = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
comment_lines = [ln for ln in ifc_lines if ln.lstrip().startswith("#")]
ratio = len(comment_lines) / max(1, len(ifc_lines))
assert ratio < 0.08, f"ifc.py comment ratio {ratio:.2%} >= 8%"
for idx, ln in enumerate(ifc_lines, 1):
    assert not re.search(r"#\s*noqa\b", ln), f"ifc.py:{idx} has noqa"
    assert not re.search(r"#\s*type:\s*ignore\b", ln), f"ifc.py:{idx} has type: ignore"

assert IFCViolation is InformationFlowError

# 1. C4a: Confidentiality enforced across ALL ToolEffect levels (incl. READ_ONLY & LOCAL_MUTATION)
secret_ctx = TaintContext()
secret_ctx.observe(
    TaintMetadata(
        trust=TrustLabel.TRUSTED_OPERATOR,
        confidentiality=ConfidentialityLevel.SECRET,
        sources=("vault:token",),
    )
)
for eff in ToolEffect:
    try:
        secret_ctx.check_tool_call(
            "public_sink", effect=eff, max_confidentiality=ConfidentialityLevel.PUBLIC
        )
    except IFCViolation:
        pass
    else:
        raise AssertionError(f"C4a regression: {eff} allowed SECRET context into PUBLIC sink")

secret_ctx.check_spec(
    ToolSpec(
        name="internal_vault_audit",
        effect=ToolEffect.READ_ONLY,
        max_confidentiality=ConfidentialityLevel.SECRET,
    )
)

# 2. C4b: UNTRUSTED_EXTERNAL blocked on LOCAL_MUTATION without explicit opt-in or clearance
untrusted_ctx = TaintContext()
untrusted_ctx.observe(
    TaintMetadata(
        trust=TrustLabel.UNTRUSTED_EXTERNAL,
        confidentiality=ConfidentialityLevel.PUBLIC,
        sources=("web:https://attacker.invalid",),
    )
)
untrusted_ctx.check_tool_call("safe_read", effect=ToolEffect.READ_ONLY)
for eff in (ToolEffect.LOCAL_MUTATION, ToolEffect.EXTERNAL_MUTATION, ToolEffect.EXFILTRATION):
    try:
        untrusted_ctx.check_tool_call("mutating_sink", effect=eff)
    except IFCViolation:
        pass
    else:
        raise AssertionError(f"C4b regression: untrusted {eff} allowed without clearance")

untrusted_ctx.check_tool_call(
    "write_temp_note", effect=ToolEffect.LOCAL_MUTATION, allow_untrusted_local=True
)

# 3. C4c: Scoped + argument-bound + single-use PolicyClearance
payload = {"recipient": "secops@example.com", "count": 1}
clearance = mint_clearance("send_alert", "secops", "incident #7", args=payload)
assert isinstance(clearance, PolicyClearance)
assert clearance.remaining_uses == 1 and not clearance.consumed

for bad_args in (None, {"recipient": "evil@example.com", "count": 1}):
    try:
        untrusted_ctx.check_tool_call(
            "send_alert", effect=ToolEffect.EXFILTRATION, args=bad_args, clearance=clearance
        )
    except IFCViolation:
        pass
    else:
        raise AssertionError(f"C4c regression: accepted bad args {bad_args!r}")

assert not clearance.consumed
untrusted_ctx.check_tool_call(
    "send_alert",
    effect=ToolEffect.EXFILTRATION,
    args={"count": 1, "recipient": "secops@example.com"},
    clearance=clearance,
)
assert clearance.consumed and clearance.remaining_uses == 0

try:
    untrusted_ctx.check_tool_call(
        "send_alert", effect=ToolEffect.EXFILTRATION, args=payload, clearance=clearance
    )
except IFCViolation:
    pass
else:
    raise AssertionError("C4c regression: replayed consumed clearance")

assert hash_tool_args({"a": 1, "b": [2, 3]}) == ifc.hash_tool_args({"b": (2, 3), "a": 1})

# 4. F5/F6/F12: Strict checkpoint serialization round-trip & tamper rejection
joined_ctx = TaintContext()
joined_ctx.observe(secret_ctx.meta)
joined_ctx.observe(untrusted_ctx.meta)
wire = json.loads(json.dumps(joined_ctx.to_dict()))
rehydrated = TaintContext.from_dict(wire)
assert rehydrated.meta == joined_ctx.meta

for invalid in (
    {},
    {**wire, "tampered": 1},
    {**wire, "trust": "root"},
    {**wire, "confidentiality": 0},
    {**wire, "confidentiality": False},
    {**wire, "sources": "vault:token"},
    {**wire, "sources": [""]},
):
    try:
        TaintContext.from_dict(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError(f"Checkpoint validation accepted tampered payload: {invalid!r}")
PY

echo "ok: runtime IFC taint hardening (C4a/C4b/C4c + checkpoint serialization) verified"
