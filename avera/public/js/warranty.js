frappe.ui.form.on("Warranty", {
    before_submit(frm) {
        if (frm.doc.batch_expiry_date) {
            frappe.msgprint({
                title: __("Warranty Notice"),
                message: `
                    <div style="color: red; font-weight: bold; font-size: 15px;">
                        Supplier Warranty:
                        <span style="font-weight: normal;">
                            Batch Expiry Date represents the warranty provided by the supplier for this item.
                        </span>

                        <br><br>

                        Customer Warranty:
                        <span style="font-weight: normal;">
                            Warranty Expiry Date represents the warranty period being provided to the customer.
                        </span>
                    </div>
                `,
                indicator: "red"
            });
        }
    }
});
