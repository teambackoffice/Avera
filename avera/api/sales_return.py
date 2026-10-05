import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.permissions import add_permission, update_permission_property
from frappe.utils import cint

INVENTORY_MANAGER_ROLE = "Inventory Manager"
ACCOUNTS_ROLES = {"Accounts User", "Accounts Manager", "System Manager"}
APPROVED_STATE = "Approved"
INITIAL_STATE = "Draft"
SUBMITTED_STATE = "Submitted"


def setup_sales_return_approval():
	if not frappe.db.exists("Role", INVENTORY_MANAGER_ROLE):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": INVENTORY_MANAGER_ROLE,
				"desk_access": 1,
				"is_custom": 1,
			}
		).insert(ignore_permissions=True)

	if not frappe.db.exists(
		"Custom DocPerm", {"parent": "Sales Invoice", "role": INVENTORY_MANAGER_ROLE, "permlevel": 0}
	):
		add_permission("Sales Invoice", INVENTORY_MANAGER_ROLE, ptype="read")
	update_permission_property("Sales Invoice", INVENTORY_MANAGER_ROLE, 0, "read", 1)
	update_permission_property("Sales Invoice", INVENTORY_MANAGER_ROLE, 0, "write", 1)

	create_custom_fields(
		{
			"Sales Invoice": [
				{
					"fieldname": "custom_return_received_without_issues",
					"fieldtype": "Check",
					"label": "Returned Products Collected Without Issues",
					"default": "0",
					"depends_on": "eval:doc.is_return && doc.workflow_state == 'Approved'",
					"insert_after": "return_against",
				},
				{
					"fieldname": "custom_return_inventory_approved_by",
					"fieldtype": "Link",
					"label": "Inventory Manager Approved By",
					"options": "User",
					"read_only": 1,
					"hidden": 1,
					"no_copy": 1,
					"insert_after": "custom_return_received_without_issues",
				},
			]
		},
		update=True,
	)
	configure_sales_return_workflow()
	set_update_outstanding_default()


def configure_sales_return_workflow():
	workflow = frappe.get_doc("Workflow", "Sales Return")
	changed = False
	states_by_name = {state.state: state for state in workflow.states}
	for state_name in (INITIAL_STATE, SUBMITTED_STATE):
		if not frappe.db.exists("Workflow State", state_name):
			frappe.get_doc(
				{"doctype": "Workflow State", "workflow_state_name": state_name}
			).insert(ignore_permissions=True)

	if INITIAL_STATE not in states_by_name:
		workflow.append(
			"states",
			{
				"state": INITIAL_STATE,
				"doc_status": "0",
				"allow_edit": "Sales User",
			},
		)
		changed = True
		states_by_name[INITIAL_STATE] = workflow.states[-1]
	if SUBMITTED_STATE not in states_by_name:
		workflow.append(
			"states",
			{
				"state": SUBMITTED_STATE,
				"doc_status": "1",
				"allow_edit": "Accounts User",
			},
		)
		changed = True
		states_by_name[SUBMITTED_STATE] = workflow.states[-1]

	ordered_states = sorted(
		workflow.states,
		key=lambda state: (state.state != INITIAL_STATE, state.idx),
	)
	for idx, state in enumerate(ordered_states, start=1):
		if state.idx != idx:
			state.idx = idx
			changed = True
	workflow.states = ordered_states

	for state in workflow.states:
		if state.state == APPROVED_STATE:
			if str(state.doc_status) != "0":
				state.doc_status = "0"
				changed = True
			if state.allow_edit != INVENTORY_MANAGER_ROLE:
				state.allow_edit = INVENTORY_MANAGER_ROLE
				changed = True

	for transition in workflow.transitions:
		if transition.next_state == APPROVED_STATE:
			if transition.allowed != INVENTORY_MANAGER_ROLE:
				transition.allowed = INVENTORY_MANAGER_ROLE
				changed = True
			if transition.allow_self_approval:
				transition.allow_self_approval = 0
				changed = True
			if transition.state in states_by_name:
				state = states_by_name[transition.state]
				if state.allow_edit != INVENTORY_MANAGER_ROLE:
					state.allow_edit = INVENTORY_MANAGER_ROLE
					changed = True

	for transition in workflow.transitions:
		if transition.action in {"Approve", "Reject"}:
			if transition.allowed != INVENTORY_MANAGER_ROLE:
				transition.allowed = INVENTORY_MANAGER_ROLE
				changed = True
			if transition.allow_self_approval:
				transition.allow_self_approval = 0
				changed = True
		if transition.condition != "doc.is_return":
			transition.condition = "doc.is_return"
			changed = True

	for draft_state in (INITIAL_STATE, "Return Request"):
		for role in sorted(ACCOUNTS_ROLES):
			changed |= ensure_transition(
				workflow,
				state=draft_state,
				action="Submit",
				next_state=SUBMITTED_STATE,
				allowed=role,
				condition="not doc.is_return",
			)

	for role in sorted(ACCOUNTS_ROLES):
		changed |= ensure_transition(
			workflow,
			state=APPROVED_STATE,
			action="Submit",
			next_state=SUBMITTED_STATE,
			allowed=role,
			condition="doc.is_return and doc.custom_return_received_without_issues",
		)

	changed |= ensure_transition(
		workflow,
		state=INITIAL_STATE,
		action="Return Request",
		next_state="Return Requested",
		allowed="Sales User",
		condition="doc.is_return",
	)

	if changed:
		workflow.save(ignore_permissions=True)

	frappe.db.set_value(
		"Sales Invoice",
		{"docstatus": 0, "is_return": 0, "workflow_state": "Return Request"},
		"workflow_state",
		INITIAL_STATE,
		update_modified=False,
	)
	frappe.db.set_value(
		"Sales Invoice",
		{"docstatus": 1, "is_return": 0, "workflow_state": APPROVED_STATE},
		"workflow_state",
		SUBMITTED_STATE,
		update_modified=False,
	)

	frappe.clear_cache(doctype="Workflow")
	frappe.clear_cache(doctype="Sales Invoice")


