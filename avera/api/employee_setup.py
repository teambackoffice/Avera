import frappe
from frappe import _
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.utils import getdate

SALARY_STRUCTURE_FIELD = "custom_salary_structure"
BASE_FIELD = "custom_base_salary"
HOLIDAY_LIST_FIELD = "custom_holiday_list"
NEW = "eval:doc.__islocal"


def setup_employee_setup_fields():
    def field(fieldname, fieldtype, label=None, **extra):
        return {"fieldname": fieldname, "fieldtype": fieldtype, "label": label, "no_copy": 1, **extra}

    fields = [
        field("custom_salary_leave_section", "Section Break", "Salary Structure", depends_on=NEW),
        field(SALARY_STRUCTURE_FIELD, "Link", "Salary Structure", options="Salary Structure", mandatory_depends_on=NEW),
        field(BASE_FIELD, "Currency", "Base Salary", mandatory_depends_on=NEW, description="Base for the Salary Structure Assignment"),
    ]
    # Salary tab, after its first section (CTC ... Payroll Cost Center)
    insert_after = "payroll_cost_center"
    for df in fields:
        df["insert_after"] = insert_after
        insert_after = df["fieldname"]
    # Attendance & Leaves tab, beside the standard Holiday List (which HRMS hides)
    fields.append(
        field(HOLIDAY_LIST_FIELD, "Link", "Holiday List", options="Holiday List", insert_after="holiday_list",
              depends_on=NEW, mandatory_depends_on=NEW, description="Assigned from the Date of Joining")
    )
    create_custom_fields({"Employee": fields}, update=True)


def validate_salary_and_leave(doc, method=None):
    """doc_events hook: Employee -> validate

    A new Employee needs a Salary Structure (with Base Salary), assigned as soon as the Employee is
    created; the leave policies are assigned automatically (create_salary_and_leave_assignments).
    """
    if not doc.is_new() or frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
        return

    missing = [
        _(label)
        for fieldname, label in (
            (SALARY_STRUCTURE_FIELD, "Salary Structure"),
            (BASE_FIELD, "Base Salary"),
        )
        if not doc.get(fieldname)
    ]
    if missing:
        frappe.throw(
            _("Please set {0} before creating the Employee.").format(", ".join(missing)),
            frappe.MandatoryError,
            title=_("Salary Structure Required"),
        )

    structure = frappe.db.get_value(
        "Salary Structure", doc.get(SALARY_STRUCTURE_FIELD), ["docstatus", "is_active", "company"], as_dict=True
    )
    if not structure or structure.docstatus != 1 or structure.is_active != "Yes" or structure.company != doc.company:
        frappe.throw(_("Salary Structure {0} must be submitted, active and for company {1}.").format(
            frappe.bold(doc.get(SALARY_STRUCTURE_FIELD)), frappe.bold(doc.company)
        ))


def validate_holiday_list(doc, method=None):
    """doc_events hook: Employee -> validate

    A new Employee needs a Holiday List: HRMS reads it from a Holiday List Assignment (not the standard
    Employee field), created from it on insert (create_holiday_list_assignment).
    """
    if not doc.is_new() or frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
        return
    if not doc.get(HOLIDAY_LIST_FIELD):
        frappe.throw(
            _("Please set the Holiday List for Employee {0}.").format(frappe.bold(doc.employee_name or doc.name)),
            frappe.MandatoryError,
            title=_("Holiday List Required"),
        )
    if doc.date_of_joining and getdate(doc.date_of_joining) > getdate(
        frappe.db.get_value("Holiday List", doc.get(HOLIDAY_LIST_FIELD), "to_date")
    ):
        frappe.throw(_("Holiday List {0} ends before the Date of Joining.").format(frappe.bold(doc.get(HOLIDAY_LIST_FIELD))))


def create_holiday_list_assignment(doc):
    """Submitted Holiday List Assignment from the joining date (or the list's start, if later)."""
    if not doc.get(HOLIDAY_LIST_FIELD):
        return
    list_start = frappe.db.get_value("Holiday List", doc.get(HOLIDAY_LIST_FIELD), "from_date")
    frappe.get_doc(
        {
            "doctype": "Holiday List Assignment",
            "applicable_for": "Employee",
            "assigned_to": doc.name,
            "holiday_list": doc.get(HOLIDAY_LIST_FIELD),
            "from_date": max(getdate(doc.date_of_joining or list_start), getdate(list_start)),
        }
    ).insert(ignore_permissions=True).submit()


def create_salary_and_leave_assignments(doc, method=None):
    """doc_events hook: Employee -> after_insert

    Assign and submit the chosen Salary Structure, and (when enabled in AVERA Settings) the Paid, Sick
    and Unpaid Leave policies for the employee's current joining-date cycle (avera.leave_policy_scheduler;
    later cycles come from its daily run). Any error here undoes the new Employee too, so it is never left without them.
    """
    from avera.leave_policy_scheduler import assign_anniversary_leaves, is_auto_assign_enabled

    create_holiday_list_assignment(doc)

    if doc.get(SALARY_STRUCTURE_FIELD):
        frappe.get_doc(
            {
                "doctype": "Salary Structure Assignment",
                "employee": doc.name,
                "salary_structure": doc.get(SALARY_STRUCTURE_FIELD),
                "company": doc.company,
                "currency": frappe.db.get_value("Salary Structure", doc.get(SALARY_STRUCTURE_FIELD), "currency"),
                "from_date": doc.date_of_joining,
                "base": doc.get(BASE_FIELD),
            }
        ).insert(ignore_permissions=True).submit()

    if doc.status == "Active" and doc.date_of_joining and is_auto_assign_enabled():
        assign_anniversary_leaves([doc])
