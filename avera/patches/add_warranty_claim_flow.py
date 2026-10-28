from avera.support.warranty_claim import ensure_damaged_warehouses, setup_warranty_claim_fields


def execute():
	setup_warranty_claim_fields()
	ensure_damaged_warehouses()
