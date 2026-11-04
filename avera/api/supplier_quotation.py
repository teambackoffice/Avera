import frappe
from frappe import _
from frappe.utils import get_link_to_form


def _get_rfq_quotations(suppliers, rfqs=None, exclude=None):
    """Non-cancelled Supplier Quotations made from an RFQ (or from the given RFQs) by these suppliers."""
    sq = frappe.qb.DocType("Supplier Quotation")
    sq_item = frappe.qb.DocType("Supplier Quotation Item")

    query = (
        frappe.qb.from_(sq_item)
        .join(sq)
        .on(sq.name == sq_item.parent)
        .select(sq.supplier, sq.name, sq_item.request_for_quotation)
        .distinct()
        .where(
            (sq.supplier.isin(list(suppliers)))
            & (sq.docstatus < 2)
            & (sq_item.request_for_quotation.isnotnull())
            & (sq_item.request_for_quotation != "")
        )
    )
    if rfqs:
        query = query.where(sq_item.request_for_quotation.isin(list(rfqs)))
    if exclude:
        query = query.where(sq.name != exclude)

    return query.run(as_dict=1)


def validate_one_quotation_per_supplier(doc, method=None):
    """doc_events hook: Supplier Quotation -> validate

    A supplier can have only one Supplier Quotation per RFQ.
    """
    rfqs = {row.request_for_quotation for row in doc.items if row.get("request_for_quotation")}
    if not doc.supplier or not rfqs:
        return

    existing = _get_rfq_quotations([doc.supplier], rfqs=rfqs, exclude=doc.name)
    if existing:
        rows = "".join(
            "<li>{0}: {1}</li>".format(
                get_link_to_form("Request for Quotation", row.request_for_quotation),
                get_link_to_form("Supplier Quotation", row.name),
            )
            for row in existing
        )
        frappe.throw(
            _("Supplier {0} already has a Supplier Quotation for this Request for Quotation:").format(
                frappe.bold(doc.supplier)
            )
            + "<ul>{0}</ul>".format(rows),
            title=_("Supplier Already Quoted"),
        )


@frappe.whitelist()
def get_suppliers_to_quote(rfq):
    """Suppliers on this RFQ who have not quoted on it yet."""
    frappe.has_permission("Request for Quotation", "read", rfq, throw=True)

    suppliers = frappe.get_all(
        "Request for Quotation Supplier",
        filters={"parent": rfq, "parenttype": "Request for Quotation"},
        pluck="supplier",
        order_by="idx",
    )
    if not suppliers:
        return []

    quoted = {row.supplier for row in _get_rfq_quotations(suppliers, rfqs=[rfq])}
    return [supplier for supplier in suppliers if supplier not in quoted]


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_rfq_containing_supplier(doctype, txt, searchfield, start, page_len, filters):
    """Same as ERPNext's query, but skips RFQs this supplier has already quoted on."""
    from erpnext.buying.doctype.request_for_quotation.request_for_quotation import (
        get_rfq_containing_supplier as erpnext_get_rfq_containing_supplier,
    )

    supplier = filters.get("supplier")
    quoted = {row.request_for_quotation for row in _get_rfq_quotations([supplier])} if supplier else set()

    rfqs = erpnext_get_rfq_containing_supplier(
        doctype, txt, searchfield, start, page_len + len(quoted), filters
    )
    return [row for row in rfqs if row.name not in quoted][:page_len]


@frappe.whitelist()
def get_ordered_supplier_quotations(exclude_purchase_order=None):
    """Supplier Quotations already pulled into a non-cancelled Purchase Order."""
    po = frappe.qb.DocType("Purchase Order")
    po_item = frappe.qb.DocType("Purchase Order Item")

    query = (
        frappe.qb.from_(po_item)
        .join(po)
        .on(po.name == po_item.parent)
        .select(po_item.supplier_quotation)
        .distinct()
        .where(
            (po.docstatus < 2)
            & (po_item.supplier_quotation.isnotnull())
            & (po_item.supplier_quotation != "")
        )
    )
    if exclude_purchase_order:
        query = query.where(po.name != exclude_purchase_order)

    return query.run(pluck=True)
