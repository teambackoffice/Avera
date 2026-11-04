import frappe

QI_WORKFLOW_REJECTED_STATE = "Rejected"


def execute():
	create_rejected_warehouses()
	submit_qi_on_workflow_reject()


def create_rejected_warehouses():
	"""Rejected Purchase Receipt items need a warehouse flagged 'Is Rejected Warehouse' in each company."""
	for company in frappe.get_all("Company", pluck="name"):
		if frappe.db.exists(
			"Warehouse", {"company": company, "is_rejected_warehouse": 1, "is_group": 0, "disabled": 0}
		):
			continue

		parent = frappe.db.get_value(
			"Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ["is", "not set"]}, "name"
		)
		existing = frappe.db.get_value(
			"Warehouse", {"company": company, "warehouse_name": "Rejected Warehouse"}, "name"
		)
		if existing:
			frappe.db.set_value("Warehouse", existing, "is_rejected_warehouse", 1)
			continue

		frappe.get_doc(
			{
				"doctype": "Warehouse",
				"warehouse_name": "Rejected Warehouse",
				"company": company,
				"parent_warehouse": parent,
				"is_rejected_warehouse": 1,
			}
		).insert(ignore_permissions=True)


def submit_qi_on_workflow_reject():
	"""The QC Manager's Reject submits the inspection as Rejected (it was left in draft), so the
	Purchase Receipt can be submitted with the items in the rejected warehouse."""
	for workflow in frappe.get_all(
		"Workflow", filters={"document_type": "Quality Inspection", "is_active": 1}, pluck="name"
	):
		frappe.db.set_value(
			"Workflow Document State",
			{"parent": workflow, "state": QI_WORKFLOW_REJECTED_STATE, "doc_status": "0"},
			"doc_status",
			"1",
		)
		frappe.clear_cache(doctype="Quality Inspection")
