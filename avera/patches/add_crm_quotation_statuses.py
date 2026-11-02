from avera.api.crm_status import setup_crm_statuses
from avera.api.quotation_status import setup_rejection_reason_field


def execute():
    setup_crm_statuses()
    setup_rejection_reason_field()
