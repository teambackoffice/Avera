// frappe.ui.form.on("Warranty", {
//     before_submit(frm) {

//         if (
//             frm.doc.batch_expiry_date &&
//             frm.doc.warranty_expiry_date
//         ) {

//             const batch_expiry = new Date(frm.doc.batch_expiry_date);
//             const warranty_expiry = new Date(frm.doc.warranty_expiry_date);

//             if (batch_expiry > warranty_expiry) {

//                 frappe.msgprint({
//                     title: __("Warranty Notice"),
//                     message: __(
//                         "The Supplier Warranty expires after the Customer Warranty. Please review the warranty dates before submitting."
//                     ),
//                     indicator: "orange"
//                 });

//             }
//         }
//     }
// });