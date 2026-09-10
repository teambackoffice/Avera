import frappe
from frappe import _


def execute(filters=None):
    filters = filters or {}

    columns = [
        {
            "label": _("Item Code"),
            "fieldname": "item_code",
            "fieldtype": "Link",
            "options": "Item",
            "width": 120,
        },
        {
            "label": _("Item Name"),
            "fieldname": "item_name",
            "fieldtype": "Data",
            "width": 150,
        },
        {
            "label": _("Batch No"),
            "fieldname": "batch_no",
            "fieldtype": "Data",
            "width": 120,
        },
        {
            "label": _("Serial No"),
            "fieldname": "serial_no",
            "fieldtype": "Link",
            "options": "Serial No",
            "width": 120,
        },
        # {
        #     "label": _("Customer"),
        #     "fieldname": "customer",
        #     "fieldtype": "Link",
        #     "options": "Customer",
        #     "width": 150,
        # },
        {
            "label": _("Supplier Warranty Expiry"),
            "fieldname": "batch_expiry_date",
            "fieldtype": "Date",
            "width": 150,
        },
        {
            "label": _("Avera Warranty Expiry"),
            "fieldname": "warranty_expiry_date",
            "fieldtype": "Date",
            "width": 150,
        },
        {
            "label": _("Warranty Status"),
            "fieldname": "warranty_status",
            "fieldtype": "Data",
            "width": 190,
        },
        {
            "label": _("Potential Loss"),
            "fieldname": "potential_loss",
            "fieldtype": "Data",
            "width": 120,
        },
    ]

    conditions = []
    values = {}

    if filters.get("company"):
        conditions.append("w.company = %(company)s")
        values["company"] = filters["company"]

    if filters.get("customer"):
        conditions.append("w.customer = %(customer)s")
        values["customer"] = filters["customer"]

    if filters.get("item_code"):
        conditions.append("w.item_code = %(item_code)s")
        values["item_code"] = filters["item_code"]

    if filters.get("batch_no"):
        conditions.append("w.batch_no = %(batch_no)s")
        values["batch_no"] = filters["batch_no"]

    if filters.get("serial_no"):
        conditions.append("w.serial_no = %(serial_no)s")
        values["serial_no"] = filters["serial_no"]

    where_clause = ""

    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    warranties = frappe.db.sql(
        f"""
        SELECT
            w.item_code,
            w.item_name,
            w.batch_no,
            w.serial_no,
            w.customer,
            w.batch_expiry_date,
            w.warranty_expiry_date
        FROM `tabWarranty` w
        {where_clause}
        ORDER BY w.item_code, w.batch_no, w.serial_no
        """,
        values,
        as_dict=True,
    )

    today = frappe.utils.getdate()
    data = []

    for warranty in warranties:

        supplier_expiry = (
            frappe.utils.getdate(warranty.batch_expiry_date)
            if warranty.batch_expiry_date
            else None
        )

        avera_expiry = (
            frappe.utils.getdate(warranty.warranty_expiry_date)
            if warranty.warranty_expiry_date
            else None
        )

        supplier_active = (
            supplier_expiry is not None
            and today <= supplier_expiry
        )

        avera_active = (
            avera_expiry is not None
            and today <= avera_expiry
        )

        if avera_active and supplier_active:
            status = "Under Warranty"
            potential_loss = "No"

        elif avera_active and not supplier_active:
            status = "Supplier Warranty Expired"
            potential_loss = "Yes"

        else:
            status = "Warranty Expired"
            potential_loss = "No"

        data.append({
            "item_code": warranty.item_code,
            "item_name": warranty.item_name,
            "batch_no": warranty.batch_no,
            "serial_no": warranty.serial_no,
            "customer": warranty.customer,
            "batch_expiry_date": supplier_expiry,
            "warranty_expiry_date": avera_expiry,
            "warranty_status": status,
            "potential_loss": potential_loss,
        })

    if filters.get("warranty_status"):
        data = [
            row
            for row in data
            if row["warranty_status"] == filters["warranty_status"]
        ]

    return columns, data