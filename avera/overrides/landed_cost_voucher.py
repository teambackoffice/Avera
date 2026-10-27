import frappe
from erpnext.stock.doctype.landed_cost_voucher.landed_cost_voucher import LandedCostVoucher as ERPNextLandedCostVoucher


class LandedCostVoucher(ERPNextLandedCostVoucher):
	def validate_receipt_documents(self):
		"""A draft voucher may point to a draft Purchase Receipt: the voucher is required before the
		receipt is submitted and is submitted together with it (see avera.overrides.purchase_receipt)."""
		if self.docstatus == 1:
			for d in self.purchase_receipts:
				if (
					d.receipt_document_type == "Purchase Receipt"
					and frappe.db.get_value("Purchase Receipt", d.receipt_document, "docstatus") == 0
				):
					frappe.throw(
						frappe._(
							"Submit Purchase Receipt {0}: this Landed Cost Voucher is submitted automatically with it."
						).format(frappe.utils.get_link_to_form("Purchase Receipt", d.receipt_document)),
						title=frappe._("Submit the Purchase Receipt"),
					)
		if self.docstatus != 0:
			return super().validate_receipt_documents()

		draft_receipts = [
			d
			for d in self.purchase_receipts
			if d.receipt_document_type == "Purchase Receipt"
			and frappe.db.get_value("Purchase Receipt", d.receipt_document, "docstatus") == 0
		]
		draft_names = {d.receipt_document for d in draft_receipts}
		rows, items = self.purchase_receipts, self.items
		# ERPNext rejects draft receipts: validate the other rows (and their items) with the standard checks
		self.purchase_receipts = [d for d in rows if d not in draft_receipts]
		self.items = [i for i in items if i.receipt_document not in draft_names]
		try:
			super().validate_receipt_documents()
		finally:
			self.purchase_receipts, self.items = rows, items

		for d in draft_receipts:
			company = frappe.db.get_value("Purchase Receipt", d.receipt_document, "company")
			if company != self.company:
				frappe.throw(
					frappe._("Row {0}: Purchase Receipt {1} is linked to company {2}.").format(
						d.idx, frappe.bold(d.receipt_document), frappe.bold(company)
					)
				)


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def purchase_receipt_without_lcv_query(doctype, txt, searchfield, start, page_len, filters):
	"""Receipt picker of the Landed Cost Voucher: only Purchase Receipts that have no voucher yet."""
	filters = frappe._dict(filters or {})
	has_lcv = frappe.get_all(
		"Landed Cost Purchase Receipt",
		filters={
			"receipt_document_type": "Purchase Receipt",
			"docstatus": ["<", 2],
			"parent": ["!=", filters.get("landed_cost_voucher") or ""],
		},
		pluck="receipt_document",
	)
	conditions = [
		["docstatus", "<", 2],
		["is_return", "=", 0],
		["company", "=", filters.get("company")],
	]
	if has_lcv:
		conditions.append(["name", "not in", has_lcv])
	if txt:
		conditions.append(["name", "like", f"%{txt}%"])
	return frappe.get_list(
		"Purchase Receipt",
		filters=conditions,
		fields=["name", "supplier", "posting_date"],
		order_by="posting_date desc, name desc",
		limit_start=start,
		limit_page_length=page_len,
		as_list=True,
	)
