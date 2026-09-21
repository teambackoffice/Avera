import frappe

def create_lead(lead_data: dict, channel: str, reference_id: str = None):
    """
    Ella channels-um (Meta, Website, WhatsApp, Email) ee function use cheyyum
    Lead create cheyyan. Duplicate leads avoid cheyyan reference_id use cheyyunnu.
    """

    # 1. Ee lead already undo ennu check cheyyuka (duplicate avoid cheyyan)
    if reference_id and frappe.db.exists(
        "Lead", {"custom_channel_reference_id": reference_id}
    ):
        return frappe.get_doc("Lead", {"custom_channel_reference_id": reference_id})

    # 2. Puthiya Lead create cheyyuka
    lead = frappe.get_doc({
        "doctype": "Lead",
        "lead_name": lead_data.get("name") or "Unknown",
        "email_id": lead_data.get("email"),
        "mobile_no": lead_data.get("phone"),
        "custom_channel": channel,
        "custom_channel_reference_id": reference_id,
        "status": "Lead",
    })
    lead.insert(ignore_permissions=True)
    frappe.db.commit()

    return lead