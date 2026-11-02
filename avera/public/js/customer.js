const avera_delivery_fields = {
    custom_address_line1: "custom_delivery_address_line1",
    custom_address_line2: "custom_delivery_address_line2",
    custom_city: "custom_delivery_city",
    custom_country: "custom_delivery_country",
};

// "Delivery Address same as Customer Address" keeps the Delivery Address in step with the Customer Address
function avera_copy_delivery_address(frm) {
    if (!frm.doc.custom_delivery_same_as_customer) return;
    Object.entries(avera_delivery_fields).forEach(([source, target]) => {
        frm.set_value(target, frm.doc[source] || "");
    });
}

frappe.ui.form.on("Customer", {
    custom_delivery_same_as_customer: avera_copy_delivery_address,
    ...Object.fromEntries(Object.keys(avera_delivery_fields).map((field) => [field, avera_copy_delivery_address])),
});
