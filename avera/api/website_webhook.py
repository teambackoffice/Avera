import frappe
from avera.api.lead_intake import create_lead


@frappe.whitelist(allow_guest=True)
def submit_website_lead(name, email=None, phone=None, form_source="Contact Form"):
    """
    Called when any website form (Forums, Contact Form) is submitted;
    creates a Lead.

    form_source: "Forums", "Contact Form" or any other form name —
    shown in the 'Channel' field for reporting.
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

    lead = create_lead(
        {"name": name, "email": email, "phone": phone},
        channel=f"Website - {form_source}"
    )

    return {"status": "success", "lead_id": lead.name}