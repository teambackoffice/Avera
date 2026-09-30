import frappe
import json
from avera.api.lead_intake import create_lead, meta_verification_response, verify_meta_signature


@frappe.whitelist(allow_guest=True)
def whatsapp_webhook():
    """
    WhatsApp Business API webhook endpoint.
    1. GET - Meta's verification (only once, during webhook setup)
    2. POST - A new incoming WhatsApp message (real-time)
    """

    # 1. GET request - verification handshake
    if frappe.request.method == "GET":
        return meta_verification_response("whatsapp_verify_token")

    # 2. POST request - incoming WhatsApp message
    verify_meta_signature("whatsapp_app_secret")
    data = json.loads(frappe.request.get_data() or "{}")

    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            names = {
                c.get("wa_id"): c.get("profile", {}).get("name")
                for c in value.get("contacts", [])
            }

            # Delivery/read status updates have no "messages" and are skipped
            for msg in value.get("messages", []):
                wa_id = msg.get("from")
                try:
                    # New number -> new Lead; known number -> message added to that Lead as a note
                    create_lead(
                        {"name": names.get(wa_id) or "WhatsApp Lead", "phone": "+" + wa_id},
                        channel="WhatsApp",
                        reference_id=msg.get("id"),
                        message=get_message_text(msg),
                    )
                except Exception:
                    frappe.log_error(title=f"WhatsApp message from {wa_id} failed")

    return {"status": "success"}


def get_message_text(msg):
    msg_type = msg.get("type")
    if msg_type == "text":
        return msg.get("text", {}).get("body")
    if msg_type == "button":
        return msg.get("button", {}).get("text")
    if msg_type == "interactive":
        reply = msg.get("interactive", {})
        reply = reply.get("button_reply") or reply.get("list_reply") or {}
        return reply.get("title")
    if msg_type in ("image", "video", "document", "audio"):
        caption = msg.get(msg_type, {}).get("caption")
        return f"({msg_type}) {caption or ''}".strip()
    return f"({msg_type} message)"
