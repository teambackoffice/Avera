import frappe


def execute():
    """Let a submitted Quotation show its Customer Response instead of the approval workflow state
    (avera/public/js/quotation_list.js)."""
    name = frappe.db.get_value("Workflow", {"document_type": "Quotation", "is_active": 1})
    if not name:
        return
    workflow = frappe.get_doc("Workflow", name)
    changed = False
    for state in workflow.states:
        if state.doc_status == "1" and not state.avoid_status_override:
            state.avoid_status_override = 1
            changed = True
    if changed:
        workflow.save()
