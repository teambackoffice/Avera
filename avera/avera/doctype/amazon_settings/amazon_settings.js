frappe.ui.form.on("Amazon Settings", {
	refresh(frm) {
		if (!frm.doc.lwa_client_id) return;

		frm.add_custom_button(__("Test Connection"), () => {
			frappe.call({
				method: "avera.marketplace.amazon.test_connection",
				freeze: true,
				callback: (r) => {
					frappe.msgprint({
						title: __("Connected to Amazon"),
						message: `<pre>${frappe.utils.escape_html(JSON.stringify(r.message, null, 2))}</pre>`,
						indicator: "green",
					});
				},
			});
		});

		if (frm.doc.fba_warehouse) {
			frm.add_custom_button(__("Compare FBA Stock"), () => show_fba_stock());
		}

		if (!frm.doc.enabled) return;

		const enqueue = (what, message) =>
			frappe.call({
				method: "avera.marketplace.amazon.enqueue_sync",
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

function show_fba_stock() {
	frappe.call({
		method: "avera.marketplace.amazon.get_fba_stock",
		freeze: true,
		freeze_message: __("Reading FBA stock from Amazon..."),
		callback: ({ message }) => {
			const esc = frappe.utils.escape_html;
			const fmt = (value) => (value === null || value === undefined ? "-" : value);
			const rows = message.rows
				.map((row) => {
					const off = row.difference ? "text-danger" : "";
					return `<tr>
						<td>${esc(row.sku || "")}</td>
						<td>${row.item_code ? esc(row.item_code) : `<span class="text-danger">${__("Not linked")}</span>`}</td>
						<td class="text-right">${fmt(row.amazon_fulfillable)}</td>
						<td class="text-right">${fmt(row.erpnext_qty)}</td>
						<td class="text-right ${off}">${fmt(row.difference)}</td>
					</tr>`;
				})
				.join("");
			frappe.msgprint({
				title: __("FBA Stock: Amazon vs {0}", [esc(message.warehouse)]),
				wide: true,
				message: message.rows.length
					? `<p class="text-muted">${__(
							"Amazon fulfillable qty compared with ERPNext. Nothing is changed; correct differences with a Stock Reconciliation."
					  )}</p>
					<table class="table table-bordered">
						<thead><tr><th>${__("Seller SKU")}</th><th>${__("Item")}</th>
						<th class="text-right">${__("Amazon")}</th><th class="text-right">${__("ERPNext")}</th>
						<th class="text-right">${__("Difference")}</th></tr></thead>
						<tbody>${rows}</tbody>
					</table>`
					: __("Amazon has no FBA stock for this marketplace."),
			});
		},
	});
}
