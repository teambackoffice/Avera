import frappe
from frappe.utils import escape_html

from avera.api.lead_intake import create_lead


@frappe.whitelist(allow_guest=True)
def submit_website_lead(name, email=None, phone=None, form_source="Contact Form", message=None, product=None):
    """
    Called when any website form (Forums, Contact Form) is submitted;
    creates a Lead.

    form_source: "Forums", "Contact Form" or any other form name —
    shown in the 'Channel' field for reporting.
    message / product: optional form fields, saved as a note on the Lead.
    """

    # Rate limit: allow at most 10 requests per minute from the same IP
    frappe.rate_limiter.rate_limit(
        key="website_lead_submit",
        limit=10,
        seconds=60,
    )

    if not name:
        frappe.throw("Name is required")
    if not email and not phone:
        frappe.throw("Email or Phone is required")

    # Website text is untrusted: escape it before storing it as an HTML note
    note = "<br>".join(
        f"<b>{label}</b>: {escape_html(value.strip()).replace(chr(10), '<br>')}"
        for label, value in (("Product", product), ("Message", message))
        if value and value.strip()
    )

    lead = create_lead(
        {"name": name, "email": email, "phone": phone},
        channel=f"Website - {form_source}",
        message=note or None,
    )

    return {"status": "success", "lead_id": lead.name}