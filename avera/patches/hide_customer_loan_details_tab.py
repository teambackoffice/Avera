import frappe

# Lending inserts its "Loan Details" tab after email_id, inside the Address & Contact tab, which then shows
# Loan Details in its place. Loans are not used on Customers; hide the tab so Address & Contact is back.
LENDING_CUSTOMER_FIELDS = ("loan_details_tab", "is_npa")


def execute():
	for fieldname in LENDING_CUSTOMER_FIELDS:
		name = frappe.db.get_value("Custom Field", {"dt": "Customer", "fieldname": fieldname})
		if not name:
			continue
		field = frappe.get_doc("Custom Field", name)
		if not field.hidden:
			field.hidden = 1
			field.save(ignore_permissions=True)
