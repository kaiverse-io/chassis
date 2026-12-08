package main

import rego.v1

# Generic OPA/Conftest policy slot for OpenTofu HCL2 (*.tf) and `tofu show -json` plans.
# Extend with project-specific cloud, IAM, and spend-ceiling invariants under infra/policy/.

_public_principals := {"allUsers", "allAuthenticatedUsers"}

_obj_principals(obj) := principals if {
	is_object(obj)
	candidates := array.concat([object.get(obj, "member", "")], object.get(obj, "members", []))
	principals := {p | some p in candidates; p in _public_principals}
}

_hcl_blocks(raw) := raw if {
	is_array(raw)
}

_hcl_blocks(raw) := [raw] if {
	is_object(raw)
}

deny contains msg if {
	some change in input.resource_changes
	some member in _obj_principals(change.change.after)
	msg := sprintf("Plan grants public principal %q on %s.", [member, change.address])
}

deny contains msg if {
	some res_type, by_name in input.resource
	some res_name, raw in by_name
	some blk in _hcl_blocks(raw)
	some member in _obj_principals(blk)
	msg := sprintf("HCL resource %s.%s grants public principal %q.", [res_type, res_name, member])
}
