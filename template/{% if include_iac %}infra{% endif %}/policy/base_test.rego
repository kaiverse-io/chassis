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

test_denies_public_members_array_in_plan if {
	res := deny with input as {"resource_changes": [{
		"address": "example_iam_binding.bad",
		"type": "example_iam_binding",
		"change": {"actions": ["create"], "after": {"members": ["user:a@b.com", "allAuthenticatedUsers"]}},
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

test_ignores_delete_with_null_after_in_plan if {
	res := deny with input as {"resource_changes": [{
		"address": "example_iam.deleted",
		"type": "example_iam",
		"change": {"actions": ["delete"], "after": null},
	}]}
	count(res) == 0
}

test_denies_public_principal_in_hcl2_tf if {
	res := deny with input as {"resource": {
		"google_storage_bucket_iam_member": {"m": [{"member": "allUsers"}]},
		"google_storage_bucket_iam_binding": {"b": [{"members": ["allAuthenticatedUsers"]}]},
	}}
	count(res) == 2
}

test_allows_scoped_principal_in_hcl2_tf if {
	res := deny with input as {"resource": {
		"google_storage_bucket_iam_member": {"m": [{"member": "user:alice@example.com"}]},
	}}
	count(res) == 0
}
