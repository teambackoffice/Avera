const AVERA_WC = "avera.support.warranty_claim";

frappe.ui.form.on("Warranty Claim", {
    setup(frm) {
        ["custom_damaged_warehouse", "custom_store_warehouse"].forEach((field) =>
            frm.set_query(field, () => ({ filters: { company: frm.doc.company, is_group: 0 } }))
        );
    },

    onload(frm) {
        if (frm.is_new()) avera_wc_set_default_warehouses(frm);
    },

    company(frm) {
        if (frm.is_new()) avera_wc_set_default_warehouses(frm);
    },

    after_save(frm) {
        // asked from refresh: a new claim's first save changes the route, which closes any open dialog
        frm.avera_wc_saved = true;
    },

    refresh(frm) {
        if (frm.is_new()) return;
        frm.dashboard.clear_headline();
        avera_wc_get_qc_result(frm).then((qc) => avera_wc_add_actions(frm, qc));
        avera_wc_ask_replacement(frm);
    },
});

function avera_wc_ask_replacement(frm) {
    // only after a save: asked from the refresh that follows it, as a new claim's first save changes the
    // route, which closes any open dialog
    const doc = frm.doc;
    if (!frm.avera_wc_saved) return;
    frm.avera_wc_saved = false;
    if (!["Open", "Work In Progress"].includes(doc.status) || doc.warranty_amc_status !== "Under Warranty") return;

    const answer = (replace) => {
        dialog.hide();
        if (replace) avera_wc_call(frm, "replace_product", {});
    };
    const dialog = new frappe.ui.Dialog({
        title: __("Replace Product"),
        primary_action_label: __("Yes"),
        primary_action: () => answer(true),
        secondary_action_label: __("No"),
        secondary_action: () => answer(false),
    });
    dialog.$body.append(
        `<p>${__("Move the defective item to {0}? A replacement Delivery Note for the same item is then created from {1}.", [
            `<b>${doc.custom_damaged_warehouse || __("the damaged warehouse")}</b>`,
            `<b>${doc.custom_store_warehouse || __("the store")}</b>`,
        ])}</p>`
    );
    // after the current route has finished rendering, so its dialog cleanup does not close this one
    setTimeout(() => {
        const route = frappe.get_route();
        if (route[0] === "Form" && route[2] === doc.name) dialog.show();
    }, 300);
}

function avera_wc_set_default_warehouses(frm) {
    if (!frm.doc.company) return;
    frappe.xcall(`${AVERA_WC}.get_default_warehouses`, { company: frm.doc.company }).then((defaults) => {
        Object.entries(defaults).forEach(([field, warehouse]) => {
            if (!frm.doc[field] && warehouse) frm.set_value(field, warehouse);
        });
    });
}

function avera_wc_get_qc_result(frm) {
    if (!frm.doc.custom_quality_inspection) return Promise.resolve(null);
    return frappe.db
        .get_value("Quality Inspection", frm.doc.custom_quality_inspection, ["docstatus", "status", "workflow_state"])
        .then(({ message: qi }) => {
            if (!qi) return null;
            if (qi.workflow_state === "Rejected" || (qi.docstatus === 1 && qi.status === "Rejected")) return "Rejected";
            return qi.docstatus === 1 ? "Accepted" : "Pending";
        });
}

function avera_wc_link(doctype, name) {
    return `<a href="/app/${frappe.router.slug(doctype)}/${encodeURIComponent(name)}">${name}</a>`;
}

function avera_wc_call(frm, method, args, open_doctype) {
    return frappe
        .call({ method: `${AVERA_WC}.${method}`, args: { warranty_claim: frm.doc.name, ...args }, freeze: true })
        .then((r) => {
            frm.reload_doc();
            if (open_doctype && r.message) frappe.set_route("Form", open_doctype, r.message);
        });
}

