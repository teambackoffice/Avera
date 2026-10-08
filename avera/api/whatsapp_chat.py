import frappe
import requests
from frappe import _
from frappe.utils import escape_html, get_fullname

from avera.avera.doctype.avera_integration_settings.avera_integration_settings import (
    get_integration_setting,
)

GRAPH_URL = "https://graph.facebook.com/v26.0"
CHAT_SUBJECT = "WhatsApp"

# Meta message status -> Communication delivery_status
STATUS_MAP = {"sent": "Sent", "delivered": "Sent", "read": "Read", "failed": "Error"}


def log_whatsapp_message(lead, text, sent_or_received, phone, message_id=None, sender_name=None):
    """Store one WhatsApp message as a Chat Communication on the Lead (shows in its timeline)."""
    comm = frappe.get_doc({
        "doctype": "Communication",
        "communication_type": "Communication",
        "communication_medium": "Chat",
        "subject": CHAT_SUBJECT,
        "content": escape_html(text or "").replace("\n", "<br>"),
        "sent_or_received": sent_or_received,
        "sender_full_name": sender_name,
        "phone_no": phone,
        "message_id": message_id,
        "delivery_status": "Sent" if sent_or_received == "Sent" else None,
        "seen": 1 if sent_or_received == "Sent" else 0,
        "reference_doctype": "Lead",
        "reference_name": lead,
    })
    comm.flags.skip_add_signature = True
    comm.insert(ignore_permissions=True)

    # Refresh the chat window for anyone who has this Lead open
    frappe.publish_realtime(
        "avera_whatsapp_message", {"lead": lead}, doctype="Lead", docname=lead, after_commit=True
    )
    return comm


def update_message_status(status):
    """Delivery/read/failed updates from Meta for messages we sent."""
    message_id = status.get("id")
    delivery_status = STATUS_MAP.get(status.get("status"))
    if not (message_id and delivery_status):
        return

    comm = frappe.db.get_value(
        "Communication",
        {"message_id": message_id, "communication_medium": "Chat"},
        ["name", "delivery_status", "content", "reference_name"],
        as_dict=True,
    )
    # Ignore unknown messages and never downgrade "Read" to "Sent"
    if not comm or comm.delivery_status == "Read" and delivery_status == "Sent":
        return

    values = {"delivery_status": delivery_status}
    if delivery_status == "Error":
        reason = "; ".join(
            e.get("title") or e.get("message") or str(e.get("code")) for e in status.get("errors", [])
        )
        values["content"] = f"{comm.content}<br><small>Not delivered: {escape_html(reason)}</small>"

    frappe.db.set_value("Communication", comm.name, values)
    frappe.publish_realtime(
        "avera_whatsapp_message",
        {"lead": comm.reference_name},
        doctype="Lead",
        docname=comm.reference_name,
        after_commit=True,
    )


@frappe.whitelist()
def get_whatsapp_messages(lead):
    frappe.has_permission("Lead", "read", lead, throw=True)
    return frappe.get_all(
        "Communication",
        filters={
            "reference_doctype": "Lead",
            "reference_name": lead,
            "communication_medium": "Chat",
            "subject": CHAT_SUBJECT,
        },
        fields=["name", "content", "sent_or_received", "creation", "delivery_status", "sender_full_name"],
        order_by="creation asc",
        limit=500,
    )


@frappe.whitelist(methods=["POST"])
def send_whatsapp_message(lead, message):
    frappe.has_permission("Lead", "write", lead, throw=True)

    message = (message or "").strip()
    if not message:
        frappe.throw(_("Message is empty"))

    phone = frappe.db.get_value("Lead", lead, "whatsapp_no") or frappe.db.get_value(
        "Lead", lead, "mobile_no"
    )
    if not phone:
        frappe.throw(_("This Lead has no WhatsApp or mobile number"))

    token = get_integration_setting("whatsapp_access_token")
    phone_number_id = get_integration_setting("whatsapp_phone_number_id")
    if not (token and phone_number_id):
        frappe.throw(
            _("Set WhatsApp Access Token and WhatsApp Phone Number ID in Avera Integration Settings")
        )

    to = "".join(ch for ch in phone if ch.isdigit())
    try:
        response = requests.post(
            f"{GRAPH_URL}/{phone_number_id}/messages",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": to,
                "type": "text",
                "text": {"body": message},
            },
            timeout=20,
        )
        data = response.json()
    except Exception:
        frappe.log_error(title=f"WhatsApp send to {to} failed")
        frappe.throw(_("Could not reach WhatsApp. Please try again."))

    if response.status_code >= 400 or data.get("error"):
        error = data.get("error") or {}
        frappe.log_error(title=f"WhatsApp send to {to} failed", message=frappe.as_json(data))
        frappe.throw(_("WhatsApp did not accept the message: {0}").format(error.get("message") or response.status_code))

    message_id = ((data.get("messages") or [{}])[0]).get("id")
    comm = log_whatsapp_message(
        lead, message, "Sent", phone, message_id, sender_name=get_fullname(frappe.session.user)
    )
    return comm.name
