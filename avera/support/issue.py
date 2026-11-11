import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import add_days, cint, getdate, today

# warranty period the Delivery Note's customer Warranty also uses (avera.api.warranty)
SALES_WARRANTY_ITEM_FIELD = "custom_is_warranty_item_sales"
SALES_WARRANTY_DAYS_FIELD = "custom_warranty_period_purchase_days"
# and the supplier's, which the Purchase Receipt's Warranty uses (the field names are swapped on Item)
SUPPLIER_WARRANTY_ITEM_FIELD = "custom_is_warranty_item_purchase"
SUPPLIER_WARRANTY_DAYS_FIELD = "custom_warranty_period_sales_days"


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


def set_invoice_warranty(doc, method=None):
    """doc_events hook: Issue -> validate

    The Avera warranty runs from the Invoice's Posting Date for the item's warranty period; the Issue
    is within warranty when it was opened on or before that expiry.
    """
    if not doc.get("custom_invoice_id"):
        doc.custom_invoice_date = None
        doc.custom_warranty_status = None
        return

    invoice = frappe.db.get_value(
        "Sales Invoice", doc.custom_invoice_id, ["posting_date", "customer", "docstatus"], as_dict=True
    )
    if invoice.docstatus != 1:
        frappe.throw(_("Invoice {0} is not submitted.").format(frappe.bold(doc.custom_invoice_id)))
    if not doc.customer:
        # the Issue's customer is the invoice's (the form also fills it when the Invoice ID is chosen)
        doc.customer = invoice.customer
    elif invoice.customer != doc.customer:
        frappe.throw(
            _("Invoice {0} belongs to {1}, not to this Issue's customer.").format(
                frappe.bold(doc.custom_invoice_id), frappe.bold(invoice.customer)
            )
        )

    doc.custom_invoice_date = invoice.posting_date
    period_days = get_warranty_period_days(doc)
    if not period_days:
        # no warranty item on the invoice: validity cannot be checked
        doc.custom_warranty_status = None
        return

    expiry = getdate(add_days(invoice.posting_date, period_days))
    doc.custom_avera_warranty_expiry_date = expiry
    doc.custom_warranty_status = (
        "Within Warranty" if getdate(doc.opening_date or today()) <= expiry else "Out of Warranty"
    )


def get_warranty_period_days(doc):
    """Warranty days of the Issue's product on its invoice: the Product ID's item, else the first
    warranty item on the invoice."""
    items = frappe.get_all(
        "Sales Invoice Item", filters={"parent": doc.custom_invoice_id}, pluck="item_code", order_by="idx"
    )
    serial_item = doc.get("custom_product_id") and frappe.db.get_value(
        "Serial No", doc.custom_product_id, "item_code"
    )
    if serial_item in items:
        items = [serial_item]

    for item_code in items:
        is_warranty_item, days = frappe.get_cached_value(
            "Item", item_code, [SALES_WARRANTY_ITEM_FIELD, SALES_WARRANTY_DAYS_FIELD]
        )
        if is_warranty_item and cint(days):
            return cint(days)
    return 0


def get_product_item_codes(product_id=None, product=None):
    """Items the Issue's product can be: the Product ID's (serial no) item, else the Item named as the Product."""
    serial_item = product_id and frappe.db.get_value("Serial No", product_id.strip(), "item_code")
    if serial_item:
        return [serial_item]
    if not product:
        return []
    return frappe.get_all(
        "Item", or_filters={"name": product.strip(), "item_name": product.strip()}, pluck="name"
    )


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def invoice_query(doctype, txt, searchfield, start, page_len, filters):
    """Invoice ID picker of the Issue: the customer's submitted Sales Invoices that sold the Issue's product."""
    filters = frappe._dict(filters or {})
    conditions = [["docstatus", "=", 1]]
    if filters.get("customer"):
        conditions.append(["customer", "=", filters.customer])
    item_codes = get_product_item_codes(filters.get("product_id"), filters.get("product"))
    if item_codes:
        conditions.append(["Sales Invoice Item", "item_code", "in", item_codes])
    if txt:
        conditions.append(["name", "like", f"%{txt}%"])
    return frappe.get_list(
        "Sales Invoice",
        filters=conditions,
        fields=["name", "customer", "posting_date"],
        order_by="posting_date desc, name desc",
        limit_start=start,
        limit_page_length=page_len,
        distinct=True,
        as_list=True,
    )


