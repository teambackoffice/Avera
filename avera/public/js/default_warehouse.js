// Default Source / Accepted and Rejected warehouses per company (resolved on the server, no hard-coded names)
function avera_set_default_warehouses(frm, overwrite) {
    if (!frm.is_new() || !frm.doc.company) return;
    if (cint(frm.doc.is_return)) {
        avera_set_sales_return_warehouse(frm);
        return;
    }

    frappe
        .xcall("avera.api.default_warehouse.get_default_warehouses", { company: frm.doc.company })
        .then((warehouses) => {
            if (warehouses.source && (overwrite || !frm.doc.set_warehouse)) {
                frm.set_value("set_warehouse", warehouses.source);
            }
            if (
                frm.doctype === "Purchase Receipt" &&
                warehouses.rejected &&
                (overwrite || !frm.doc.rejected_warehouse)
            ) {
                frm.set_value("rejected_warehouse", warehouses.rejected);
            }
        });
}

// New Delivery Note / Sales Invoice returns receive stock into the company's Sales Return Warehouse
function avera_set_sales_return_warehouse(frm) {
    if (!["Delivery Note", "Sales Invoice"].includes(frm.doctype)) return;

    frappe
        .xcall("avera.api.default_warehouse.get_default_warehouses", { company: frm.doc.company })
        .then((warehouses) => {
            if (!warehouses.sales_return) return;
            frm.set_value("set_warehouse", warehouses.sales_return);
            (frm.doc.items || []).forEach((row) => {
                frappe.model.set_value(row.doctype, row.name, "warehouse", warehouses.sales_return);
            });
        });
}

["Sales Order", "Delivery Note", "Sales Invoice", "Purchase Receipt"].forEach((doctype) => {
    frappe.ui.form.on(doctype, {
        onload(frm) {
            avera_set_default_warehouses(frm, false);
        },
        company(frm) {
            avera_set_default_warehouses(frm, true);
        },
    });
});

frappe.ui.form.on("Purchase Receipt Item", {
    items_add(frm, cdt, cdn) {
        // ERPNext copies the Accepted Warehouse to new rows; do the same for the Rejected Warehouse
        const row = locals[cdt][cdn];
        if (!row.rejected_warehouse && frm.doc.rejected_warehouse) {
            frappe.model.set_value(cdt, cdn, "rejected_warehouse", frm.doc.rejected_warehouse);
        }
    },
});
