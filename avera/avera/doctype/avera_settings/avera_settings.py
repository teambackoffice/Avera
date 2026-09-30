import frappe
from frappe import _
from frappe.model.document import Document
from frappe.model.workflow import get_workflow
from frappe.utils import cint

SETTINGS_CACHE_KEY = "avera_settings"
DEFAULT_GUARDED_DOCTYPES = ("Purchase Receipt", "Purchase Invoice")


def clear_settings_cache():
	frappe.cache().delete_value(SETTINGS_CACHE_KEY)
	frappe.clear_cache(doctype="AVERA Settings")


def get_settings():
	cache = frappe.cache()
	settings = cache.get_value(SETTINGS_CACHE_KEY)
	if settings is None:
		settings = frappe._dict(frappe.get_single("AVERA Settings").as_dict())
		if settings.get("enable_status_restrictions") is None:
			settings.enable_status_restrictions = 1
		if not settings.get("status_tracking_field"):
			settings.status_tracking_field = "custom_po_status_tracking"
		settings.setdefault("privileged_users", [])
		settings.setdefault("guarded_doctypes", [])
		settings.setdefault("guarded_doctypes_initialized", 0)
		if settings.get("allow_privileged_users_to_bypass_create_rule") is None:
			settings.allow_privileged_users_to_bypass_create_rule = 0
		cache.set_value(SETTINGS_CACHE_KEY, dict(settings))
	return frappe._dict(settings)


def get_default_final_stage():
	workflow = get_workflow("Purchase Order")
	return next(
		(state.state for state in reversed(workflow.states) if cint(state.doc_status) == 1),
		None,
	)


def is_privileged(user):
	if not user:
		return False
	if user == "Administrator" or "System Manager" in frappe.get_roles(user):
		return True
	return user in {row.get("user") for row in get_settings().get("privileged_users", [])}


def get_final_stage():
	settings = get_settings()
	return settings.get("final_stage") or get_default_final_stage()


def get_guarded_doctypes():
	settings = get_settings()
	rows = settings.get("guarded_doctypes") or []
	configured = {row.get("doctype_name") for row in rows if row.get("doctype_name")}
	if not settings.get("guarded_doctypes_initialized"):
		return configured or set(DEFAULT_GUARDED_DOCTYPES)
	return configured


class AVERASettings(Document):
	def validate(self):
		if not self.final_stage:
			self.final_stage = get_default_final_stage()
		if not frappe.get_meta("Purchase Order").has_field(self.status_tracking_field):
			frappe.throw(_("The configured Purchase Order status field does not exist."))
		workflow_states = {state.state for state in get_workflow("Purchase Order").states}
		if self.final_stage and self.final_stage not in workflow_states:
			frappe.throw(_("Final Stage must be a state in the active Purchase Order Workflow."))
		if not self.guarded_doctypes_initialized:
			if not self.get("guarded_doctypes"):
				for doctype in DEFAULT_GUARDED_DOCTYPES:
					self.append("guarded_doctypes", {"doctype_name": doctype})
			self.guarded_doctypes_initialized = 1

	def on_update(self):
		clear_settings_cache()
