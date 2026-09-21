import frappe
import json
from avera.api.lead_intake import create_lead


@frappe.whitelist(allow_guest=True)
def whatsapp_webhook():
    """
    WhatsApp Business API webhook endpoint.
    1. GET - Meta verify cheyyumbol (setup time-il oru thavana mathram)
    2. POST - Puthiya WhatsApp message vannaal (real-time)
    """

    # 1. GET request - verification handshake
    if frappe.request.method == "GET":
        verify_token = frappe.conf.get("whatsapp_verify_token")
        if frappe.request.args.get("hub.verify_token") == verify_token:
            return frappe.request.args.get("hub.challenge")
        frappe.throw("Invalid verify token")

    # 2. POST request - incoming WhatsApp message
    data = json.loads(frappe.request.data)

    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            messages = value.get("messages", [])
            contacts = value.get("contacts", [{}])

            for msg in messages:
                wa_id = msg.get("from")
                msg_id = msg.get("id")
                name = contacts[0].get("profile", {}).get("name", "WhatsApp Lead")

                # Same number-il ninnu already lead undenkil, puthiyath undakkilla
                if not frappe.db.exists("Lead", {"mobile_no": wa_id}):
                    create_lead(
                        {"name": name, "phone": wa_id},
                        channel="WhatsApp",
                        reference_id=msg_id
                    )

    return {"status": "success"}