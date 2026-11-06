import frappe
from frappe.utils import add_days, get_link_to_form


def _get_serial_nos(item):
    """Serial Nos of a receipt / delivery row: typed in the row, or (v16) in its Serial and Batch Bundle."""
    if item.get("serial_no"):
        return [serial.strip() for serial in item.serial_no.split("\n") if serial.strip()]
    # on submit ERPNext creates the bundle in the database only, not on the row passed to the hooks
    bundle = item.get("serial_and_batch_bundle") or (
        item.name and frappe.db.get_value(item.doctype, item.name, "serial_and_batch_bundle")
    )
    if bundle:
        from erpnext.stock.serial_batch_bundle import get_serial_nos

        return get_serial_nos(bundle)
    return []


def _get_billed_invoice(invoice_doctype, invoice):
    """The invoice a Delivery Note / Purchase Receipt row was made from, unless cancelled; an invoice
    made later is set by link_warranty_to_invoice."""
    if invoice and frappe.db.get_value(invoice_doctype, invoice, ["docstatus", "is_return"]) in ((0, 0), (1, 0)):
        return invoice


def _create_warranty(source_doctype, source, item, period_days, serial_no=None):
    if not period_days:
        frappe.throw(
            f"Item {item.item_code} is flagged as a warranty item but has no "
            f"Warranty Period (Days) set. Please set it on the Item before submitting."
        )

    try:
        period_days = int(period_days)
    except (ValueError, TypeError):
        frappe.throw(
            f"Warranty Period (Days) for item {item.item_code} must be a whole number. "
            f"Got: {period_days!r}"
        )

    warranty = frappe.new_doc("Warranty")
    warranty.status = "Open"
    warranty.issue_date = source.posting_date
    warranty.company = source.company

    warranty.item_code = item.item_code
    warranty.item_name = item.item_name

    # Batch
    if item.batch_no:
        warranty.batch_no = item.batch_no

        batch_expiry = frappe.db.get_value(
            "Batch",
            item.batch_no,
            "expiry_date"
        )

        if batch_expiry:
            warranty.batch_expiry_date = batch_expiry

    # Serial No
    # One Warranty record must contain only ONE Serial No.
    if serial_no:
        warranty.serial_no = serial_no

    warranty.warranty_period_days = period_days
    warranty.warranty_expiry_date = add_days(
        source.posting_date,
        period_days
    )
    warranty.warranty__amc_status = "Under Warranty"

    if source_doctype == "Delivery Note":
        warranty.customer = source.customer
        warranty.customer_name = source.customer_name
        warranty.custom_delivery_note = source.name
        warranty.custom_sales_order = item.get("against_sales_order")
        warranty.custom_sales_invoice = _get_billed_invoice("Sales Invoice", item.get("against_sales_invoice"))
    else:
        warranty.custom_purchase_receipt = source.name
        warranty.custom_purchase_order = item.get("purchase_order")
        warranty.custom_purchase_invoice = _get_billed_invoice("Purchase Invoice", item.get("purchase_invoice"))
        warranty.supplier = source.supplier

    warranty.description = (
        f"Auto-created from {source_doctype}: {source.name}"
    )

    warranty.insert(ignore_permissions=True)

    return warranty.name


@frappe.whitelist()
def make_warranty(source_doctype, source_name):
    """Legacy manual entry point. Kept for backward compatibility."""

    if source_doctype not in ("Purchase Receipt", "Delivery Note"):
        frappe.throw(
            "Warranty can only be created from Purchase Receipt or Delivery Note."
        )

    source = frappe.get_doc(source_doctype, source_name)

    if not source.items:
        frappe.throw(
            f"No items found in {source_doctype} {source_name}."
        )

    item = source.items[0]

    item_doc = frappe.get_cached_doc(
        "Item",
        item.item_code
    )

    if source_doctype == "Delivery Note":
        period = item_doc.get(
            "custom_warranty_period_purchase_days"
        )
    else:
        period = item_doc.get(
            "custom_warranty_period_sales_days"
        )

    # Handle multiple serial numbers
    serials = _get_serial_nos(item)

    if serials:
        warranty_names = []

        for serial in serials:
            warranty_names.append(
                _create_warranty(
                    source_doctype,
                    source,
                    item,
                    period,
                    serial_no=serial
                )
            )

        return warranty_names

    # No serial number
    return _create_warranty(
        source_doctype,
        source,
        item,
        period
    )


def create_warranty_from_delivery_note(doc, method=None):
    """doc_events hook: Delivery Note -> on_submit"""

    for item in doc.items:
        item_doc = frappe.get_cached_doc(
            "Item",
            item.item_code
        )

        if not item_doc.get("custom_is_warranty_item_sales"):
            continue

        period = item_doc.get(
            "custom_warranty_period_purchase_days"
        )

        # Delivery Note can contain multiple serial numbers
        serials = _get_serial_nos(item)

        if serials:
            # Create one Warranty per Serial No
            for serial in serials:
                _create_warranty(
                    "Delivery Note",
                    doc,
                    item,
                    period,
                    serial_no=serial
                )
        else:
            # Non-serialized warranty item
            _create_warranty(
                "Delivery Note",
                doc,
                item,
                period
            )


