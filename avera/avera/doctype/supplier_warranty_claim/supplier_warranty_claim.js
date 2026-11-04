const AVERA_SWC = "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim";

frappe.ui.form.on("Supplier Warranty Claim", {
    setup(frm) {
        ["scrap_warehouse", "replacement_warehouse"].forEach((field) =>
            frm.set_query(field, () => ({ filters: { company: frm.doc.company, is_group: 0 } }))
        );
    },

    refresh(frm) {
        frm.dashboard.clear_headline();

        if (frm.doc.docstatus === 0 && frm.doc.supplier) {
            frm.add_custom_button(__("Get Warranty Items"), () => avera_swc_get_items(frm));
        }

        if (frm.doc.docstatus === 1 && frm.doc.status === "Open") {
            frm.add_custom_button(__("Replace"), () => {
                frappe
                    .xcall(`${AVERA_SWC}.make_replacement_stock_entry`, { claim: frm.doc.name }, { freeze: true })
                    .then((name) => frappe.set_route("Form", "Stock Entry", name));
            }).addClass("btn-primary");
            frm.dashboard.set_headline_alert(
                __("Click Replace to receive the replacement items from the supplier."),
                "blue"
            );
        }

        if (frm.doc.docstatus === 0 && frm.doc.supplier && !(frm.doc.items || []).length) {
            frm.dashboard.set_headline_alert(
                __("No items under this supplier's warranty are loaded. Click Get Warranty Items."),
                "orange"
            );
        }
    },

    supplier(frm) {
        if (frm.doc.supplier) avera_swc_get_items(frm);
        else {
            frm.clear_table("items");
            frm.refresh_field("items");
        }
    },

    company(frm) {
        frm.set_value({ scrap_warehouse: "", replacement_warehouse: "" });
        if (frm.doc.supplier) avera_swc_get_items(frm);
    },
});

frappe.ui.form.on("Supplier Warranty Claim Item", {
    scrap(frm, cdt, cdn) {
        const row = locals[cdt][cdn];
        if (!row.scrap) return;
        if (!row.warehouse) {
            frappe.model.set_value(cdt, cdn, "scrap", 0);
            frappe.show_alert({
                message: __("{0} is not in stock, so it cannot be moved to scrap.", [row.serial_no || row.item_code]),
                indicator: "orange",
            });
            return;
        }
        if (!row.selected) frappe.model.set_value(cdt, cdn, "selected", 1);
    },
});

function avera_swc_get_items(frm) {
    if (frm.doc.docstatus !== 0) return;
    frappe
        .xcall(`${AVERA_SWC}.get_warranty_items`, {
            supplier: frm.doc.supplier,
            company: frm.doc.company,
            posting_date: frm.doc.posting_date,
            claim: frm.is_new() ? null : frm.doc.name,
        })
        .then((rows) => {
            frm.clear_table("items");
            rows.forEach((row) => frm.add_child("items", { ...row, selected: 0, scrap: 0 }));
            frm.refresh_field("items");
            frm.refresh();
            if (!rows.length) {
                frappe.msgprint(__("No items under the warranty of Supplier {0}.", [frm.doc.supplier]));
            }
        });
}
