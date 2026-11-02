import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

QUOTATION_SENT = "Quotation Sent"
QUOTATION_ACCEPTED = "Quotation Accepted"
QUOTATION_REJECTED = "Quotation Rejected"
QUOTATION_STATUSES = (QUOTATION_SENT, QUOTATION_REJECTED, QUOTATION_ACCEPTED)
# statuses a quotation does not override
FINAL = {"Lead": ("Converted", "Do Not Contact"), "Opportunity": ("Converted", "Lost", "Closed")}


def setup_crm_statuses():
    """Add the quotation statuses to Lead and Opportunity."""
    for doctype in ("Lead", "Opportunity"):
        options = (frappe.get_meta(doctype).get_field("status").options or "").split("\n")
        missing = [status for status in QUOTATION_STATUSES if status not in options]
        if missing:
            make_property_setter(doctype, "status", "options", "\n".join(options + missing), "Text", validate_fields_for_doctype=False)


def get_quotation_status(lead=None, opportunity=None):
    """Quotation Sent / Accepted / Rejected from the latest submitted Quotation of a Lead or Opportunity.

    A Lead's quotations are its own and those of its Opportunities.
    """
    quotation = frappe.qb.DocType("Quotation")
    condition = quotation.opportunity == opportunity
    if lead:
        opportunities = frappe.get_all(
            "Opportunity", filters={"opportunity_from": "Lead", "party_name": lead}, pluck="name"
        )
        condition = (quotation.quotation_to == "Lead") & (quotation.party_name == lead)
        if opportunities:
            condition |= quotation.opportunity.isin(opportunities)

    latest = (
        frappe.qb.from_(quotation)
        .select(quotation.status, quotation.custom_customer_response)
        .where((quotation.docstatus == 1) & condition)
        .orderby(quotation.creation, order=frappe.qb.desc)
        .limit(1)
        .run(as_dict=True)
    )
    if not latest or latest[0].status == "Lost":
        # no quotation, or ERPNext's own Lost Quotation status applies
        return None
    return {"Accepted": QUOTATION_ACCEPTED, "Rejected": QUOTATION_REJECTED}.get(
        latest[0].custom_customer_response, QUOTATION_SENT
    )


def get_lead_status(lead, current):
    if current in FINAL["Lead"]:
        return None
    status = get_quotation_status(lead=lead)
    if not status and frappe.db.exists(
        "Opportunity", {"opportunity_from": "Lead", "party_name": lead, "status": "Replied"}
    ):
        status = "Replied"
    return status


def get_opportunity_status(opportunity, current):
    if current in FINAL["Opportunity"]:
        return None
    return get_quotation_status(opportunity=opportunity)


def apply_lead_status(doc, method=None):
    """doc_events hook: Lead -> validate (after ERPNext recalculates the status)"""
    if not doc.is_new() and (status := get_lead_status(doc.name, doc.status)):
        doc.status = status


def apply_opportunity_status(doc, method=None):
    """doc_events hook: Opportunity -> validate (after ERPNext recalculates the status)"""
    if not doc.is_new() and (status := get_opportunity_status(doc.name, doc.status)):
        doc.status = status


def update_lead_from_opportunity(doc, method=None):
    """doc_events hook: Opportunity -> on_update; e.g. Replied on the Opportunity -> Replied on its Lead"""
    if doc.opportunity_from == "Lead" and doc.party_name:
        refresh_status("Lead", doc.party_name)


def update_crm_from_quotation(doc, method=None):
    """doc_events hook: Quotation -> on_submit, on_cancel; also after the customer's response is set"""
    opportunity = doc.get("opportunity")
    lead = doc.party_name if doc.quotation_to == "Lead" else None
    if opportunity:
        refresh_status("Opportunity", opportunity)
        if not lead:
            opportunity_from, party = frappe.db.get_value("Opportunity", opportunity, ["opportunity_from", "party_name"])
            lead = party if opportunity_from == "Lead" else None
    if lead:
        refresh_status("Lead", lead)


def refresh_status(doctype, name):
    current = frappe.db.get_value(doctype, name, "status")
    status = (get_lead_status if doctype == "Lead" else get_opportunity_status)(name, current)
    if status and status != current:
        frappe.db.set_value(doctype, name, "status", status)
