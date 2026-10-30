import frappe
from frappe.query_builder import Order


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_rfq_containing_supplier(doctype, txt, searchfield, start, page_len, filters):
    """Same as ERPNext's query, but skips RFQs this supplier already has a Supplier Quotation for."""
    rfq = frappe.qb.DocType("Request for Quotation")
    rfq_supplier = frappe.qb.DocType("Request for Quotation Supplier")
    sq = frappe.qb.DocType("Supplier Quotation")
    sq_item = frappe.qb.DocType("Supplier Quotation Item")

    quoted_rfqs = (
        frappe.qb.from_(sq_item)
        .join(sq)
        .on(sq.name == sq_item.parent)
        .select(sq_item.request_for_quotation)
        .where(
            (sq.supplier == filters.get("supplier"))
            & (sq.docstatus < 2)
            & (sq_item.request_for_quotation.isnotnull())
        )
    )

    query = (
        frappe.qb.from_(rfq)
        .from_(rfq_supplier)
        .select(rfq.name)
        .distinct()
        .select(rfq.transaction_date, rfq.company)
        .where(
            (rfq.name == rfq_supplier.parent)
            & (rfq_supplier.supplier == filters.get("supplier"))
            & (rfq.docstatus == 1)
            & (rfq.company == filters.get("company"))
            & (rfq.name.notin(quoted_rfqs))
        )
        .orderby(rfq.transaction_date, order=Order.asc)
        .limit(page_len)
        .offset(start)
    )

    if txt:
        query = query.where(rfq.name.like(f"%%{txt}%%"))

    # RFQs already on the current, possibly unsaved, Supplier Quotation
    name_filter = filters.get("name")
    if isinstance(name_filter, list) and len(name_filter) == 2 and name_filter[0] == "not in" and name_filter[1]:
        query = query.where(rfq.name.notin(name_filter[1]))

    if filters.get("transaction_date"):
        query = query.where(rfq.transaction_date == filters.get("transaction_date"))

    return query.run(as_dict=1)
