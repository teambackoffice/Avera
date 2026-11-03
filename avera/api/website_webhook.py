import json
from urllib.parse import unquote, urlparse

import frappe
import requests
from frappe import _
from frappe.rate_limiter import rate_limit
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

# WPForms uploads the photos to the website first and sends their URLs; only these hosts are fetched
ATTACHMENT_HOSTS = ("avera-iot.com",)
MAX_ATTACHMENTS = 6
MAX_ATTACHMENT_SIZE = 10 * 1024 * 1024


@frappe.whitelist(allow_guest=True)  # the website form may call with GET or POST
@rate_limit(limit=10, seconds=60)
def submit_support_ticket(name, email, phone=None, product=None, product_id=None, message=None, files=None):
    """
    Called by the website Support form; creates an Issue (the support ticket). The customer gets
    the acknowledgement email from the Issue after_insert hook, and Support creates the Warranty
    Claim from the Issue.

    product_id: the Serial No printed on the product.
    files: the form's file upload field, as WPForms sends it (a JSON list of {"url": ...}) or URLs.
    """
    if not (name or "").strip():
        frappe.throw(_("Name is required"))
    if not frappe.utils.validate_email_address((email or "").strip()):
        frappe.throw(_("A valid Email is required"))

    email, product, product_id = email.strip(), (product or "").strip(), (product_id or "").strip()
    issue = frappe.get_doc(
        {
            "doctype": "Issue",
            "subject": " - ".join(filter(None, (product, product_id))) or _("Support request from {0}").format(name),
            "description": escape_html((message or "").strip()).replace("\n", "<br>"),
            "raised_by": email,
            "custom_full_name": name.strip(),
            "custom_phone": (phone or "").strip(),
            "custom_product": product,
            "custom_product_id": product_id,
        }
    ).insert(ignore_permissions=True)

    attach_website_files(issue, files)
    return {"status": "success", "ticket_id": issue.name}


def attach_website_files(issue, files):
    """Attach the uploaded photos to the Issue; a file that cannot be fetched is logged, not fatal."""
    for url in parse_file_urls(files)[:MAX_ATTACHMENTS]:
        try:
            response = requests.get(url, timeout=15, stream=True)
            response.raise_for_status()
            content = response.raw.read(MAX_ATTACHMENT_SIZE + 1, decode_content=True)
            if len(content) > MAX_ATTACHMENT_SIZE:
                raise ValueError(f"larger than {MAX_ATTACHMENT_SIZE // (1024 * 1024)} MB")
            frappe.get_doc(
                {
                    "doctype": "File",
                    "file_name": unquote(urlparse(url).path.rsplit("/", 1)[-1]),
                    "content": content,
                    "is_private": 1,
                    "attached_to_doctype": "Issue",
                    "attached_to_name": issue.name,
                }
            ).insert(ignore_permissions=True)
        except Exception:
            frappe.log_error(title=f"Could not attach website file to {issue.name}: {url}")


def parse_file_urls(files):
    if not files:
        return []
    if isinstance(files, str):
        try:
            files = json.loads(files)
        except ValueError:
            files = files.replace(",", "\n").split()
    if isinstance(files, dict):
        files = [files]

    urls = [(f.get("url") if isinstance(f, dict) else f) or "" for f in files]
    return [url for url in urls if is_allowed_attachment_url(url)]


def is_allowed_attachment_url(url):
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == h or host.endswith(f".{h}") for h in ATTACHMENT_HOSTS)
