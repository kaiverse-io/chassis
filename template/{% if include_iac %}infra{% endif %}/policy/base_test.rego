package main

import rego.v1

test_denies_public_principal_in_plan if {
	res := deny with input as {"resource_changes": [{
		"address": "example_iam.bad",
		"type": "example_iam",
		"change": {"actions": ["create"], "after": {"member": "allUsers"}},
	}]}
	count(res) == 1
}

test_allows_scoped_principal_in_plan if {
	res := deny with input as {"resource_changes": [{
		"address": "example_iam.good",
		"type": "example_iam",
		"change": {"actions": ["create"], "after": {"member": "serviceAccount:app@proj.iam.gserviceaccount.com"}},
	}]}
	count(res) == 0
}
