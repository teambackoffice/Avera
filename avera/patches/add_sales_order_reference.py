from avera.api.sales_order_reference import backfill_sales_order_reference, setup_sales_order_reference_fields


def execute():
	setup_sales_order_reference_fields()
	backfill_sales_order_reference()
