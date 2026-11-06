import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

FIELDNAME = "custom_quotation_status"
STATUSES = ("Submitted", "Approved", "Rejected")
# Quotation Approval Workflow state -> Quotation Status
# (the pending state is "Request for Approval" on UAT and "Submit for Approval" on older setups)
WORKFLOW_STATUS = {
	"Request for Approval": "Submitted",
	"Submit for Approval": "Submitted",
	"Approved": "Approved",
	"Rejected": "Rejected",
}


def setup_quotation_status_field():
	create_custom_fields(
		{
			"Quotation": [
				{
					"fieldname": FIELDNAME,
					"fieldtype": "Select",
					"options": "\n" + "\n".join(STATUSES),
					"label": "Quotation Status",
					"insert_after": "valid_till",
					# set from the approval workflow state
					"read_only": 1,
					"read_only_depends_on": "",
					"allow_on_submit": 0,
					"no_copy": 1,
					"in_list_view": 1,
					"in_standard_filter": 1,
				}
			]
		},
		update=True,
	)


def get_status(doc):
	if status := WORKFLOW_STATUS.get(doc.get("workflow_state")):
		return status
	# submitted without the approval workflow
	return "Submitted" if doc.docstatus == 1 else None


def set_status(doc, method=None):
	doc.set(FIELDNAME, get_status(doc))


def clear_on_cancel(doc, method=None):
	doc.db_set(FIELDNAME, None)


def backfill_status():
	fields = ["name", "docstatus"]
	# workflow_state only exists once a workflow has been set up on Quotation
	if frappe.db.has_column("Quotation", "workflow_state"):
		fields.append("workflow_state")
	for doc in frappe.get_all("Quotation", filters={"docstatus": ["<", 2]}, fields=fields):
		frappe.db.set_value("Quotation", doc.name, FIELDNAME, get_status(doc), update_modified=False)


RESPONSE_FIELD = "custom_customer_response"
RESPONSES = ("Accepted", "Rejected")


def setup_customer_response_field():
	create_custom_fields(
		{
			"Quotation": [
				{
					"fieldname": RESPONSE_FIELD,
					"fieldtype": "Select",
					"options": "\n" + "\n".join(RESPONSES),
					"label": "Customer Response",
					"insert_after": FIELDNAME,
					# set from the Quotation list Actions menu
					"read_only": 1,
					"allow_on_submit": 1,
					"no_copy": 1,
					"in_list_view": 1,
					"in_standard_filter": 1,
				}
			]
		},
		update=True,
	)


REJECTION_REASON_FIELD = "custom_rejection_reason"


def setup_rejection_reason_field():
	create_custom_fields(
		{
			"Quotation": [
				{
					"fieldname": REJECTION_REASON_FIELD,
					"fieldtype": "Small Text",
					"label": "Rejection Reason",
					"insert_after": RESPONSE_FIELD,
					"read_only": 1,
					"allow_on_submit": 1,
					"no_copy": 1,
					"depends_on": f"eval:doc.{RESPONSE_FIELD}=='Rejected'",
				}
			]
		},
		update=True,
	)


@frappe.whitelist()
def set_customer_response(names, response, reason=None):
	from avera.api.crm_status import update_crm_from_quotation

	if response not in RESPONSES:
		frappe.throw(_("Customer Response must be Accepted or Rejected."))
	reason = (reason or "").strip()
	if response == "Rejected" and not reason:
		frappe.throw(_("Please enter the reason the customer rejected the Quotation."), title=_("Rejection Reason Required"))

	names = frappe.parse_json(names) if isinstance(names, str) else names
	updated, skipped = [], []
	for name in names:
		doc = frappe.get_doc("Quotation", name)
		doc.check_permission("write")
		if doc.docstatus != 1:
			# only a quotation sent to the customer can have their response
			skipped.append(name)
			continue
		doc.db_set({RESPONSE_FIELD: response, REJECTION_REASON_FIELD: reason if response == "Rejected" else None})
		update_crm_from_quotation(doc)
		updated.append(name)

	return {"updated": updated, "skipped": skipped}


@frappe.whitelist()
def make_customer(source_name, target_doc=None):
	"""Create -> Customer on an accepted Quotation to a Lead or Prospect, linked to its Lead, Opportunity and Prospect."""
	quotation = frappe.get_doc("Quotation", source_name)
	quotation.check_permission("read")
	if quotation.get(RESPONSE_FIELD) != "Accepted":
		frappe.throw(_("The customer has not accepted this Quotation."))

	if quotation.quotation_to == "Lead":
		from erpnext.crm.doctype.lead.lead import make_customer as make_customer_from_lead

		customer = make_customer_from_lead(quotation.party_name, target_doc)
	elif quotation.quotation_to == "Prospect":
		from erpnext.crm.doctype.prospect.prospect import make_customer as make_customer_from_prospect

		customer = make_customer_from_prospect(quotation.party_name, target_doc)
	else:
		frappe.throw(_("This Quotation is already for a Customer."))

	customer.opportunity_name = quotation.get("opportunity")
	customer.prospect_name = customer.get("prospect_name") or quotation.get("custom_prospect") or (
		quotation.party_name if quotation.quotation_to == "Prospect" else None
	)
	return customer
