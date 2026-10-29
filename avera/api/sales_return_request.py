"""Sales Return Request flow: setup, and the checks on the Sales Return (Delivery Note return)
and the Credit Note (Sales Invoice return)."""

from collections import defaultdict

import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import cint, flt, get_link_to_form

LINK_FIELD = "custom_sales_return_request"
RETURN_WINDOW_FIELD = "custom_return_window_days"
WORKFLOW = "Sales Return Request"
WORKFLOW_STATES = (
	# state, doc_status, allow_edit, style
	("Draft", "0", "Sales User", ""),
	("Pending Review", "0", "Sales Manager", "Warning"),
	("Pending Approval", "0", "Stock Manager", "Warning"),
	("Approved", "1", "Stock Manager", "Success"),
	("Rejected", "0", "Sales Manager", "Danger"),
)
WORKFLOW_TRANSITIONS = (
	# state, action, next_state, allowed
	("Draft", "Request for Approval", "Pending Review", "Sales User"),
	("Pending Review", "Submit for Approval", "Pending Approval", "Sales Manager"),
	("Pending Review", "Reject", "Rejected", "Sales Manager"),
	("Pending Approval", "Approve", "Approved", "Stock Manager"),
	("Pending Approval", "Reject", "Rejected", "Stock Manager"),
)


def setup_sales_return_request():
	link = {
		"fieldname": LINK_FIELD,
		"fieldtype": "Link",
		"options": "Sales Return Request",
		"label": "Sales Return Request",
		"insert_after": "return_against",
		"depends_on": "eval:doc.is_return",
		"no_copy": 1,
		"search_index": 1,
	}
	create_custom_fields(
		{
			"Customer": [
				{
					"fieldname": RETURN_WINDOW_FIELD,
					"fieldtype": "Int",
					"label": "Return Window (Days)",
					"insert_after": "customer_group",
					"description": "Days after delivery within which a Sales Return Request can be made. 0 = no limit.",
				}
			],
			"Delivery Note": [link],
			"Sales Invoice": [link],
		},
		update=True,
	)
	setup_workflow()


def setup_workflow():
	for state, _doc_status, _allow_edit, style in WORKFLOW_STATES:
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state, "style": style}).insert(
				ignore_permissions=True
			)
	for action in {t[1] for t in WORKFLOW_TRANSITIONS}:
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
				ignore_permissions=True
			)

	# created once; later changes made on the site are kept
	if frappe.db.exists("Workflow", WORKFLOW):
		return
	frappe.get_doc(
		{
			"doctype": "Workflow",
			"workflow_name": WORKFLOW,
			"document_type": "Sales Return Request",
			"workflow_state_field": "workflow_state",
			"is_active": 1,
			"send_email_alert": 0,
			"states": [
				{"state": state, "doc_status": doc_status, "allow_edit": allow_edit}
				for state, doc_status, allow_edit, _style in WORKFLOW_STATES
			],
			"transitions": [
				{"state": state, "action": action, "next_state": next_state, "allowed": allowed, "allow_self_approval": 1}
				for state, action, next_state, allowed in WORKFLOW_TRANSITIONS
			],
		}
	).insert(ignore_permissions=True)


# ---------------------------------------------------------------- Sales Return (Delivery Note return)