def create_warranty_from_purchase_receipt(doc, method=None):
    """doc_events hook: Purchase Receipt -> on_submit"""

    for item in doc.items:
        item_doc = frappe.get_cached_doc(
            "Item",
            item.item_code
        )

        if not item_doc.get("custom_is_warranty_item_purchase"):
            continue

        period = item_doc.get(
            "custom_warranty_period_sales_days"
        )

        serials = _get_serial_nos(item)

        if serials:
            for serial in serials:
                _create_warranty(
                    "Purchase Receipt",
                    doc,
                    item,
                    period,
                    serial_no=serial
                )
        else:
            _create_warranty(
                "Purchase Receipt",
                doc,
                item,
                period
            )


def validate_warranty_submitted_for_sales_invoice(doc, method=None):
    """doc_events hook: Sales Invoice -> before_submit"""

    dn_names = {
        row.delivery_note
        for row in doc.items
        if row.get("delivery_note")
    }

    draft_warranties = []

    for dn in dn_names:
        draft_warranties += frappe.get_all(
            "Warranty",
            filters={
                "custom_delivery_note": dn,
                "docstatus": 0
            },
            pluck="name",
        )

    if draft_warranties:
        links = [
            get_link_to_form("Warranty", name)
            for name in draft_warranties
        ]

        frappe.throw(
            "Please submit the following Warranty record(s) before "
            "submitting this Sales Invoice: {0}".format(
                ", ".join(links)
            )
        )


def validate_warranty_submitted_for_purchase_invoice(doc, method=None):
    """doc_events hook: Purchase Invoice -> before_submit"""

    if doc.get("is_return"):
        # a Debit Note returns goods, it does not start a new supplier warranty
        return

    pr_names = {
        row.purchase_receipt
        for row in doc.items
        if row.get("purchase_receipt")
    }

    draft_warranties = []

    for pr in pr_names:
        draft_warranties += frappe.get_all(
            "Warranty",
            filters={
                "custom_purchase_receipt": pr,
                "docstatus": 0
            },
            pluck="name",
        )

    if draft_warranties:
        links = [
            get_link_to_form("Warranty", name)
            for name in draft_warranties
        ]

        frappe.throw(
            "Please submit the following Warranty record(s) before "
            "submitting this Purchase Invoice: {0}".format(
                ", ".join(links)
            )
        )


# Invoice -> (receipt link on its item rows, Warranty field holding that receipt, Warranty field for the invoice)
INVOICE_WARRANTY_LINKS = {
    "Sales Invoice": ("delivery_note", "custom_delivery_note", "custom_sales_invoice"),
    "Purchase Invoice": ("purchase_receipt", "custom_purchase_receipt", "custom_purchase_invoice"),
}


def backfill_warranty_invoices():
    """Set the invoice on Warranty records whose Delivery Note / Purchase Receipt was billed before the
    invoice link existed, or was made from the invoice."""
    for invoice_doctype, (receipt_field, warranty_receipt_field, warranty_invoice_field) in INVOICE_WARRANTY_LINKS.items():
        receipt_doctype = "Delivery Note" if invoice_doctype == "Sales Invoice" else "Purchase Receipt"
        made_from_invoice_field = "against_sales_invoice" if invoice_doctype == "Sales Invoice" else "purchase_invoice"
        for warranty in frappe.get_all(
            "Warranty",
            filters={warranty_receipt_field: ["is", "set"], warranty_invoice_field: ["is", "not set"], "docstatus": ["<", 2]},
            fields=["name", warranty_receipt_field, "item_code"],
        ):
            receipt = warranty.get(warranty_receipt_field)
            invoices = frappe.get_all(
                f"{receipt_doctype} Item",
                filters={"parent": receipt, "item_code": warranty.item_code, made_from_invoice_field: ["is", "set"]},
                pluck=made_from_invoice_field,
            ) + frappe.get_all(
                f"{invoice_doctype} Item",
                filters={receipt_field: receipt, "item_code": warranty.item_code, "docstatus": ["<", 2]},
                pluck="parent",
            )
            invoice = next((i for i in invoices if _get_billed_invoice(invoice_doctype, i)), None)
            if invoice:
                frappe.db.set_value("Warranty", warranty.name, warranty_invoice_field, invoice, update_modified=False)


def link_warranty_to_invoice(doc, method=None):
    """doc_events hook: Sales / Purchase Invoice -> on_update, on_submit, on_cancel, on_trash

    Sets the invoice, from its first save, on the Warranty records created from the Delivery Note /
    Purchase Receipt it bills, and clears it again when the invoice is cancelled or deleted.
    """
    if doc.get("is_return"):
        return

    receipt_field, warranty_receipt_field, warranty_invoice_field = INVOICE_WARRANTY_LINKS[doc.doctype]

    # re-linked on every save, so rows removed from a draft invoice no longer point to it
    frappe.db.set_value(
        "Warranty", {warranty_invoice_field: doc.name}, warranty_invoice_field, None,
        update_modified=False,
    )
    if method in ("on_cancel", "on_trash"):
        return

    for item in doc.items:
        if not item.get(receipt_field):
            continue

        filters = {
            warranty_receipt_field: item.get(receipt_field),
            "item_code": item.item_code,
            "docstatus": ["<", 2],
            warranty_invoice_field: ["is", "not set"],
        }
        serials = _get_serial_nos(item)
        if serials:
            filters["serial_no"] = ["in", serials]

        for warranty in frappe.get_all("Warranty", filters=filters, pluck="name"):
            frappe.db.set_value(
                "Warranty", warranty, warranty_invoice_field, doc.name, update_modified=False
            )
