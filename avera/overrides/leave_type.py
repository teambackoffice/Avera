from hrms.hr.doctype.leave_type.leave_type import LeaveType as StandardLeaveType

# Leave Without Pay types that still get a fixed allocation (UAE: 120 unpaid
# days per joining-date year). HRMS assumes LWP is never allocated and has no
# limit, so these are exempted from its "no allocation for LWP" rules and get
# their balance validated like a normal leave type.
ALLOCATED_LWP_LEAVE_TYPES = {"Unpaid Leave"}


class LeaveType(StandardLeaveType):

    def validate_lwp(self):
        if self.name in ALLOCATED_LWP_LEAVE_TYPES:
            return
        return super().validate_lwp()
