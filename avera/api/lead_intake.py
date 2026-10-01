import hashlib
import hmac

import frappe
from frappe.utils import escape_html, now_datetime, validate_phone_number
from werkzeug.wrappers import Response

from avera.avera.doctype.avera_integration_settings.avera_integration_settings import (
    get_integration_setting,
)


def create_lead(lead_data: dict, channel: str, reference_id: str = None, message: str = None):
    """
    Shared by all channels (Meta, Website, WhatsApp, Email) to create a Lead.
    If the person already exists as a Lead (same reference id, email or phone),
    no new Lead is created; the message, if any, is added to it as a note.
    """
    email = (lead_data.get("email") or "").strip() or None
    phone = (lead_data.get("phone") or "").strip() or None

    # Lead phone fields only accept valid numbers; keep anything else in the note
    if phone and not validate_phone_number(phone):
        message = "<br>".join(filter(None, [message, f"Phone (invalid format): {escape_html(phone)}"]))
        phone = None

    # 1. Check whether this lead already exists (to avoid duplicates)
    existing = find_existing_lead(reference_id, email, phone)
    if existing:
        lead = frappe.get_doc("Lead", existing)
        if message:
            add_note(lead, message, channel)
        return lead

    # 2. Create a new Lead
    lead = frappe.get_doc({
        "doctype": "Lead",
        # ERPNext rejects names with "<" or ">" (e.g. Meta test leads)
        "lead_name": (lead_data.get("name") or "").replace("<", "").replace(">", "").strip()
        or email
        or phone
        or "Unknown",
        "company_name": lead_data.get("company"),
        "email_id": email,
        "mobile_no": phone,
        "whatsapp_no": phone if channel == "WhatsApp" else None,
        "custom_channel": channel,
        "custom_channel_reference_id": reference_id,
        "status": "Lead",
    })
    if message:
        lead.append("notes", {"note": message, "added_on": now_datetime()})
    lead.insert(ignore_permissions=True)
    frappe.db.commit()

    return lead


def find_existing_lead(reference_id=None, email=None, phone=None):
    """Find a Lead for the same person, even if they came in through another channel."""
    if reference_id:
        name = frappe.db.get_value("Lead", {"custom_channel_reference_id": reference_id})
        if name:
            return name

    if email:
        name = frappe.db.get_value("Lead", {"email_id": email})
        if name:
            return name

    if phone:
        # Match numbers stored with or without the leading "+"
        variants = list({phone, phone.lstrip("+"), "+" + phone.lstrip("+")})
        for field in ("mobile_no", "whatsapp_no", "phone"):
            name = frappe.db.get_value("Lead", {field: ("in", variants)})
            if name:
                return name


def add_note(lead, message, channel):
    lead.append("notes", {"note": f"[{channel}] {message}", "added_on": now_datetime()})
    lead.flags.ignore_mandatory = True
    lead.save(ignore_permissions=True)
    frappe.db.commit()


def meta_verification_response(verify_token_key):
    """Webhook setup handshake: Meta expects hub.challenge back as plain text."""
    args = frappe.request.args
    verify_token = get_integration_setting(verify_token_key)
    if (
        verify_token
        and args.get("hub.mode") == "subscribe"
        and args.get("hub.verify_token") == verify_token
    ):
        return Response(args.get("hub.challenge") or "", mimetype="text/plain")

    return Response("Invalid verify token", status=403, mimetype="text/plain")


def verify_meta_signature(app_secret_key):
    """Check the X-Hub-Signature-256 header to make sure the request really came from Meta."""
    app_secret = get_integration_setting(app_secret_key) or get_integration_setting("meta_app_secret")
    if not app_secret:
        # Allow local testing without the secret; production must configure it
        if frappe.conf.get("developer_mode"):
            return
        frappe.throw(f"{app_secret_key} is not configured", frappe.PermissionError)

    signature = frappe.request.headers.get("X-Hub-Signature-256") or ""
    expected = "sha256=" + hmac.new(
        app_secret.encode(), frappe.request.get_data(), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected):
        frappe.throw("Invalid signature", frappe.PermissionError)
