frappe.listview_settings["Marketplace Order"] = {
	get_indicator(doc) {
		const colors = {
			Pending: "orange",
			"Order Created": "blue",
			Invoiced: "purple",
			Paid: "green",
			Cancelled: "gray",
			"Needs Review": "yellow",
			Error: "red",
		};
		return [__(doc.status), colors[doc.status], "status,=," + doc.status];
	},
};
