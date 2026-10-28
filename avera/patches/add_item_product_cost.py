from avera.api.product_cost import backfill_product_cost, setup_product_cost_field


def execute():
	setup_product_cost_field()
	backfill_product_cost()
