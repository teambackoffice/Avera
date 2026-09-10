import frappe

from hrms.hr.doctype.leave_allocation.leave_allocation import (
    LeaveAllocation as StandardLeaveAllocation,
)

JOINING_DATE_LEAVE_TYPES = {"Unpaid Leave", "Sick Leave"}


class LeaveAllocation(StandardLeaveAllocation):

    def validate_leave_allocation_days(self):
        """
        Custom validation for Joining-Date leave types.
        Ensures total allocated days never exceed max_leaves_allowed
        within any overlapping anniversary period.
        """

        if self.leave_type not in JOINING_DATE_LEAVE_TYPES:
            return super().validate_leave_allocation_days()

        max_leaves_allowed = frappe.db.get_value(
            "Leave Type", self.leave_type, "max_leaves_allowed"
        )

        if not max_leaves_allowed:
            return

        allocation_from = self.from_date
        allocation_to = self.to_date

        existing_allocations = frappe.get_all(
            "Leave Allocation",
            filters={
                "employee": self.employee,
                "leave_type": self.leave_type,
                "docstatus": 1,
                "name": ("!=", self.name),
                "from_date": ("<=", allocation_to),
                "to_date": (">=", allocation_from),
            },
            fields=["name", "from_date", "to_date", "new_leaves_allocated"],
        )

        leave_allocated = 0
        for allocation in existing_allocations:
            if allocation.from_date <= allocation_to and allocation.to_date >= allocation_from:
                leave_allocated += allocation.new_leaves_allocated or 0

        leave_allocated += self.new_leaves_allocated or 0

        if leave_allocated > max_leaves_allowed:
            frappe.throw(
                frappe._(
                    "Total allocated leaves are more than maximum "
                    "allocation allowed for {0} leave type for "
                    "employee {1} in the allocation period"
                ).format(self.leave_type, self.employee),
                frappe.exceptions.ValidationError,
            )