def ensure_transition(workflow, *, state, action, next_state, allowed, condition):
	transition = next(
		(
			row
			for row in workflow.transitions
			if row.state == state
			and row.action == action
			and row.next_state == next_state
			and row.allowed == allowed
		),
		None,
	)
	if transition:
		if transition.condition != condition:
			transition.condition = condition
			return True
		return False

	workflow.append(
		"transitions",
		{
			"state": state,
			"action": action,
			"next_state": next_state,
			"allowed": allowed,
			"condition": condition,
			"allow_self_approval": 0,
		},
	)
	return True


def has_sales_return_permission(doc, ptype=None, user=None, **kwargs):
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if INVENTORY_MANAGER_ROLE not in roles or roles.intersection(ACCOUNTS_ROLES | {"Sales User"}):
		return True

	if doc.doctype == "Sales Invoice" and cint(doc.get("is_return")) and doc.docstatus == 0:
		if ptype in {"read", "write"}:
			return True
	return False


def sales_return_permission_query(user=None):
	user = user or frappe.session.user
	roles = set(frappe.get_roles(user))
	if INVENTORY_MANAGER_ROLE not in roles or roles.intersection(ACCOUNTS_ROLES | {"Sales User"}):
		return None
	return "`tabSales Invoice`.is_return = 1 and `tabSales Invoice`.docstatus = 0"


def validate_sales_return(doc, method=None):
	if not cint(doc.get("is_return")):
		return
	if doc.is_new() and cint(doc.get("custom_return_received_without_issues")):
		frappe.throw(_("Returned products can only be confirmed after Inventory Manager approval."))

	before_save = doc.get_doc_before_save()
	state_changed_to_approved = (
		before_save
		and before_save.get("workflow_state") != APPROVED_STATE
		and doc.get("workflow_state") == APPROVED_STATE
	)

	if state_changed_to_approved:
		if INVENTORY_MANAGER_ROLE not in frappe.get_roles():
			frappe.throw(_("Only an Inventory Manager can approve a Sales Return."))
		doc.custom_return_inventory_approved_by = frappe.session.user

	if before_save and doc.get("custom_return_received_without_issues") != before_save.get(
		"custom_return_received_without_issues"
	):
		if doc.get("workflow_state") != APPROVED_STATE:
			frappe.throw(_("Products can only be marked collected after Inventory Manager approval."))
		if INVENTORY_MANAGER_ROLE not in frappe.get_roles():
			frappe.throw(_("Only an Inventory Manager can confirm returned products were collected without issues."))

	if not state_changed_to_approved and doc.get("custom_return_inventory_approved_by") != (
		before_save.get("custom_return_inventory_approved_by") if before_save else None
	):
		frappe.throw(_("The Inventory Manager approval record cannot be changed directly."))


