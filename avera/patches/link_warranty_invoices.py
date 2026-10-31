import frappe

from avera.api.warranty import INVOICE_WARRANTY_LINKS, link_warranty_to_invoice


def execute():
    for doctype in INVOICE_WARRANTY_LINKS:
        for name in frappe.get_all(doctype, filters={"docstatus": 1, "is_return": 0}, pluck="name"):
            link_warranty_to_invoice(frappe.get_doc(doctype, name), "on_submit")
