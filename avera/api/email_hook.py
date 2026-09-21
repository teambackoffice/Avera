import frappe


def tag_email_lead(doc, method):
    """
    Email vazhi oru Lead auto-create aavumbol (ERPNext native feature),
    'Channel' field-il 'Email' ennu tag cheyyan.
    """
    if doc.reference_doctype == "Lead" and doc.communication_medium == "Email":
        frappe.db.set_value("Lead", doc.reference_name, "custom_channel", "Email")