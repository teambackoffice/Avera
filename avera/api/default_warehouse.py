import frappe

from avera.api.sales_return_warehouse import get_sales_return_warehouse


@frappe.whitelist()
def get_default_warehouses(company):
    """Company-specific default warehouses, resolved without hard-coded names (abbreviations differ per site)."""
    return {
        "source": get_default_source_warehouse(company),
        "rejected": frappe.db.get_value(
            "Warehouse",
            {"company": company, "is_rejected_warehouse": 1, "is_group": 0, "disabled": 0},
            "name",
        ),
        "sales_return": get_sales_return_warehouse(company),
    }


def get_default_source_warehouse(company):
    # Newer ERPNext v16 moved Default Warehouse from Stock Settings to Company
    if frappe.get_meta("Company").has_field("default_warehouse"):
        return frappe.get_cached_value("Company", company, "default_warehouse")

    # Older ERPNext: Stock Settings default warehouse, or the warehouse with the same name in the given company
    default = frappe.db.get_single_value("Stock Settings", "default_warehouse")
    if not default:
        return None

    warehouse = frappe.db.get_value("Warehouse", default, ["company", "warehouse_name"], as_dict=True)
    if not warehouse:
        return None
    if warehouse.company == company:
        return default

    return frappe.db.get_value(
        "Warehouse",
        {"company": company, "warehouse_name": warehouse.warehouse_name, "is_group": 0, "disabled": 0},
        "name",
    )
