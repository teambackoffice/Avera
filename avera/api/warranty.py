import frappe


@frappe.whitelist()
def make_warranty(source_doctype, source_name):
    if source_doctype not in ("Purchase Receipt", "Delivery Note"):
        frappe.throw(
            "Warranty can only be created from Purchase Receipt or Delivery Note."
        )

    source = frappe.get_doc(source_doctype, source_name)

    if not source.items:
        frappe.throw(f"No items found in {source_doctype} {source_name}.")

    # Create Warranty for the first item
    item = source.items[0]

    warranty = frappe.new_doc("Warranty")

    warranty.issue_date = source.posting_date
    warranty.company = source.company

    warranty.item_code = item.item_code
    warranty.item_name = item.item_name

    if item.batch_no:
        warranty.batch_no = item.batch_no

        batch_expiry = frappe.db.get_value(
            "Batch",
            item.batch_no,
            "expiry_date"
        )

        if batch_expiry:
            warranty.batch_expiry_date = batch_expiry

    if item.serial_no:
        warranty.serial_no = item.serial_no

    warranty.description = (
        f"Created from {source_doctype}: {source.name}"
    )

    warranty.insert(ignore_permissions=True)

    return warranty.name
