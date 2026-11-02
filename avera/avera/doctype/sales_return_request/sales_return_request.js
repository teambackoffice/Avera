const SRR_METHOD = "avera.avera.doctype.sales_return_request.sales_return_request";

frappe.ui.form.on("Sales Return Request", {
	setup(frm) {
		const submitted = (extra = {}) => () => ({
			filters: { docstatus: 1, ...(frm.doc.customer ? { customer: frm.doc.customer } : {}), ...extra },
		});
		frm.set_query("sales_order", submitted());
		frm.set_query("delivery_note", submitted({ is_return: 0 }));
		frm.set_query("sales_invoice", submitted({ is_return: 0 }));
	},

	refresh(frm) {
		if (frm.doc.docstatus === 0) {
			frm.add_custom_button(
				__("Sales Order"),
				() =>
					frappe.prompt(
						{
							fieldname: "sales_order",
							fieldtype: "Link",
							options: "Sales Order",
							label: __("Sales Order"),
							reqd: 1,
							get_query: () => ({
								filters: {
									docstatus: 1,
									per_delivered: [">", 0],
									...(frm.doc.customer ? { customer: frm.doc.customer } : {}),
								},
							}),
						},
						(values) => fetch_return_details(frm, { sales_order: values.sales_order }),
						__("Get Items From Sales Order"),
						__("Get Items")
					),
				__("Get Items From")
			);
		}

		if (frm.doc.docstatus === 1) {
			if (!frm.doc.sales_return) {
				frm.add_custom_button(__("Sales Return"), () => make_return(frm, "make_sales_return"), __("Create"));
			} else if (frm.doc.sales_invoice && !frm.doc.credit_note) {
				frm.add_custom_button(__("Credit Note"), () => make_return(frm, "make_credit_note"), __("Create"));
			}
		}
	},

	customer(frm) {
		// a different customer: the order, delivery, invoice and items of the previous one no longer apply
		if (frm._fetching_return_details) return;
		frm._fetching_return_details = true;
		Promise.all(["sales_order", "delivery_note", "sales_invoice"].map((field) => frm.set_value(field, null)))
			.then(() => {
				frm.clear_table("items");
				frm.refresh_field("items");
				set_totals(frm);
			})
			.finally(() => {
				frm._fetching_return_details = false;
			});
	},

	sales_order(frm) {
		if (!frm._fetching_return_details && frm.doc.sales_order) {
			fetch_return_details(frm, { sales_order: frm.doc.sales_order });
		}
	},

	delivery_note(frm) {
		if (!frm._fetching_return_details && frm.doc.delivery_note) {
			fetch_return_details(frm, { sales_order: frm.doc.sales_order, delivery_note: frm.doc.delivery_note });
		}
	},
});

frappe.ui.form.on("Sales Return Request Item", {
	qty(frm, cdt, cdn) {
		const row = locals[cdt][cdn];
		frappe.model.set_value(cdt, cdn, "amount", flt(row.qty) * flt(row.rate));
		set_totals(frm);
	},
	items_remove: set_totals,
});

async function fetch_return_details(frm, args) {
	const details = await frappe.xcall(`${SRR_METHOD}.get_return_details`, args);
	frm._fetching_return_details = true;
	try {
		for (const field of ["customer", "company", "sales_order", "delivery_note", "sales_invoice"]) {
			await frm.set_value(field, details[field] || null);
		}
		frm.clear_table("items");
		(details.items || []).forEach((item) =>
			frm.add_child("items", { ...item, amount: flt(item.qty) * flt(item.rate) })
		);
		frm.refresh_field("items");
		set_totals(frm);
		if (!(details.items || []).length) {
			frappe.msgprint(__("Everything on Delivery Note {0} is already returned.", [details.delivery_note]));
		}
	} finally {
		frm._fetching_return_details = false;
	}
}

function set_totals(frm) {
	const items = frm.doc.items || [];
	frm.set_value("total_qty", items.reduce((sum, row) => sum + flt(row.qty), 0));
	frm.set_value("total", items.reduce((sum, row) => sum + flt(row.qty) * flt(row.rate), 0));
}

async function make_return(frm, method) {
	const doc = await frappe.xcall(`${SRR_METHOD}.${method}`, { source_name: frm.doc.name });
	const [synced] = frappe.model.sync(doc);
	frappe.set_route("Form", synced.doctype, synced.name);
}
