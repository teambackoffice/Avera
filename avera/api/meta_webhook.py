import frappe
import requests
import json
from avera.api.lead_intake import create_lead


@frappe.whitelist(allow_guest=True)
def meta_webhook():
    """
    Meta (Facebook/Instagram) webhook endpoint.
    Rendu vidham requests varum:
    1. GET - Meta verify cheyyumbol (setup time-il oru thavana mathram)
    2. POST - Puthiya lead vannaal (real-time)
    """

    # 1. GET request - Meta-inte verification handshake
    if frappe.request.method == "GET":
        verify_token = frappe.conf.get("meta_verify_token")
        if frappe.request.args.get("hub.verify_token") == verify_token:
            return frappe.request.args.get("hub.challenge")
        frappe.throw("Invalid verify token")

    # 2. POST request - Puthiya lead data
    data = json.loads(frappe.request.data)

    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            leadgen_id = change.get("value", {}).get("leadgen_id")
            if not leadgen_id:
                continue

            lead_details = fetch_meta_lead_details(leadgen_id)
            create_lead(lead_details, channel="Meta Ads", reference_id=leadgen_id)

    return {"status": "success"}


def fetch_meta_lead_details(leadgen_id):
    """
    Meta-inte Graph API vazhi, leadgen_id use cheythu 
    actual lead details (name, email, phone) fetch cheyyuka.
    """
    token = frappe.conf.get("meta_page_access_token")

    response = requests.get(
        f"https://graph.facebook.com/v19.0/{leadgen_id}",
        params={"access_token": token}
    ).json()

    field_data = response.get("field_data", [])
    fields = {f["name"]: f["values"][0] for f in field_data}

    return {
        "name": fields.get("full_name") or fields.get("name"),
        "email": fields.get("email"),
        "phone": fields.get("phone_number"),
    }