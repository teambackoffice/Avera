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

		if (
			frm.doc.marketplace === "Amazon" &&
			frm.doc.marketplace_warehouse === "MFN" &&
			frm.doc.payment_confirmed &&
			!frm.doc.shipment_confirmed_on &&
			!["Cancelled", "Error"].includes(frm.doc.status)
		) {
			frm.add_custom_button(__("Confirm Shipment"), () => confirm_shipment(frm)).addClass(
				"btn-primary"
			);
		}
	},
});

function confirm_shipment(frm) {
	const dialog = new frappe.ui.Dialog({
		title: __("Confirm Shipment to Amazon"),
		fields: [
			{
				fieldname: "carrier_code",
				fieldtype: "Data",
				label: __("Carrier Code"),
				reqd: 1,
				description: __(
					"Amazon's carrier code, e.g. Aramex, DHL, FedEx, UPS. Use Other for any carrier not on Amazon's list."
				),
			},
			{
				fieldname: "carrier_name",
				fieldtype: "Data",
				label: __("Carrier Name"),
				depends_on: "eval:doc.carrier_code == 'Other'",
				mandatory_depends_on: "eval:doc.carrier_code == 'Other'",
			},
			{
				fieldname: "tracking_number",
				fieldtype: "Data",
				label: __("Tracking Number"),
				reqd: 1,
			},
		],
		primary_action_label: __("Confirm"),
		primary_action(values) {
			frappe.call({
				method: "avera.marketplace.amazon.confirm_shipment",
				args: { name: frm.doc.name, ...values },
				freeze: true,
				callback: () => {
					dialog.hide();
					frappe.show_alert({ message: __("Shipment confirmed on Amazon"), indicator: "green" });
					frm.reload_doc();
				},
			});
		},
	});
	dialog.show();
}
