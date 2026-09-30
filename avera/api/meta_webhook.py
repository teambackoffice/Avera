import frappe
import requests
import json
from avera.api.lead_intake import create_lead, meta_verification_response, verify_meta_signature
from avera.avera.doctype.avera_integration_settings.avera_integration_settings import (
    get_integration_setting,
)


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
                    create_lead(
                        lead_details,
                        channel="Meta Ads",
                        reference_id=leadgen_id,
                        message=lead_details.get("answers"),
                    )
            except Exception:
                frappe.log_error(title=f"Meta lead {leadgen_id} failed")

    return {"status": "success"}


def fetch_meta_lead_details(leadgen_id):
    """
    Fetch the actual lead details (name, email, phone) from Meta's
    Graph API using the leadgen_id.
    """
    token = get_integration_setting("meta_page_access_token")

    response = requests.get(
        f"https://graph.facebook.com/v19.0/{leadgen_id}",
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

    fields = {f["name"]: (f.get("values") or [""])[0] for f in response["field_data"]}
    full_name = fields.get("full_name") or fields.get("name") or " ".join(
        filter(None, [fields.get("first_name"), fields.get("last_name")])
    )

    return {
        "name": full_name,
        "email": fields.get("email"),
        "phone": fields.get("phone_number"),
        "company": fields.get("company_name"),
        # Keep every answer (including custom form questions) as a note on the lead
        "answers": "<br>".join(f"<b>{k}</b>: {v}" for k, v in fields.items()),
    }
