import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

# the Lending app's loan links on Sales Invoice, and Customer Alias, are not used
HIDDEN_FIELDS = {
    "Sales Invoice": ("loan", "loan_disbursement", "loan_repayment"),
    "Customer": ("alias",),
}


def execute():
    for doctype, fieldnames in HIDDEN_FIELDS.items():
        meta = frappe.get_meta(doctype)
        for fieldname in fieldnames:
            # the loan fields exist only where the Lending app is installed
            if meta.has_field(fieldname):
                make_property_setter(doctype, fieldname, "hidden", 1, "Check", validate_fields_for_doctype=False)
