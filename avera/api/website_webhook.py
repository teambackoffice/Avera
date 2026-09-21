import frappe
from avera.api.lead_intake import create_lead


@frappe.whitelist(allow_guest=True)
def submit_website_lead(name, email=None, phone=None, form_source="Contact Form"):
    """
    Website-ile ethenkilum form (Forums, Contact Form) submit cheyyumbol
    ee function call cheyyum, athu Lead create cheyyum.

    form_source: "Forums" or "Contact Form" or vere ethenkilum —
    ith 'Channel' field-il display aakum reporting-inu.
    """

    # Rate limit: same IP-il ninnu 1 minute-il 10-il kooduthal requests allow cheyyilla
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