function avera_wc_add_actions(frm, qc) {
    const doc = frm.doc;
    const status = doc.status;

    if (["Open", "Work In Progress"].includes(status)) {
        if (doc.warranty_amc_status === "Under Warranty") {
            frm.dashboard.set_headline_alert(
                __("Save the claim to move the defective item to the damaged warehouse and issue the replacement."),
                "blue"
            );
        } else {
            frm.dashboard.set_headline_alert(
                doc.serial_no
                    ? __("This product is not under warranty (expiry {0}).", [frappe.datetime.str_to_user(doc.warranty_expiry_date) || __("unknown")])
                    : __("Set the Serial No to check the warranty."),
                "orange"
            );
        }
        avera_wc_add_reject_button(frm);
    }

    if (status === "Inspecting") {
        // claims replaced without a Quality Inspection only wait for their draft Delivery Note (below)
        if (doc.custom_quality_inspection && qc === "Accepted") {
            frm.dashboard.set_headline_alert(__("QC approved. Issue the replacement item."), "green");
            frm.add_custom_button(__("Issue Replacement"), () => avera_wc_replacement_dialog(frm)).addClass("btn-primary");
        } else if (doc.custom_quality_inspection) {
            frm.dashboard.set_headline_alert(
                __("Waiting for QC approval of {0}.", [avera_wc_link("Quality Inspection", doc.custom_quality_inspection)]),
                "blue"
            );
            avera_wc_add_reject_button(frm);
        }
        if (doc.custom_delivery_note) {
            frm.dashboard.set_headline_alert(
                __("Replacement Delivery Note {0} is a draft. Submit it to issue the replacement.", [
                    avera_wc_link("Delivery Note", doc.custom_delivery_note),
                ]),
                "orange"
            );
        }
    }

    if (["Replacement Issued", "Closed"].includes(status) && !doc.custom_debit_note) {
        if (doc.custom_supplier_warranty_status === "Valid") {
            frm.add_custom_button(__("Supplier Debit Note"), () =>
                avera_wc_call(frm, "make_supplier_debit_note", {}, "Purchase Invoice")
            );
        } else if (status === "Replacement Issued") {
            frm.dashboard.set_headline_alert(
                doc.custom_supplier_warranty_status === "Expired"
                    ? __("Supplier warranty expired on {0}: no supplier claim.", [frappe.datetime.str_to_user(doc.custom_supplier_warranty_expiry_date)])
                    : __("No supplier warranty found for this product."),
                "orange"
            );
        }
    }

    if (status === "Replacement Issued") {
        frm.add_custom_button(__("Close Claim"), () => {
            frm.set_value("status", "Closed");
            frm.save();
        });
    }
}

function avera_wc_add_reject_button(frm) {
    frm.add_custom_button(__("Reject Claim"), () => {
        frappe.prompt(
            { fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1 },
            ({ reason }) => avera_wc_call(frm, "reject_claim", { reason }),
            __("Reject Warranty Claim"),
            __("Reject")
        );
    });
}

function avera_wc_replacement_dialog(frm) {
    frappe.db.get_value("Item", frm.doc.item_code, ["has_serial_no", "has_batch_no"]).then(({ message: item }) => {
        const dialog = new frappe.ui.Dialog({
            title: __("Issue Replacement"),
            fields: [
                {
                    fieldname: "warehouse",
                    fieldtype: "Link",
                    options: "Warehouse",
                    label: __("From Warehouse"),
                    reqd: 1,
                    default: frm.doc.custom_store_warehouse,
                    get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
                },
                {
                    fieldname: "serial_no",
                    fieldtype: "Link",
                    options: "Serial No",
                    label: __("Replacement Serial No"),
                    reqd: item.has_serial_no,
                    hidden: !item.has_serial_no,
                    get_query: () => ({
                        filters: { item_code: frm.doc.item_code, warehouse: dialog.get_value("warehouse"), status: "Active" },
                    }),
                },
                {
                    fieldname: "batch_no",
                    fieldtype: "Link",
                    options: "Batch",
                    label: __("Replacement Batch No"),
                    reqd: item.has_batch_no && !item.has_serial_no,
                    hidden: !item.has_batch_no || item.has_serial_no,
                    get_query: () => ({ filters: { item: frm.doc.item_code, disabled: 0 } }),
                },
            ],
            primary_action_label: __("Issue Replacement"),
            primary_action(values) {
                dialog.hide();
                avera_wc_call(frm, "issue_replacement", values);
            },
        });
        dialog.show();
    });
}
