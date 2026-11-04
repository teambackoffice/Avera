import frappe
from erpnext.stock.doctype.purchase_receipt.purchase_receipt import (
    PurchaseReceipt as ERPNextPurchaseReceipt,
    make_purchase_invoice as erpnext_make_purchase_invoice,
)
from frappe import _
from frappe.utils import flt, get_link_to_form


class PurchaseReceipt(ERPNextPurchaseReceipt):
    def validate_qi_rejection(self, row):
        """Stock Settings stop a receipt whose inspection was rejected. Allow it when the whole
        row is received into the rejected warehouse (avera.qc.purchase_receipt.set_accepted_rejected_qty)."""
        if row.rejected_warehouse and flt(row.rejected_qty) and not flt(row.qty):
            return
        super().validate_qi_rejection(row)


@frappe.whitelist()
def make_purchase_invoice(source_name, target_doc=None, args=None):
    """Block Purchase Invoice creation from a Purchase Receipt until a Landed Cost Voucher is submitted for it."""
    validate_landed_cost_voucher(source_name)
    return erpnext_make_purchase_invoice(source_name, target_doc=target_doc, args=args)


def _get_landed_cost_voucher(purchase_receipt, docstatus):
    return frappe.db.get_value(
        "Landed Cost Purchase Receipt",
        {
            "receipt_document_type": "Purchase Receipt",
            "receipt_document": purchase_receipt,
            "docstatus": docstatus,
        },
        "parent",
    )


@frappe.whitelist()
def get_landed_cost_voucher_status(purchase_receipt):
    """Submitted / draft Landed Cost Voucher of a Purchase Receipt, for the reminder shown after submit."""
    frappe.has_permission("Purchase Receipt", "read", purchase_receipt, throw=True)
    return {
        "submitted": _get_landed_cost_voucher(purchase_receipt, 1),
        "draft": _get_landed_cost_voucher(purchase_receipt, 0),
    }


def validate_landed_cost_voucher(purchase_receipt):
    if not _get_landed_cost_voucher(purchase_receipt, 1):
        frappe.throw(
            _("No Landed Cost Voucher has been generated for Purchase Receipt {0}.").format(
                get_link_to_form("Purchase Receipt", purchase_receipt)
            ),
            title=_("Landed Cost Voucher Missing"),
        )


def validate_landed_cost_voucher_before_submit(doc, method=None):
    """A Purchase Receipt can be submitted only after a Landed Cost Voucher is created for it."""
    if doc.is_return or _get_landed_cost_voucher(doc.name, ["<", 2]):
        return
    frappe.throw(
        _("Create a Landed Cost Voucher for Purchase Receipt {0} before submitting it.").format(
            frappe.bold(doc.name)
        ),
        title=_("Landed Cost Voucher Missing"),
    )


def submit_draft_landed_cost_vouchers(doc, method=None):
    """Submit the receipt's draft Landed Cost Voucher(s) together with it, so the landed costs are applied."""
    for name in frappe.get_all(
        "Landed Cost Purchase Receipt",
        filters={"receipt_document_type": "Purchase Receipt", "receipt_document": doc.name, "docstatus": 0},
        pluck="parent",
        distinct=True,
    ):
        lcv = frappe.get_doc("Landed Cost Voucher", name)
        if lcv.distribute_charges_based_on != "Distribute Manually":
            # the receipt may have changed since the voucher was drafted
            lcv.get_items_from_purchase_receipts()
        lcv.flags.ignore_permissions = True
        lcv.submit()
