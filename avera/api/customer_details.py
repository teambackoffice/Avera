import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

NEW = "eval:doc.__islocal"
DELIVERY_NEEDED = "eval:doc.__islocal && !doc.custom_delivery_same_as_customer"
SAME = "eval:doc.custom_delivery_same_as_customer"

# Customer Address field -> Delivery Address field
DELIVERY_FIELDS = {
    "custom_address_line1": "custom_delivery_address_line1",
    "custom_address_line2": "custom_delivery_address_line2",
    "custom_city": "custom_delivery_city",
    "custom_country": "custom_delivery_country",
}
REQUIRED = {
    "custom_point_of_contact": "Point of Contact Name",
    "custom_mobile_number": "Mobile Number",
    "custom_email": "Email",
    "custom_address_line1": "Customer Address",
    "custom_city": "City",
    "custom_country": "Country",
}
REQUIRED_DELIVERY = {
    "custom_delivery_address_line1": "Delivery Address",
    "custom_delivery_city": "Delivery City",
    "custom_delivery_country": "Delivery Country",
}


def setup_customer_details_fields():
    def field(fieldname, fieldtype, label=None, **extra):
        return {"fieldname": fieldname, "fieldtype": fieldtype, "label": label, "no_copy": 1, **extra}

    fields = [
        field("custom_contact_details_section", "Section Break", "Contact Details", depends_on=NEW),
        field("custom_point_of_contact", "Data", "Point of Contact Name", mandatory_depends_on=NEW),
        field("custom_mobile_number", "Data", "Mobile Number", options="Phone", mandatory_depends_on=NEW),
        field("custom_contact_details_column", "Column Break"),
        field("custom_email", "Data", "Email", options="Email", mandatory_depends_on=NEW),
        field("custom_customer_address_section", "Section Break", "Customer Address", depends_on=NEW),
        field("custom_address_line1", "Data", "Customer Address", mandatory_depends_on=NEW),
        field("custom_address_line2", "Data", "Address Line 2"),
        field("custom_customer_address_column", "Column Break"),
        field("custom_city", "Data", "City", mandatory_depends_on=NEW),
        field("custom_country", "Link", "Country", options="Country", mandatory_depends_on=NEW),
        field("custom_delivery_address_section", "Section Break", "Delivery Address", depends_on=NEW),
        field("custom_delivery_same_as_customer", "Check", "Delivery Address same as Customer Address"),
        field("custom_delivery_address_line1", "Data", "Delivery Address", mandatory_depends_on=DELIVERY_NEEDED, read_only_depends_on=SAME),
        field("custom_delivery_address_line2", "Data", "Delivery Address Line 2", read_only_depends_on=SAME),
        field("custom_delivery_address_column", "Column Break"),
        field("custom_delivery_city", "Data", "Delivery City", mandatory_depends_on=DELIVERY_NEEDED, read_only_depends_on=SAME),
        field("custom_delivery_country", "Link", "Delivery Country", options="Country", mandatory_depends_on=DELIVERY_NEEDED, read_only_depends_on=SAME),
    ]
    insert_after = "image"
    for df in fields:
        df["insert_after"] = insert_after
        insert_after = df["fieldname"]
    create_custom_fields({"Customer": fields}, update=True)

    # New Customer opens the full form, where these fields are, instead of the Quick Entry dialog
    make_property_setter("Customer", None, "quick_entry", 0, "Check", for_doctype=True, validate_fields_for_doctype=False)


def validate_new_customer_details(doc, method=None):
    """doc_events hook: Customer -> validate

    Customers created on the form (not by code, e.g. from a Lead or a marketplace order) must have
    their contact and addresses.
    """
    if not doc.is_new() or frappe.form_dict.get("cmd") != "frappe.desk.form.save.savedocs":
        # only a new Customer saved from its form
        return

    if doc.get("custom_delivery_same_as_customer"):
        for source, target in DELIVERY_FIELDS.items():
            doc.set(target, doc.get(source))

    required = {**REQUIRED, **({} if doc.get("custom_delivery_same_as_customer") else REQUIRED_DELIVERY)}
    missing = [_(label) for fieldname, label in required.items() if not doc.get(fieldname)]
    if missing:
        frappe.throw(
            _("Please fill in: {0}").format(", ".join(missing)),
            frappe.MandatoryError,
            title=_("Missing Customer Details"),
        )


def create_contact_and_addresses(doc, method=None):
    """doc_events hook: Customer -> after_insert

    Turn the entered details into the Customer's primary Contact, Customer (billing) Address and
    Delivery (shipping) Address.
    """
    if not (doc.get("custom_point_of_contact") and doc.get("custom_address_line1")):
        return

    link = [{"link_doctype": "Customer", "link_name": doc.name}]

    contact = frappe.get_doc(
        {"doctype": "Contact", "first_name": doc.custom_point_of_contact, "is_primary_contact": 1, "links": link}
    )
    if doc.get("custom_email"):
        contact.add_email(doc.custom_email, is_primary=True)
    if doc.get("custom_mobile_number"):
        contact.add_phone(doc.custom_mobile_number, is_primary_mobile_no=True)
    contact.insert(ignore_permissions=True)

    same = doc.get("custom_delivery_same_as_customer")
    address = make_address(doc, "Billing", "custom_address_line1", "custom_address_line2", "custom_city", "custom_country", shipping=same)
    if not same and doc.get("custom_delivery_address_line1"):
        make_address(
            doc, "Shipping", "custom_delivery_address_line1", "custom_delivery_address_line2",
            "custom_delivery_city", "custom_delivery_country", shipping=True, primary=False,
        )

    # ERPNext's on_update then keeps these as the primary contact and address
    from frappe.contacts.doctype.address.address import get_address_display

    for fieldname, value in (
        ("customer_primary_contact", contact.name),
        ("mobile_no", doc.get("custom_mobile_number")),
        ("email_id", doc.get("custom_email")),
        ("customer_primary_address", address.name),
        ("primary_address", get_address_display(address.name)),
    ):
        doc.set(fieldname, value)
        doc.db_set(fieldname, value, update_modified=False)


def make_address(doc, address_type, line1, line2, city, country, shipping, primary=True):
    return frappe.get_doc(
        {
            "doctype": "Address",
            "address_title": doc.customer_name,
            "address_type": address_type,
            "address_line1": doc.get(line1),
            "address_line2": doc.get(line2),
            "city": doc.get(city),
            "country": doc.get(country),
            "is_primary_address": 1 if primary else 0,
            "is_shipping_address": 1 if shipping else 0,
            "links": [{"link_doctype": "Customer", "link_name": doc.name}],
        }
    ).insert(ignore_permissions=True)
