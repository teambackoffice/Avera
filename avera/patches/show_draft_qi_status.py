from avera.qc.quality_inspection import backfill_qi_status, setup_qi_status_fields


def execute():
    setup_qi_status_fields()
    backfill_qi_status()
