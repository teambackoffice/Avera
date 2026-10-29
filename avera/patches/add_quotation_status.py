from avera.api.quotation_status import backfill_status, setup_quotation_status_field


def execute():
	setup_quotation_status_field()
	backfill_status()
