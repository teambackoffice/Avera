import mimetypes

import frappe
import requests
from frappe import _
from frappe.utils import escape_html, get_fullname
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.utils.file_manager import save_file
from frappe.utils.user import get_users_with_role

from avera.avera.doctype.avera_integration_settings.avera_integration_settings import (
    get_integration_setting,
)

GRAPH_URL = "https://graph.facebook.com/v26.0"
CHAT_SUBJECT = "WhatsApp"

# Meta message status -> Communication delivery_status
STATUS_MAP = {"sent": "Sent", "delivered": "Sent", "read": "Read", "failed": "Error"}

MEDIA_TYPES = ("image", "video", "audio", "document", "sticker")
# WhatsApp size limits per media type (bytes)
MEDIA_LIMITS = {"image": 5, "video": 16, "audio": 16, "document": 100}
MEDIA_LIMITS = {k: v * 1024 * 1024 for k, v in MEDIA_LIMITS.items()}


def get_media_type(mime):
    """WhatsApp only shows JPEG/PNG as photos and MP4/3GPP as videos; anything else goes as a document."""
    if mime in ("image/jpeg", "image/png"):
        return "image"
    if mime in ("video/mp4", "video/3gpp"):
        return "video"
    if mime and mime.startswith("audio/"):
        return "audio"
    return "document"


def attachment_html(file_url, file_name, is_image=False):
    url, name = escape_html(file_url), escape_html(file_name or "attachment")
    if is_image:
        return (
            f'<a href="{url}" target="_blank"><img src="{url}" alt="{name}" '
            f'style="max-width: 220px; max-height: 220px; border-radius: 6px;"></a>'
        )
    return f'<a href="{url}" target="_blank">📎 {name}</a>'


