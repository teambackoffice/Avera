from hrms.hr.doctype.employee_separation.employee_separation import (
	EmployeeSeparation as StandardEmployeeSeparation,
)


class EmployeeSeparation(StandardEmployeeSeparation):
	def create_task_and_notify_user(self):
		"""An activity with a User goes to that user only: HRMS also assigns it, and notifies, everyone
		with the activity's Role. Activities with only a Role still go to that role's users."""
		roles = {}
		for activity in self.activities:
			if activity.user and activity.role:
				roles[activity.name] = activity.role
				activity.role = None
		try:
			super().create_task_and_notify_user()
		finally:
			for activity in self.activities:
				activity.role = roles.get(activity.name, activity.role)