@frappe.whitelist()
def get_quality_check_parameters(template: str) -> list[dict]:
    """Rows for the Issue's Quality Check table from a Quality Inspection Template."""
    rows = []
    for param in frappe.get_all(
        "Item Quality Inspection Parameter",
        filters={"parent": template, "parenttype": "Quality Inspection Template"},
        fields=["specification", "value", "numeric", "min_value", "max_value", "formula_based_criteria", "acceptance_formula"],
        order_by="idx",
    ):
        if param.formula_based_criteria:
            criteria = param.acceptance_formula
        elif param.numeric:
            criteria = f"{param.min_value} - {param.max_value}"
        else:
            criteria = param.value
        rows.append({"specification": param.specification, "acceptance_criteria": criteria, "passed": 0})
    return rows


def set_quality_checks(doc, method=None):
    """doc_events hook: Issue -> validate: the parameters follow the chosen Quality Check Template."""
    template = doc.get("custom_quality_check_template")
    if not template:
        doc.set("custom_quality_checks", [])
        return
    # keep the Passed ticks unless the template was changed on a saved Issue (the form refills it itself)
    if doc.get("custom_quality_checks") and (doc.is_new() or not doc.has_value_changed("custom_quality_check_template")):
        return
    doc.set("custom_quality_checks", get_quality_check_parameters(template))


def validate_issue_warranty(doc, method=None):
    """doc_events hook: Issue -> validate (SUP-08)

    Supplier Warranty Expiry Date of the Product ID (serial no): its Purchase Receipt's date plus the
    item's supplier warranty days. Status as on the Issue's opening date; a potential financial loss
    when Avera's warranty still covers the product but the supplier's does not.
    """
    applicable, supplier_expiry = get_supplier_warranty_expiry(doc)
    doc.custom_supplier_warranty_expiry_date = supplier_expiry
    doc.custom_potential_financial_loss = 0

    if not applicable:
        doc.custom_supplier_warranty_status = "Not Applicable"
        return
    if not supplier_expiry:
        doc.custom_supplier_warranty_status = "Not Checked"
        return

    issue_date = getdate(doc.opening_date or today())
    supplier_valid = getdate(supplier_expiry) >= issue_date
    doc.custom_supplier_warranty_status = "Valid" if supplier_valid else "Expired"

    avera_expiry = doc.get("custom_avera_warranty_expiry_date")
    if avera_expiry and getdate(avera_expiry) >= issue_date and not supplier_valid:
        doc.custom_potential_financial_loss = 1


def get_supplier_warranty_expiry(doc):
    """(applicable, expiry date) of the supplier warranty for the Issue's Product ID; no expiry when
    the serial no or the Purchase Receipt / Invoice it came in on is not known."""
    from avera.support.warranty_claim import _get_purchase_voucher

    serial = doc.get("custom_product_id") and frappe.db.get_value(
        "Serial No", doc.custom_product_id.strip(), ["name", "item_code", "reference_doctype", "reference_name"],
        as_dict=True,
    )
    if not serial:
        return True, None

    # the Serial No's source document is set only when the receipt created it (not for a serial no
    # entered beforehand), so take the purchase that brought it into stock
    purchase = _get_purchase_voucher(frappe._dict(item_code=serial.item_code, serial_no=serial.name))
    if not purchase and serial.reference_doctype in ("Purchase Receipt", "Purchase Invoice"):
        purchase = (serial.reference_doctype, serial.reference_name)
    if not purchase:
        return True, None

    is_warranty_item, days = frappe.get_cached_value(
        "Item", serial.item_code, [SUPPLIER_WARRANTY_ITEM_FIELD, SUPPLIER_WARRANTY_DAYS_FIELD]
    )
    if not is_warranty_item or not cint(days):
        return False, None

    received_on = frappe.db.get_value(purchase[0], purchase[1], "posting_date")
    return True, getdate(add_days(received_on, cint(days)))
