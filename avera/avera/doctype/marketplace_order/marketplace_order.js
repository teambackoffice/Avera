frappe.ui.form.on("Marketplace Order", {
	refresh(frm) {
		if (["Pending", "Order Created", "Invoiced", "Error"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Retry"), () => {
				frappe.call({
					method: "avera.marketplace.orders.retry_order",
					args: { name: frm.doc.name },
					freeze: true,
					callback: () => frm.reload_doc(),
				});
			});
		}
	},
});