def validate_sales_return_submission(doc, method=None):
	if not cint(doc.get("is_return")):
		return

	if doc.get("workflow_state") != APPROVED_STATE or not doc.get("custom_return_inventory_approved_by"):
		frappe.throw(_("The Sales Return must be approved by an Inventory Manager before submission."))

	if not cint(doc.get("custom_return_received_without_issues")):
		frappe.throw(_("Confirm the returned products were collected without issues before submission."))

	if not set(frappe.get_roles()).intersection(ACCOUNTS_ROLES):
		frappe.throw(_("Only the Accounts Team can submit an approved Credit Note."))


def set_update_outstanding_default():
	filters = {
		"doctype_or_field": "DocField",
		"doc_type": "Sales Invoice",
		"field_name": "update_outstanding_for_self",
		"property": "default",
	}
	property_setter = frappe.db.get_value("Property Setter", filters, "name")
	if property_setter:
		doc = frappe.get_doc("Property Setter", property_setter)
		if doc.value != "0":
			doc.value = "0"
			doc.save(ignore_permissions=True)
	else:
		frappe.make_property_setter(
			"Sales Invoice",
			"update_outstanding_for_self",
			"default",
			"0",
			"Check",
			is_system_generated=True,
		)
	frappe.clear_cache(doctype="Sales Invoice")


def revert_sales_return_approval_setup():
	workflow = frappe.get_doc("Workflow", "Sales Return")
	workflow.set(
		"states",
		[
			{"state": "Return Request", "doc_status": "0", "allow_edit": "Sales User", "idx": 1},
			{"state": "Return Requested", "doc_status": "0", "allow_edit": "Sales User", "idx": 2},
			{"state": "Approved", "doc_status": "1", "allow_edit": "Stock Manager", "idx": 3},
			{"state": "Rejected", "doc_status": "0", "allow_edit": "Stock Manager", "idx": 4},
		],
	)
	workflow.set(
		"transitions",
		[
			{
				"state": "Return Request",
				"action": "Return Request",
				"next_state": "Return Requested",
				"allowed": "Sales User",
				"allow_self_approval": 1,
				"idx": 1,
			},
			{
				"state": "Return Requested",
				"action": "Approve",
				"next_state": "Approved",
				"allowed": "Sales User",
				"allow_self_approval": 1,
				"idx": 2,
			},
			{
				"state": "Return Requested",
				"action": "Reject",
				"next_state": "Rejected",
				"allowed": "Sales User",
				"allow_self_approval": 1,
				"idx": 3,
			},
		],
	)
	workflow.save(ignore_permissions=True)

	# Return state values migrated by the approval feature to the former states.
	frappe.db.set_value(
		"Sales Invoice",
		{"docstatus": 0, "is_return": 0, "workflow_state": "Draft"},
		"workflow_state",
		"Return Request",
		update_modified=False,
	)
	frappe.db.set_value(
		"Sales Invoice",
		{"docstatus": 0, "is_return": 1, "workflow_state": "Approved"},
		"workflow_state",
		"Return Requested",
		update_modified=False,
	)
	frappe.db.set_value(
		"Sales Invoice",
		{"docstatus": 1, "is_return": 0, "workflow_state": "Submitted"},
		"workflow_state",
		"Approved",
		update_modified=False,
	)

	for fieldname in ("custom_return_received_without_issues", "custom_return_inventory_approved_by"):
		field = frappe.db.get_value("Custom Field", {"dt": "Sales Invoice", "fieldname": fieldname})
		if field:
			frappe.delete_doc("Custom Field", field, ignore_permissions=True, force=True)

	property_setter = frappe.db.get_value(
		"Property Setter",
		{
			"doctype_or_field": "DocField",
			"doc_type": "Sales Invoice",
			"field_name": "update_outstanding_for_self",
			"property": "default",
		},
	)
	if property_setter:
		frappe.delete_doc("Property Setter", property_setter, ignore_permissions=True, force=True)

	permission = frappe.db.get_value(
		"Custom DocPerm", {"parent": "Sales Invoice", "role": "Inventory Manager", "permlevel": 0}
	)
	if permission:
		frappe.delete_doc("Custom DocPerm", permission, ignore_permissions=True, force=True)

	if not frappe.get_all("Has Role", filters={"role": "Inventory Manager"}, pluck="name"):
		if frappe.db.exists("Role", "Inventory Manager"):
			frappe.delete_doc("Role", "Inventory Manager", ignore_permissions=True, force=True)

	frappe.clear_cache(doctype="Workflow")
	frappe.clear_cache(doctype="Sales Invoice")