def validate_delivery_note_return(doc, method=None):
	"""A Sales Return against a Delivery Note needs an approved Sales Return Request for that Delivery Note."""
	if not cint(doc.get("is_return")) or not doc.get("return_against"):
		return

	if not doc.get(LINK_FIELD):
		doc.set(LINK_FIELD, _find_approved_request(doc))
	if not doc.get(LINK_FIELD):
		frappe.throw(
			_("A Sales Return against Delivery Note {0} needs an approved Sales Return Request. Create one and get it approved first.").format(
				doc.return_against
			),
			title=_("Sales Return Request Required"),
		)

	request = frappe.get_doc("Sales Return Request", doc.get(LINK_FIELD))
	if request.docstatus != 1:
		frappe.throw(
			_("Sales Return Request {0} is not approved yet (status: {1})").format(
				get_link_to_form("Sales Return Request", request.name), request.get("workflow_state") or _("Draft")
			),
			title=_("Sales Return Request Not Approved"),
		)
	if request.delivery_note != doc.return_against:
		frappe.throw(
			_("Sales Return Request {0} is for Delivery Note {1}, not {2}").format(
				request.name, request.delivery_note, doc.return_against
			)
		)
	if other := frappe.db.get_value(
		"Delivery Note", {LINK_FIELD: request.name, "docstatus": ["<", 2], "name": ["!=", doc.name]}
	):
		frappe.throw(_("Sales Return {0} is already made for Sales Return Request {1}").format(other, request.name))

	allowed = defaultdict(float)
	for row in request.items:
		allowed[row.item_code] += flt(row.qty)
	returned = defaultdict(float)
	for row in doc.items:
		returned[row.item_code] += abs(flt(row.qty))
	for item_code, qty in returned.items():
		if qty > allowed[item_code]:
			frappe.throw(
				_("Item {0}: return qty {1} is more than the {2} approved in Sales Return Request {3}").format(
					item_code, qty, allowed[item_code], request.name
				)
			)


def _find_approved_request(doc):
	# a return made with Create > Return on the Delivery Note: use the approved request when there is only one
	names = frappe.get_all(
		"Sales Return Request",
		filters={"docstatus": 1, "delivery_note": doc.return_against},
		pluck="name",
	)
	used = set(
		frappe.get_all("Delivery Note", filters={LINK_FIELD: ["in", names], "docstatus": ["<", 2]}, pluck=LINK_FIELD)
	) if names else set()
	unused = [name for name in names if name not in used]
	return unused[0] if len(unused) == 1 else None


# ---------------------------------------------------------------- Credit Note (Sales Invoice return)


def validate_credit_note(doc, method=None):
	"""A Credit Note needs a submitted Sales Return against the invoice's Delivery Note."""
	if not cint(doc.get("is_return")) or not doc.get("return_against"):
		return
	if cint(frappe.db.get_value("Sales Invoice", doc.return_against, "update_stock")):
		# the invoice moved the stock itself: its credit note is the stock return
		return

	delivery_notes = get_invoice_delivery_notes(doc.return_against)
	if not delivery_notes:
		return
	if not frappe.db.exists(
		"Delivery Note", {"is_return": 1, "docstatus": 1, "return_against": ["in", delivery_notes]}
	):
		frappe.throw(
			_("Create and submit the Sales Return against Delivery Note {0} before making this Credit Note.").format(
				", ".join(delivery_notes)
			),
			title=_("Sales Return Not Submitted"),
		)


def get_invoice_delivery_notes(invoice):
	items = frappe.get_all(
		"Sales Invoice Item", filters={"parent": invoice, "parenttype": "Sales Invoice"}, fields=["delivery_note", "sales_order"]
	)
	names = {row.delivery_note for row in items if row.delivery_note}
	child_filters = [("against_sales_invoice", "=", invoice)]
	if sales_orders := list({row.sales_order for row in items if row.sales_order}):
		child_filters.append(("against_sales_order", "in", sales_orders))
	for field, op, value in child_filters:
		names.update(
			frappe.get_all(
				"Delivery Note",
				filters=[["Delivery Note Item", field, op, value], ["docstatus", "=", 1], ["is_return", "=", 0]],
				pluck="name",
				distinct=True,
			)
		)
	return sorted(names)


# ---------------------------------------------------------------- links back to the request


def update_request_links(doc, method=None):
	"""Delivery Note / Sales Invoice return submitted or cancelled: show it on the Sales Return Request."""
	if not cint(doc.get("is_return")) or not doc.get(LINK_FIELD):
		return
	field = "sales_return" if doc.doctype == "Delivery Note" else "credit_note"
	value = doc.name if doc.docstatus == 1 else None
	frappe.db.set_value("Sales Return Request", doc.get(LINK_FIELD), field, value)


def allow_cancel_of_return(doc, method=None):
	# the approved request links back to this return; that link must not block its cancellation
	if cint(doc.get("is_return")) and doc.get(LINK_FIELD):
		doc.ignore_linked_doctypes = (*(getattr(doc, "ignore_linked_doctypes", None) or ()), "Sales Return Request")
