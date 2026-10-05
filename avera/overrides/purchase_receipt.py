import frappe
from erpnext.stock.doctype.purchase_receipt.purchase_receipt import (
    make_purchase_invoice as erpnext_make_purchase_invoice,
)
from frappe import _
from frappe.utils import get_link_to_form


@frappe.whitelist()
def make_purchase_invoice(source_name, target_doc=None, args=None):
    """Block Purchase Invoice creation from a Purchase Receipt until a Landed Cost Voucher is submitted for it."""
    validate_landed_cost_voucher(source_name)
    return erpnext_make_purchase_invoice(source_name, target_doc=target_doc, args=args)


def validate_landed_cost_voucher(purchase_receipt):
    has_lcv = frappe.db.exists(
        "Landed Cost Purchase Receipt",
        {
            "receipt_document_type": "Purchase Receipt",
            "receipt_document": purchase_receipt,
            "docstatus": 1,
        },
    )
    if not has_lcv:
        frappe.throw(
            _("No Landed Cost Voucher has been generated for Purchase Receipt {0}.").format(
                get_link_to_form("Purchase Receipt", purchase_receipt)
            ),
            title=_("Landed Cost Voucher Missing"),
        )
