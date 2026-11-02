frappe.provide("avera.quotation");

// Mark the customer's response; a rejection needs its reason
avera.quotation.set_customer_response = function (names, response, callback) {
    const call = (reason) =>
        frappe
            .xcall("avera.api.quotation_status.set_customer_response", { names, response, reason })
            .then((result) => callback && callback(result));

    if (response !== "Rejected") return call();
    frappe.prompt(
        { fieldname: "reason", fieldtype: "Small Text", label: __("Rejection Reason"), reqd: 1 },
        ({ reason }) => call(reason),
        __("Quotation Rejected"),
        __("Save")
    );
};
