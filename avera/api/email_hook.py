import frappe


def tag_email_lead(doc, method):
    """
    When a Lead is auto-created from an incoming email (ERPNext native feature),
    tag its 'Channel' field as 'Email'.
    Only for received emails, and only if the Lead has no channel yet, so
    leads from Meta/WhatsApp/Website keep their original channel.
    """
    if (
        doc.reference_doctype == "Lead"
        and doc.communication_medium == "Email"
        and doc.sent_or_received == "Received"
        and not frappe.db.get_value("Lead", doc.reference_name, "custom_channel")
    ):
        frappe.db.set_value("Lead", doc.reference_name, "custom_channel", "Email")


def link_email_to_existing_lead(doc, method):
    """
    When an existing Lead emails in with a new subject, Frappe tries to create a
    new Lead, which fails with "Email Address must be unique" and the email is lost.
    Raising DuplicateEntryError makes Frappe attach the email to the existing Lead.
    """
    # Frappe sets ignore_mandatory only when creating the Lead from an incoming email
    if not (doc.flags.ignore_mandatory and doc.email_id):
        return

    if frappe.db.exists("Lead", {"email_id": doc.email_id}):
        raise frappe.DuplicateEntryError("Lead", doc.email_id)

    doc.custom_channel = doc.custom_channel or "Email"
