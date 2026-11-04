import frappe

HIDDEN_WORKSPACE_LINKS = {
    "DocType": [
        "Material Request",
        "POS Invoice",
        "POS Profile",
        "POS Settings",
        "POS Opening Entry",
        "POS Closing Entry",
        "POS Invoice Merge Log",
    ],
    "Page": ["point-of-sale"],
}
# workspace cards / sidebar sections removed together with all their links (POS group also holds Loyalty)
HIDDEN_WORKSPACE_SECTIONS = ["Point of Sale", "POS"]

# POS and Material Request are not used: only Administrator may open these, so search and direct URLs are blocked as well
# (auto reorder still creates Material Requests, the scheduler runs as Administrator)
BLOCKED_DOCTYPES = [
    "Material Request",
    "POS Invoice",
    "POS Profile",
    "POS Settings",
    "POS Opening Entry",
    "POS Closing Entry",
    "POS Invoice Merge Log",
]
BLOCKED_PAGES = {"Page": ["point-of-sale"], "Report": ["POS Register"]}


# Employee Exit (avera.payroll.employee_exit): HR submits Employee Separation and Gratuity, Finance processes
# Leave Encashment, whose submit creates the Additional Salary picked up by the final Salary Slip
EXIT_PERMISSIONS = {
    "Employee Separation": {"HR Manager": ["submit", "cancel"]},
    "Gratuity": {"HR Manager": ["submit", "cancel"]},
    "Leave Encashment": {"Accounts Manager": ["read", "write", "submit", "cancel"]},
    "Additional Salary": {"Accounts Manager": ["read", "create", "submit", "cancel"]},
}


def after_migrate():
    hide_workspace_links()
    block_pos()
    grant_exit_permissions()
    hide_lending_fields()
    setup_loan_application_workflow()


def grant_exit_permissions():
    """Add the Employee Exit rights on top of the standard permissions (kept via Custom DocPerm)."""
    from frappe.permissions import add_permission, update_permission_property

    for doctype, roles in EXIT_PERMISSIONS.items():
        for role, ptypes in roles.items():
            if not frappe.db.exists("Custom DocPerm", {"parent": doctype, "role": role, "permlevel": 0, "if_owner": 0}):
                add_permission(doctype, role)
            for ptype in ptypes:
                update_permission_property(doctype, role, 0, ptype, 1, validate=False)

    frappe.clear_cache()


def setup_loan_application_workflow():
    from avera.api.loan_application import setup_loan_application_workflow

    setup_loan_application_workflow()


def hide_lending_fields():
    """Re-applied after every migrate: the Lending app may be installed after these patches have run."""
    from avera.patches import hide_customer_loan_details_tab, hide_sales_invoice_loan_and_customer_alias

    hide_sales_invoice_loan_and_customer_alias.execute()
    hide_customer_loan_details_tab.execute()


def block_pos():
    """Restrict POS doctypes, page and report to Administrator (re-applied after standard sync)."""
    for doctype in BLOCKED_DOCTYPES:
        if not frappe.db.exists("DocType", doctype):
            continue
        # any Custom DocPerm replaces the standard DocPerms of a doctype
        frappe.db.delete("Custom DocPerm", {"parent": doctype})
        frappe.get_doc(
            {
                "doctype": "Custom DocPerm",
                "parent": doctype,
                "parenttype": "DocType",
                "parentfield": "permissions",
                "role": "Administrator",
                "permlevel": 0,
                "read": 1,
            }
        ).db_insert()

    for parenttype, names in BLOCKED_PAGES.items():
        for name in names:
            if not frappe.db.exists(parenttype, name):
                continue
            frappe.db.delete("Custom Role", {parenttype.lower(): name})
            frappe.db.delete("Has Role", {"parenttype": parenttype, "parent": name})
            frappe.get_doc(
                {
                    "doctype": "Has Role",
                    "parent": name,
                    "parenttype": parenttype,
                    "parentfield": "roles",
                    "role": "Administrator",
                }
            ).db_insert()

    frappe.clear_cache()


def hide_workspace_links():
    """Remove links and sections from workspaces and workspace sidebars (re-applied after standard sync).

    Rows are deleted directly so standard workspaces are not re-exported to their apps in developer mode.
    """
    hide_workspace_sections()

    for link_type, link_to in HIDDEN_WORKSPACE_LINKS.items():
        links = frappe.get_all(
            "Workspace Link",
            filters={"link_type": link_type, "link_to": ("in", link_to), "type": "Link"},
            fields=["name", "parent", "idx"],
        )
        for link in links:
            # keep the parent card's link_count in sync, it is used when cards are removed from a workspace
            card = frappe.get_all(
                "Workspace Link",
                filters={"parent": link.parent, "type": "Card Break", "idx": ("<", link.idx)},
                fields=["name", "link_count"],
                order_by="idx desc",
                limit=1,
            )
            if card and card[0].link_count:
                frappe.db.set_value("Workspace Link", card[0].name, "link_count", card[0].link_count - 1)
            frappe.db.delete("Workspace Link", link.name)

        if frappe.db.table_exists("Workspace Sidebar Item"):
            frappe.db.delete(
                "Workspace Sidebar Item",
                {"link_type": link_type, "link_to": ("in", link_to), "type": "Link"},
            )

    frappe.clear_cache()


def hide_workspace_sections():
    # workspace cards: the Card Break row followed by its links up to the next Card Break
    for card in frappe.get_all(
        "Workspace Link",
        filters={"type": "Card Break", "label": ("in", HIDDEN_WORKSPACE_SECTIONS)},
        fields=["name", "parent", "idx"],
    ):
        rows = frappe.get_all(
            "Workspace Link",
            filters={"parent": card.parent, "idx": (">", card.idx)},
            fields=["name", "type"],
            order_by="idx",
        )
        delete_until("Workspace Link", card.name, rows, lambda row: row.type == "Card Break")

    # sidebar sections: the Section Break row followed by its nested (child) items
    if not frappe.db.table_exists("Workspace Sidebar Item"):
        return
    for section in frappe.get_all(
        "Workspace Sidebar Item",
        filters={"type": "Section Break", "label": ("in", HIDDEN_WORKSPACE_SECTIONS)},
        fields=["name", "parent", "idx"],
    ):
        rows = frappe.get_all(
            "Workspace Sidebar Item",
            filters={"parent": section.parent, "idx": (">", section.idx)},
            fields=["name", "type", "child"],
            order_by="idx",
        )
        delete_until(
            "Workspace Sidebar Item",
            section.name,
            rows,
            lambda row: row.type == "Section Break" or not row.child,
        )


def delete_until(doctype, header, rows, is_end):
    names = [header]
    for row in rows:
        if is_end(row):
            break
        names.append(row.name)
    frappe.db.delete(doctype, {"name": ("in", names)})
