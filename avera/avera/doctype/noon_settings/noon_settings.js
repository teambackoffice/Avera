frappe.ui.form.on("Noon Settings", {
	refresh(frm) {
		if (!frm.doc.credentials_file) return;

		frm.add_custom_button(__("Test Connection"), () => {
			frappe.call({
				method: "avera.marketplace.noon.test_connection",
				freeze: true,
				callback: (r) => {
					frappe.msgprint({
						title: __("Connected to Noon"),
						message: `<pre>${frappe.utils.escape_html(JSON.stringify(r.message, null, 2))}</pre>`,
						indicator: "green",
					});
				},
			});
		});

		if (!frm.doc.enabled) return;

		const enqueue = (what, message) =>
			frappe.call({
				method: "avera.marketplace.noon.enqueue_sync",
				args: { what },
				callback: () => frappe.show_alert({ message, indicator: "green" }),
			});

		frm.add_custom_button(
			__("Sync Orders Now"),
			() => enqueue("orders", __("Order sync started")),
			__("Sync")
		);
		frm.add_custom_button(
			__("Push All Stock Now"),
			() => enqueue("stock", __("Stock push started")),
			__("Sync")
		);
	},
});
