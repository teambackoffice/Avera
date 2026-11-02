import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import get_link_to_form

FIELDNAME = "custom_opportunity_for_lead"
OPEN_QUOTATION_FIELD = "custom_open_quotation"
OPPORTUNITY_FIELD = "custom_lead_opportunity"
QUOTATION_PROSPECT_FIELD = "custom_prospect"


def setup_prospect_lead_field():
    create_custom_fields(
        {
            "Prospect": [
                {
                    "fieldname": FIELDNAME,
                    "fieldtype": "Link",
                    "label": "Create Opportunity for Lead",
                    "options": "Lead",
                    "insert_after": "prospect_owner",
                    # set when the Prospect is opened from a Lead (status Opportunity or Create -> Quotation)
                    "hidden": 1,
                    "no_copy": 1,
                },
                {
                    "fieldname": OPEN_QUOTATION_FIELD,
                    "fieldtype": "Check",
                    "label": "Open Quotation after Save",
                    "insert_after": FIELDNAME,
                    "hidden": 1,
                    "no_copy": 1,
                },
                {
                    "fieldname": OPPORTUNITY_FIELD,
                    "fieldtype": "Link",
                    "label": "Lead Opportunity",
                    "options": "Opportunity",
                    "insert_after": OPEN_QUOTATION_FIELD,
                    "read_only": 1,
                    "no_copy": 1,
                    "depends_on": f"eval:doc.{OPPORTUNITY_FIELD}",
                },
            ],
            "Quotation": [
                {
                    "fieldname": QUOTATION_PROSPECT_FIELD,
                    "fieldtype": "Link",
                    "label": "Prospect",
                    "options": "Prospect",
                    "insert_after": "opportunity",
                    "read_only": 1,
                    "no_copy": 1,
                }
            ],
        },
        update=True,
    )


@frappe.whitelist()
def get_lead_prospect(lead):
    """The Prospect this Lead is already part of, if any."""
    frappe.has_permission("Lead", "read", lead, throw=True)
    return frappe.db.get_value("Prospect Lead", {"lead": lead, "parenttype": "Prospect"}, "parent")


@frappe.whitelist()
def create_opportunity_for_lead(lead):
    frappe.has_permission("Opportunity", "create", throw=True)
    return make_lead_opportunity(lead)


def make_lead_opportunity(lead, company=None):
    """The Lead's open Opportunity, else a new one (ERPNext's Lead -> Opportunity mapping); the Lead becomes Opportunity."""
    from erpnext.crm.doctype.lead.lead import make_opportunity

    name = frappe.db.get_value(
        "Opportunity",
        {"opportunity_from": "Lead", "party_name": lead, "status": ["not in", ["Lost", "Closed", "Converted"]]},
        order_by="creation desc",
    )
    if not name:
        opportunity = make_opportunity(lead)
        if company and not opportunity.company:
            opportunity.company = company
        opportunity.insert()
        name = opportunity.name

    frappe.db.set_value("Lead", lead, "status", "Opportunity")
    return name


@frappe.whitelist()
def make_quotation_for_lead(lead, prospect):
    """A new Quotation for the Lead, made from its Opportunity and linked to the Prospect."""
    from erpnext.crm.doctype.opportunity.opportunity import make_quotation

    frappe.has_permission("Quotation", "create", throw=True)
    frappe.has_permission("Prospect", "read", prospect, throw=True)

    opportunity = make_lead_opportunity(lead, company=frappe.db.get_value("Prospect", prospect, "company"))
    quotation = make_quotation(opportunity)
    quotation.set(QUOTATION_PROSPECT_FIELD, prospect)
    return quotation


def create_opportunity_from_prospect(doc, method=None):
    """doc_events hook: Prospect -> after_insert"""
    lead = doc.get(FIELDNAME)
    if not lead:
        return

    opportunity = make_lead_opportunity(lead, company=doc.company)
    doc.db_set(OPPORTUNITY_FIELD, opportunity, update_modified=False)
    if doc.get(OPEN_QUOTATION_FIELD):
        # the Prospect form opens the Quotation next
        return
    frappe.msgprint(
        _("Opportunity {0} created for Lead {1}.").format(
            get_link_to_form("Opportunity", opportunity), get_link_to_form("Lead", lead)
        ),
        title=_("Opportunity Created"),
        indicator="green",
    )


def mark_lead_and_opportunity_converted(doc, method=None):
    """doc_events hook: Customer -> after_insert

    A Customer made from a Lead or an Opportunity (Create -> Customer) converts both: the Lead and
    its open Opportunities, or the Opportunity and the Lead it came from.
    """
    lead, opportunity = doc.get("lead_name"), doc.get("opportunity_name")
    if not (lead or opportunity):
        return

    if opportunity and not lead:
        opportunity_from, party = frappe.db.get_value("Opportunity", opportunity, ["opportunity_from", "party_name"])
        if opportunity_from == "Lead":
            lead = party

    opportunities = {opportunity} if opportunity else set()
    if lead:
        opportunities.update(
            frappe.get_all(
                "Opportunity",
                filters={
                    "opportunity_from": "Lead",
                    "party_name": lead,
                    "status": ["not in", ["Lost", "Closed", "Converted"]],
                },
                pluck="name",
            )
        )
        frappe.db.set_value("Lead", lead, "status", "Converted")

    for name in opportunities:
        frappe.db.set_value("Opportunity", name, "status", "Converted")
