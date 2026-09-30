import frappe
from frappe.model.document import Document


class AveraIntegrationSettings(Document):
	pass


def get_integration_setting(key):
	"""Read a CRM integration key from Avera Integration Settings,
	falling back to site_config.json so existing server setups keep working."""
	settings = frappe.get_cached_doc("Avera Integration Settings")
	meta_field = settings.meta.get_field(key)

	if meta_field and meta_field.fieldtype == "Password":
		value = settings.get_password(key, raise_exception=False)
	else:
		value = settings.get(key)

	return value or frappe.conf.get(key)
