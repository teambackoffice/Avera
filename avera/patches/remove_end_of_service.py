import frappe


def execute():
	"""End of Service is removed: Employee Exit (Resignation Request -> Employee Separation) replaces it."""
	if frappe.db.exists("DocType", "End of Service"):
		frappe.delete_doc("DocType", "End of Service", force=True, ignore_missing=True)
