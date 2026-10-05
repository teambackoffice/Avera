import frappe

HIDDEN_WORKSPACE_DOCTYPES = ["Material Request"]


def after_migrate():
    hide_workspace_links()


def hide_workspace_links():
    """Remove DocType links from workspaces and workspace sidebars (re-applied after standard sync).

    Rows are deleted directly so standard workspaces are not re-exported to their apps in developer mode.
    """
    links = frappe.get_all(
        "Workspace Link",
        filters={"link_type": "DocType", "link_to": ("in", HIDDEN_WORKSPACE_DOCTYPES)},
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
            {"link_type": "DocType", "link_to": ("in", HIDDEN_WORKSPACE_DOCTYPES)},
        )

    frappe.clear_cache()
