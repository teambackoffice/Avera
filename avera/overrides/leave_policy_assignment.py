import frappe
from frappe.utils import add_days, add_months, flt, getdate

from hrms.hr.doctype.leave_policy_assignment.leave_policy_assignment import (
    LeavePolicyAssignment as StandardLeavePolicyAssignment,
    get_leave_type_details,
)

from avera.overrides.leave_type import ALLOCATED_LWP_LEAVE_TYPES


# Leave types that follow an individual "Date of Joining" anniversary cycle
# instead of a shared company Leave Period, with a fixed upfront allocation.
JOINING_DATE_LEAVE_TYPES = {
    "Unpaid Leave": 120,
    "Sick Leave": 90,
}


class LeavePolicyAssignment(StandardLeavePolicyAssignment):

    def validate(self):
        super().validate()
        self.validate_applicable_after_months()

    def validate_applicable_after_months(self):
        """
        A policy with a leave type that has "Applicable After (Months)" (Paid Leave: 6) can be assigned
        only once the employee has completed those months from the Date of Joining. The cycle still
        starts on the joining-date anniversary, so the months already worked are earned on assignment.
        """
        date_of_joining = frappe.db.get_value("Employee", self.employee, "date_of_joining")
        if not date_of_joining:
            return

        today = getdate(frappe.flags.current_date) or getdate()
        for leave_type, months in get_applicable_after_months(self.leave_policy).items():
            eligible_from = getdate(add_months(date_of_joining, months))
            if today < eligible_from:
                frappe.throw(
                    frappe._(
                        "{0} can be assigned only after {1} months of service from the Date of Joining ({2}). "
                        "{3} is eligible from {4}."
                    ).format(
                        frappe.bold(leave_type),
                        months,
                        frappe.utils.formatdate(date_of_joining),
                        frappe.bold(self.employee_name or self.employee),
                        frappe.bold(frappe.utils.formatdate(eligible_from)),
                    ),
                    title=frappe._("Not Eligible for {0} Yet").format(leave_type),
                )

    def get_joining_date_leave_type(self):
        """Return the JOINING_DATE_LEAVE_TYPES key present in this policy, if any."""
        leave_types_in_policy = frappe.get_all(
            "Leave Policy Detail",
            filters={"parent": self.leave_policy, "parenttype": "Leave Policy"},
            pluck="leave_type",
        )
        for leave_type in leave_types_in_policy:
            if leave_type in JOINING_DATE_LEAVE_TYPES:
                return leave_type
        return None

    def set_dates(self):
        """
        Keep normal Frappe behavior for all policies.

        For Joining-Date leave types (Unpaid Leave, Sick Leave):
        - Start = supplied effective_from, otherwise DOJ
        - End = exactly 1 year - 1 day
        """

        if self.assignment_based_on == "Leave Period":
            self.effective_from, self.effective_to = frappe.db.get_value(
                "Leave Period",
                self.leave_period,
                ["from_date", "to_date"],
            )

        elif self.assignment_based_on == "Joining Date":

            date_of_joining = frappe.db.get_value(
                "Employee",
                self.employee,
                "date_of_joining",
            )

            if not self.effective_from:
                self.effective_from = date_of_joining

            self.effective_from = getdate(self.effective_from)

            if self.get_joining_date_leave_type():
                # Example: 05-09-2025 -> 04-09-2026
                self.effective_to = add_days(
                    add_months(self.effective_from, 12),
                    -1,
                )
            else:
                from frappe.utils import get_last_day
                if not self.effective_to:
                    self.effective_to = get_last_day(
                        add_months(self.effective_from, 12)
                    )

    def validate_policy_assignment_overlap(self):
        """
        Allow different Leave Types to have overlapping assignments.
        Block only the same Leave Type from overlapping.
        """

        current_policy_leave_types = set(
            frappe.get_all(
                "Leave Policy Detail",
                filters={"parent": self.leave_policy, "parenttype": "Leave Policy"},
                pluck="leave_type",
            )
        )

        existing_assignments = frappe.get_all(
            "Leave Policy Assignment",
            filters={
                "employee": self.employee,
                "name": ("!=", self.name),
                "docstatus": 1,
                "effective_to": (">=", self.effective_from),
                "effective_from": ("<=", self.effective_to),
            },
            fields=["name", "leave_policy", "effective_from", "effective_to"],
        )

        for existing in existing_assignments:
            existing_policy_leave_types = set(
                frappe.get_all(
                    "Leave Policy Detail",
                    filters={"parent": existing.leave_policy, "parenttype": "Leave Policy"},
                    pluck="leave_type",
                )
            )

            overlapping_leave_types = current_policy_leave_types & existing_policy_leave_types

            if overlapping_leave_types:
                frappe.throw(
                    frappe._(
                        "Leave Policy: {0} already assigned for Employee {1} "
                        "for period {2} to {3} for Leave Type(s): {4}"
                    ).format(
                        frappe.bold(existing.leave_policy),
                        frappe.bold(self.employee),
                        frappe.bold(str(existing.effective_from)),
                        frappe.bold(str(existing.effective_to)),
                        frappe.bold(", ".join(sorted(overlapping_leave_types))),
                    ),
                    title=frappe._("Leave Policy Assignment Overlap"),
                )

    def grant_leave_alloc_for_employee(self):
        """
        Standard HRMS skips every Leave Without Pay type here. Also allocate
        the LWP types that carry a fixed allocation (Unpaid Leave).
        """
        leave_allocations = super().grant_leave_alloc_for_employee()

        leave_type_details = get_leave_type_details()
        leave_policy = frappe.get_doc("Leave Policy", self.leave_policy)
        date_of_joining = frappe.db.get_value("Employee", self.employee, "date_of_joining")

        for leave_policy_detail in leave_policy.leave_policy_details:
            leave_details = leave_type_details.get(leave_policy_detail.leave_type)

            if leave_details.is_lwp and leave_details.name in ALLOCATED_LWP_LEAVE_TYPES:
                leave_allocation, new_leaves_allocated = self.create_leave_allocation(
                    leave_policy_detail.annual_allocation,
                    leave_details,
                    date_of_joining,
                )
                leave_allocations[leave_details.name] = {
                    "name": leave_allocation,
                    "leaves": new_leaves_allocated,
                }

        return leave_allocations

    @staticmethod
    def accrues_on_joining_day(leave_details):
        return (
            leave_details.is_earned_leave
            and leave_details.earned_leave_frequency == "Monthly"
            and leave_details.allocate_on_day == "Date of Joining"
        )

    def get_joining_day_accruals(self, annual_allocation, date_of_joining):
        """(date, leaves) for each monthly joining-date day within this assignment (Paid Leave: 2.5 a month)."""
        monthly = flt(annual_allocation / 12, 3)
        from_date, to_date = getdate(self.effective_from), getdate(self.effective_to)
        accruals, months = [], 0
        while (date := getdate(add_months(date_of_joining, months))) <= to_date:
            if date >= from_date:
                accruals.append((date, monthly))
            months += 1
        return accruals

    def get_new_leaves(self, annual_allocation, leave_details, date_of_joining):
        """
        HRMS lumps an earned leave cycle that already started into calendar-month pro-rata and skips
        its next accrual. For leave earned monthly on the joining-date day, count 2.5 for every
        joining-date day already passed in the cycle instead.
        """
        if not self.accrues_on_joining_day(leave_details):
            return super().get_new_leaves(annual_allocation, leave_details, date_of_joining)

        today = getdate(frappe.flags.current_date) or getdate()
        return sum(
            leaves
            for date, leaves in self.get_joining_day_accruals(annual_allocation, date_of_joining)
            if date <= today
        )

    def get_earned_leave_schedule(self, annual_allocation, leave_details, date_of_joining, new_leaves_allocated):
        """One row per monthly joining-date day; the ones already passed are counted in new_leaves_allocated."""
        if not self.accrues_on_joining_day(leave_details):
            return super().get_earned_leave_schedule(
                annual_allocation, leave_details, date_of_joining, new_leaves_allocated
            )

        today = getdate(frappe.flags.current_date) or getdate()
        return [
            {
                "allocation_date": date,
                "number_of_leaves": leaves,
                "is_allocated": 1 if date <= today else 0,
                "allocated_via": "Leave Policy Assignment" if date <= today else None,
                "attempted": 1 if date <= today else 0,
            }
            for date, leaves in self.get_joining_day_accruals(annual_allocation, date_of_joining)
        ]

    def create_leave_allocation(self, annual_allocation, leave_details, date_of_joining):
        """
        Custom handling for Joining-Date leave types (Unpaid Leave, Sick Leave).
        Everything else goes through standard HRMS code.
        """

        if leave_details.name not in JOINING_DATE_LEAVE_TYPES:
            return super().create_leave_allocation(
                annual_allocation, leave_details, date_of_joining
            )

        leave_type_name = leave_details.name
        allocation_days = JOINING_DATE_LEAVE_TYPES[leave_type_name]

        from_date = getdate(self.effective_from)
        to_date = add_days(add_months(from_date, 12), -1)

        existing_allocation = frappe.db.exists(
            "Leave Allocation",
            {
                "employee": self.employee,
                "leave_type": leave_type_name,
                "from_date": from_date,
                "to_date": to_date,
                "docstatus": 1,
            },
        )

        if existing_allocation:
            return existing_allocation, allocation_days

        carry_forward = self.carry_forward
        if self.carry_forward and not leave_details.is_carry_forward:
            carry_forward = 0

        allocation = frappe.get_doc(
            {
                "doctype": "Leave Allocation",
                "employee": self.employee,
                "leave_type": leave_type_name,
                "from_date": from_date,
                "to_date": to_date,
                "new_leaves_allocated": allocation_days,
                "leave_policy_assignment": self.name,
                "leave_policy": self.leave_policy,
                "leave_period": "",
                "carry_forward": carry_forward,
            }
        )

        allocation.save(ignore_permissions=True)
        allocation.submit()

        return allocation.name, allocation_days


def get_applicable_after_months(leave_policy):
    """{leave type: months} for the policy's leave types that need months of service first."""
    from avera.overrides.leave_application import APPLICABLE_AFTER_MONTHS_FIELD

    leave_types = frappe.get_all(
        "Leave Policy Detail",
        filters={"parent": leave_policy, "parenttype": "Leave Policy"},
        pluck="leave_type",
    )
    return {
        row.name: row.months
        for row in frappe.get_all(
            "Leave Type",
            filters={"name": ("in", leave_types or [""]), APPLICABLE_AFTER_MONTHS_FIELD: (">", 0)},
            fields=["name", f"{APPLICABLE_AFTER_MONTHS_FIELD} as months"],
        )
    }
