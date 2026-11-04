from avera.api.margin import BELOW_MARGIN_FIELD
from avera.patches.sales_invoice_margin_approval import setup_margin_approval


def execute():
    """Quotations below the margin price need the Sales Manager's approval (avera.api.margin),
    the same way Sales Invoices need the Accounts Manager's."""
    setup_margin_approval(
        "Quotation",
        workflow_name="Quotation Approval",
        approver="Sales Manager",
        submitter="Sales User",
        below_margin=f"doc.{BELOW_MARGIN_FIELD} == 1",
    )
