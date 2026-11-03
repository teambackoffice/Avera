import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import getdate, today


def setup_issue_website_fields():
    """Fields the website Support form fills (avera.api.website_webhook.submit_support_ticket)."""
    create_custom_fields(
        {
            "Issue": [
                {"fieldname": "custom_full_name", "fieldtype": "Data", "label": "Full Name", "insert_after": "raised_by"},
                {"fieldname": "custom_phone", "fieldtype": "Data", "options": "Phone", "label": "Phone",
                    "insert_after": "custom_full_name"},
                {"fieldname": "custom_product", "fieldtype": "Data", "label": "Product", "insert_after": "custom_phone"},
                {"fieldname": "custom_product_id", "fieldtype": "Data", "label": "Product ID",
                    "insert_after": "custom_product", "description": "Serial No of the product, from the website form"},
            ]
        },
        update=True,
    )


def send_ticket_acknowledgement(doc, method=None):
    """Send acknowledgement email when a support ticket is created."""

    recipient = doc.get("raised_by")

    if not recipient or "@" not in recipient:
        return

    subject = f"Support Ticket Received - {doc.name}"

    message = f"""
    <p>Dear Customer,</p>

    <p>
        Thank you for contacting Avera IoT Support.
    </p>

    <p>
        Your support request has been received successfully.
    </p>

    <p>
        <strong>Ticket Number:</strong> {doc.name}
    </p>

    <p>
        Our support team will review your request and get back to you.
    </p>

    <p>
        Regards,<br>
        Avera IoT Support Team
    </p>
    """

    if not frappe.db.exists("Email Account", {"enable_outgoing": 1}):
        # no outgoing Email Account: the ticket must still be created
        frappe.log_error(title=f"Support ticket acknowledgement not sent for {doc.name}: no outgoing Email Account")
        return

    frappe.sendmail(
        recipients=[recipient],
        subject=subject,
        message=message,
        reference_doctype="Issue",
        reference_name=doc.name,
    )


def validate_issue_warranty(doc, method=None):
    """Check Avera and supplier warranty status for SUP-08."""

    # If either date is missing, warranty status cannot be checked
    # (check before getdate: getdate of an empty value is today)
    if not doc.get("custom_avera_warranty_expiry_date") or not doc.get("custom_supplier_warranty_expiry_date"):
        doc.custom_supplier_warranty_status = "Not Checked"
        doc.custom_potential_financial_loss = 0
        return

    avera_expiry = getdate(doc.custom_avera_warranty_expiry_date)
    supplier_expiry = getdate(doc.custom_supplier_warranty_expiry_date)

    today_date = getdate(today())

    # Avera warranty is still valid,
    # but supplier warranty has expired
    if avera_expiry >= today_date and supplier_expiry < today_date:
        doc.custom_supplier_warranty_status = "Expired"
        doc.custom_potential_financial_loss = 1

    # Both warranties are still valid
    elif avera_expiry >= today_date and supplier_expiry >= today_date:
        doc.custom_supplier_warranty_status = "Valid"
        doc.custom_potential_financial_loss = 0

    # Both warranties have expired
    elif avera_expiry < today_date and supplier_expiry < today_date:
        doc.custom_supplier_warranty_status = "Expired"
        doc.custom_potential_financial_loss = 0

    # Avera warranty expired, but supplier warranty is still valid
    else:
        doc.custom_supplier_warranty_status = "Valid"
        doc.custom_potential_financial_loss = 0