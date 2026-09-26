import frappe


def fix_serial_no_from_pr(doc, method):
	"""
	When a Purchase Invoice is created/updated from a Purchase Receipt,
	ensure the Serial No / Serial and Batch Bundle on each item row
	matches what was actually received on the source Purchase Receipt,
	instead of ERPNext's default placeholder (item's naming series).
	"""
	for row in doc.items:
		if not row.purchase_receipt or not row.pr_detail:
			continue

		pr_item = frappe.db.get_value(
			"Purchase Receipt Item",
			row.pr_detail,
			["serial_no", "batch_no", "serial_and_batch_bundle"],
			as_dict=True,
		)

		if not pr_item:
			continue

		# Overwrite with the real received values
		if pr_item.serial_and_batch_bundle:
			row.serial_and_batch_bundle = pr_item.serial_and_batch_bundle

		if pr_item.serial_no:
			row.serial_no = pr_item.serial_no

		if pr_item.batch_no:
			row.batch_no = pr_item.batch_no