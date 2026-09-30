import frappe
from frappe import _
from frappe.utils import cint

from avera.avera.doctype.avera_settings.avera_settings import (
	get_final_stage,
	get_guarded_doctypes,
	get_settings,
	is_privileged as user_is_privileged,
)


@frappe.whitelist()
def is_privileged():
	return user_is_privileged(frappe.session.user)


@frappe.whitelist()
def get_status_tracking_options():
	if not user_is_privileged(frappe.session.user):
		frappe.throw(_("Only privileged users can change PO status directly."))
	fieldname = get_settings().status_tracking_field
	field = frappe.get_meta("Purchase Order").get_field(fieldname)
	if not field:
		frappe.throw(_("The configured Purchase Order status field does not exist."))
	return [option for option in (field.options or "").splitlines() if option]


@frappe.whitelist()
def get_purchase_order_access(name):
	doc = frappe.get_doc("Purchase Order", name)
	doc.check_permission("read")
	settings = get_settings()
	privileged = user_is_privileged(frappe.session.user)
	return {
		"privileged": privileged,
		"enable_status_restrictions": bool(cint(settings.get("enable_status_restrictions"))),
		"status_tracking_field": settings.status_tracking_field,
		"final_stage": get_final_stage(),
		"allow_create": doc.docstatus == 1
		and (
			doc.get(settings.status_tracking_field) == get_final_stage()
			or (
				privileged
				and cint(settings.get("allow_privileged_users_to_bypass_create_rule"))
			)
		),
		"guarded_doctypes": sorted(get_guarded_doctypes()),
	}
