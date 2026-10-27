from avera.api.purchase_order_reference import (
	backfill_purchase_order_reference,
	setup_purchase_order_reference_fields,
)


def execute():
	setup_purchase_order_reference_fields()
	backfill_purchase_order_reference()