def log_whatsapp_message(
    lead, text, sent_or_received, phone, message_id=None, sender_name=None, attachment=None
):
    """Store one WhatsApp message as a Chat Communication on the Lead (shows in its timeline).
    attachment: optional dict with file_url, file_name, is_image."""
    content = escape_html(text or "").replace("\n", "<br>")
    if attachment:
        content = "<br>".join(filter(None, [attachment_html(**attachment), content]))

    comm = frappe.get_doc({
        "doctype": "Communication",
        "communication_type": "Communication",
        "communication_medium": "Chat",
        "subject": CHAT_SUBJECT,
        "content": content,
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
        "avera_whatsapp_message",
        {"lead": lead, "is_incoming": sent_or_received == "Received"},
        doctype="Lead",
        docname=lead,
        after_commit=True,
    )
    if sent_or_received == "Received":
        notify_incoming_message(lead, text, sender_name, bool(attachment))
    return comm


def get_alert_recipients(lead):
    """Lead owner and assignees; Sales Managers when nobody owns the Lead yet."""
    lead_owner, assign = frappe.db.get_value("Lead", lead, ["lead_owner", "_assign"])
    users = set(frappe.parse_json(assign or "[]"))
    if lead_owner:
        users.add(lead_owner)
    # Webhook-created Leads are owned by Guest, who can't receive alerts
    users.discard("Guest")
    if not users:
        users.update(get_users_with_role("Sales Manager"))
    return list(users)


def notify_incoming_message(lead, text, sender_name=None, has_attachment=False):
    """Bell notification + desk pop-up for a new WhatsApp message from a customer."""
    users = get_alert_recipients(lead)
    if not users:
        return

    preview = (text or "").strip() or (_("Sent an attachment") if has_attachment else "")
    preview = preview[:100] + ("…" if len(preview) > 100 else "")
    sender = sender_name or lead

    enqueue_create_notification(users, {
        "type": "Alert",
        "document_type": "Lead",
        "document_name": lead,
        "subject": _("New WhatsApp message from {0}").format(frappe.bold(escape_html(sender))),
        "email_content": escape_html(preview),
    })

    for user in users:
        frappe.publish_realtime(
            "avera_whatsapp_alert",
            {"lead": lead, "sender": sender, "preview": preview},
            user=user,
            after_commit=True,
        )


def get_incoming_attachment(msg, lead):
    """Download a photo/video/voice note/document a customer sent and attach it to the Lead."""
    msg_type = msg.get("type")
    if msg_type not in MEDIA_TYPES:
        return None

    media = msg.get(msg_type) or {}
    token = get_integration_setting("whatsapp_access_token")
    if not (media.get("id") and token):
        return None

    headers = {"Authorization": f"Bearer {token}"}
    try:
        info = requests.get(f"{GRAPH_URL}/{media['id']}", headers=headers, timeout=20).json()
        response = requests.get(info["url"], headers=headers, timeout=60)
        response.raise_for_status()
    except Exception:
        frappe.log_error(title=f"WhatsApp media {media.get('id')} download failed")
        return None

    mime = (media.get("mime_type") or info.get("mime_type") or "").split(";")[0]
    file_name = media.get("filename") or f"whatsapp-{msg_type}{mimetypes.guess_extension(mime) or ''}"
    file_doc = save_file(file_name, response.content, "Lead", lead, is_private=1)
    return {
        "file_url": file_doc.file_url,
        "file_name": file_doc.file_name,
        "is_image": msg_type in ("image", "sticker"),
    }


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



@frappe.whitelist()
def mark_whatsapp_alerts_read(lead):
    """Opening the Lead counts as reading its WhatsApp alerts in the bell."""
    names = frappe.get_all(
        "Notification Log",
        filters={
            "for_user": frappe.session.user,
            "document_type": "Lead",
            "document_name": lead,
            "read": 0,
            "subject": ("like", "%WhatsApp%"),
        },
        pluck="name",
    )
    if names:
        frappe.db.set_value(
            "Notification Log", {"name": ("in", names)}, "read", 1, update_modified=False
        )
    return names

def call_graph(method, url, token, to, **kwargs):
    """Call the WhatsApp Graph API and turn any failure into a readable error for the user."""
    try:
        response = requests.request(
            method, url, headers={"Authorization": f"Bearer {token}"}, timeout=60, **kwargs
        )
        data = response.json()
    except Exception:
        frappe.log_error(title=f"WhatsApp send to {to} failed")
        frappe.throw(_("Could not reach WhatsApp. Please try again."))

    if response.status_code >= 400 or data.get("error"):
        error = data.get("error") or {}
        frappe.log_error(title=f"WhatsApp send to {to} failed", message=frappe.as_json(data))
        frappe.throw(
            _("WhatsApp did not accept the message: {0}").format(error.get("message") or response.status_code)
        )
    return data


@frappe.whitelist(methods=["POST"])
def send_whatsapp_message(lead, message=None, file_url=None):
    frappe.has_permission("Lead", "write", lead, throw=True)

    message = (message or "").strip()
    if not (message or file_url):
        frappe.throw(_("Type a message or attach a file"))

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
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to}
    attachment = None

    if file_url:
        file_doc = frappe.get_doc("File", {"file_url": file_url})
        frappe.has_permission("File", "read", doc=file_doc, throw=True)

        content = file_doc.get_content()
        if isinstance(content, str):
            content = content.encode()
        mime = mimetypes.guess_type(file_doc.file_name)[0] or "application/octet-stream"
        media_type = get_media_type(mime)
        if len(content) > MEDIA_LIMITS[media_type]:
            frappe.throw(
                _("File is too large for WhatsApp (max {0} MB for {1})").format(
                    MEDIA_LIMITS[media_type] // (1024 * 1024), media_type
                )
            )

        # 1. Upload the file to WhatsApp, 2. send it by its media id
        media_id = call_graph(
            "POST",
            f"{GRAPH_URL}/{phone_number_id}/media",
            token,
            to,
            data={"messaging_product": "whatsapp", "type": mime},
            files={"file": (file_doc.file_name, content, mime)},
        ).get("id")

        media = {"id": media_id}
        if message and media_type != "audio":  # voice notes cannot have a caption
            media["caption"] = message
        if media_type == "document":
            media["filename"] = file_doc.file_name
        payload.update({"type": media_type, media_type: media})

        # Keep the file on the Lead as well
        if not file_doc.attached_to_doctype:
            file_doc.db_set({"attached_to_doctype": "Lead", "attached_to_name": lead})
        attachment = {
            "file_url": file_doc.file_url,
            "file_name": file_doc.file_name,
            "is_image": media_type == "image",
        }
    else:
        payload.update({"type": "text", "text": {"body": message}})

    data = call_graph("POST", f"{GRAPH_URL}/{phone_number_id}/messages", token, to, json=payload)

    message_id = ((data.get("messages") or [{}])[0]).get("id")
    # A voice note has no caption, so its text is not shown to the customer
    text = message if not attachment or payload["type"] != "audio" else ""
    comm = log_whatsapp_message(
        lead,
        text,
        "Sent",
        phone,
        message_id,
        sender_name=get_fullname(frappe.session.user),
        attachment=attachment,
    )
    return comm.name
