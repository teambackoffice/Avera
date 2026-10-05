import frappe
from frappe.utils import cint

# Matched by warehouse name within the document's company, so it works whatever the company abbreviation is
SALES_RETURN_WAREHOUSE_NAME = "Sales Return Warehouse"


def set_sales_return_warehouse(doc, method=None):
    """Receive stock on new Delivery Note / Sales Invoice returns into the company's Sales Return Warehouse."""
    if not cint(doc.get("is_return")) or not doc.is_new():
        return

    warehouse = get_sales_return_warehouse(doc.company)
    if not warehouse:
        return

    doc.set_warehouse = warehouse
    for item in doc.get("items"):
        item.warehouse = warehouse


def get_sales_return_warehouse(company):
    return frappe.db.get_value(
        "Warehouse",
        {"company": company, "warehouse_name": SALES_RETURN_WAREHOUSE_NAME, "is_group": 0, "disabled": 0},
        "name",
    )
