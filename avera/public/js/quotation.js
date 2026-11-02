frappe.ui.form.on("Quotation", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1 || ["Ordered", "Partially Ordered", "Lost"].includes(frm.doc.status)) return;

        // the customer's answer to the sent Quotation (avera.api.quotation_status.set_customer_response)
        ["Accepted", "Rejected"].forEach((response) => {
            if (frm.doc.custom_customer_response === response) return;
            frm.add_custom_button(
                __(response),
                () =>
                    frappe.require("/assets/avera/js/quotation_response.js", () =>
                        avera.quotation.set_customer_response([frm.doc.name], response, () => frm.reload_doc())
                    ),
                __("Customer Response")
            );
        });

        if (frm.doc.custom_customer_response === "Accepted") {
            // a new Customer for a Lead / Prospect; the existing one when there already is a Customer
            frm.add_custom_button(__("Customer"), () => open_customer(frm), __("Create"));
        }
    },
});

function open_customer(frm) {
    const { quotation_to, party_name } = frm.doc;
    const existing =
        quotation_to === "Customer"
            ? Promise.resolve(party_name)
            : frappe.db
                  .get_value("Customer", quotation_to === "Lead" ? { lead_name: party_name } : { prospect_name: party_name }, "name")
                  .then(({ message }) => message && message.name);

    existing.then((customer) => {
        if (customer) {
            frappe.show_alert({ message: __("Customer {0} already exists", [customer]), indicator: "blue" });
            frappe.set_route("Form", "Customer", customer);
            return;
        }
        frappe.model.open_mapped_doc({ method: "avera.api.quotation_status.make_customer", frm });
    });
}
