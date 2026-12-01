package main

import rego.v1

# Generic OPA/Conftest policy slot for OpenTofu HCL2 and `tofu show -json` plans.
# Extend with project-specific cloud, IAM, and spend-ceiling invariants under infra/policy/.

deny contains msg if {
	some change in input.resource_changes
	member := object.get(change.change.after, "member", "")
	member in {"allUsers", "allAuthenticatedUsers"}
	msg := sprintf("Plan grants public principal %q on %s.", [member, change.address])
}
