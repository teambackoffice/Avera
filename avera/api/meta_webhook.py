import frappe
import requests
import json
from frappe.utils import add_days, escape_html, get_datetime, now_datetime
from avera.api.lead_intake import create_lead, find_existing_lead, meta_verification_response, verify_meta_signature
from avera.avera.doctype.avera_integration_settings.avera_integration_settings import (
    get_integration_setting,
)

GRAPH_URL = "https://graph.facebook.com/v26.0"


@frappe.whitelist(allow_guest=True)
def meta_webhook():
    """
    Meta (Facebook/Instagram) webhook endpoint.
    Handles two kinds of requests:
    1. GET - Meta's verification (only once, during webhook setup)
    2. POST - A new lead is submitted (real-time)
    """

    # 1. GET request - Meta verification handshake
    if frappe.request.method == "GET":
        return meta_verification_response("meta_verify_token")

    # 2. POST request - new lead data
    verify_meta_signature("meta_app_secret")
    data = json.loads(frappe.request.get_data() or "{}")

    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "leadgen":
                continue

            leadgen_id = change.get("value", {}).get("leadgen_id")
            if not leadgen_id:
                continue

            # One failing lead should not stop the others
            try:
                lead_details = fetch_meta_lead_details(leadgen_id)
                if lead_details:
                    create_meta_lead(leadgen_id, lead_details)
            except Exception:
                frappe.log_error(title=f"Meta lead {leadgen_id} failed")

    return {"status": "success"}


def pull_meta_leads():
    """
    Scheduled fallback: fetch new leads from all lead forms of the Page.
    Covers leads that Meta did not push through the webhook. Leads already
    created (by webhook or an earlier run) are skipped via their Meta lead id.
    """
    token = get_integration_setting("meta_page_access_token")
    if not token:
        return

    started_at = now_datetime()
    last_synced = get_datetime(
        frappe.db.get_single_value("Avera Integration Settings", "meta_last_synced_on")
    )
    # Never synced (empty value comes back as year 0001): look back 7 days.
    # Later runs overlap 1 hour so no lead is missed.
    if not last_synced or last_synced.year < 2000:
        last_synced = add_days(started_at, -7)
    since = last_synced
    since_ts = int(since.timestamp()) - 3600

    try:
        forms = graph_get_all(f"{GRAPH_URL}/me/leadgen_forms", {"fields": "id,name", "limit": 100}, token)
        for form in forms:
            leads = graph_get_all(
                f"{GRAPH_URL}/{form['id']}/leads",
                {
                    "fields": "id,created_time,field_data",
                    "limit": 100,
                    "filtering": json.dumps(
                        [{"field": "time_created", "operator": "GREATER_THAN", "value": since_ts}]
                    ),
                },
                token,
            )
            for lead in leads:
                if find_existing_lead(reference_id=lead["id"]):
                    continue
                try:
                    create_meta_lead(lead["id"], parse_meta_fields(lead.get("field_data") or []))
                except Exception:
                    frappe.log_error(title=f"Meta lead {lead['id']} failed")
    except Exception:
        frappe.log_error(title="Meta lead pull failed")
        return

    frappe.db.set_single_value("Avera Integration Settings", "meta_last_synced_on", started_at)
    frappe.db.commit()


def graph_get_all(url, params, token):
    """GET a Graph API list and follow its pagination."""
    params = dict(params, access_token=token)
    rows = []
    while url:
        response = requests.get(url, params=params, timeout=30).json()
        if response.get("error"):
            frappe.throw(json.dumps(response["error"]))
        rows.extend(response.get("data", []))
        url = response.get("paging", {}).get("next")
        params = None  # the "next" URL already carries all parameters
    return rows


def create_meta_lead(leadgen_id, lead_details):
    return create_lead(
        lead_details,
        channel="Meta Ads",
        reference_id=leadgen_id,
        message=lead_details.get("answers"),
    )


def fetch_meta_lead_details(leadgen_id):
    """
    Fetch the actual lead details (name, email, phone) from Meta's
    Graph API using the leadgen_id.
    """
    token = get_integration_setting("meta_page_access_token")

    response = requests.get(
        f"{GRAPH_URL}/{leadgen_id}",
        params={"access_token": token},
        timeout=15,
    ).json()

    # Expired token or API error: log it instead of creating an empty "Unknown" lead
    if response.get("error") or not response.get("field_data"):
        frappe.log_error(
            title=f"Meta lead {leadgen_id}: could not fetch details",
            message=json.dumps(response, indent=1),
        )
        return None

    return parse_meta_fields(response["field_data"])


def parse_meta_fields(field_data):
    fields = {f["name"]: (f.get("values") or [""])[0] for f in field_data}
    full_name = fields.get("full_name") or fields.get("name") or " ".join(
        filter(None, [fields.get("first_name"), fields.get("last_name")])
    )

    return {
        "name": full_name,
        "email": fields.get("email"),
        "phone": fields.get("phone_number"),
        "company": fields.get("company_name"),
        # Keep every answer (including custom form questions) as a note on the lead
        "answers": "<br>".join(f"<b>{escape_html(k)}</b>: {escape_html(v)}" for k, v in fields.items()),
    }
