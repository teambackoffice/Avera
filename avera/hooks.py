app_name = "avera"
app_title = "Avera"
app_publisher = "reshma"
app_description = "Service"
app_email = "reshma@teambackoffice.com"
app_license = "mit"

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "avera",
# 		"logo": "/assets/avera/logo.png",
# 		"title": "Avera",
# 		"route": "/avera",
# 		"has_permission": "avera.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/avera/css/avera.css"
app_include_js = "/assets/avera/js/whatsapp_alert.js"

# include js, css files in header of web template
# web_include_css = "/assets/avera/css/avera.css"
# web_include_js = "/assets/avera/js/avera.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "avera/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views

doctype_js = {
    "Quotation": "public/js/quotation.js",
    "Customer": "public/js/customer.js",
    "Prospect": "public/js/prospect.js",
    "Item": "public/js/item.js",
    "Employee": "public/js/employee.js",
    "Purchase Order": "public/js/purchase_order.js",
    "Purchase Invoice": "public/js/purchase_invoice.js",
    "Warranty": "public/js/warranty.js",
    "Purchase Receipt": ["public/js/purchase_receipt.js", "public/js/default_warehouse.js"],
    "Sales Order": "public/js/default_warehouse.js",
    "Delivery Note": ["public/js/default_warehouse.js", "public/js/delivery_note.js"],
    "Sales Invoice": "public/js/default_warehouse.js",
    "Quality Inspection": "public/js/quality_inspection.js",
    "Lead": ["public/js/lead_whatsapp.js", "public/js/lead_opportunity.js"],
    "Leave Allocation": "public/js/leave_allocation.js",
    "Landed Cost Voucher": "public/js/landed_cost_voucher.js",
    "Issue": "public/js/issue.js",
    "Warranty Claim": "public/js/warranty_claim.js",
    "Holiday List": "public/js/holiday_list.js",
    "Salary Structure Assignment": "public/js/salary_structure_assignment.js",
    "Request for Quotation": "public/js/request_for_quotation.js",
    "Supplier Quotation": "public/js/supplier_quotation.js",
}
doctype_list_js = {
    "Purchase Order": "public/js/purchase_order_list.js",
    "Quotation": "public/js/quotation_list.js",
    "Lead": "public/js/lead_list.js",
    "Opportunity": "public/js/opportunity_list.js",
}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "avera/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "avera.utils.jinja_methods",
# 	"filters": "avera.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "avera.install.before_install"
# after_install = "avera.install.after_install"
after_migrate = "avera.install.after_migrate"
boot_session = "avera.boot.boot_session"

# Uninstallation
# ------------

# before_uninstall = "avera.uninstall.before_uninstall"
# after_uninstall = "avera.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "avera.utils.before_app_install"
# after_app_install = "avera.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "avera.utils.before_app_uninstall"
# after_app_uninstall = "avera.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "avera.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["avera.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

permission_query_conditions = {
    "Task": "avera.api.separation_task.get_permission_query_conditions",
}

has_permission = {
    "Task": "avera.api.separation_task.has_permission",
}

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
    "Leave Policy Assignment":
        "avera.overrides.leave_policy_assignment.LeavePolicyAssignment",

    "Leave Allocation":
        "avera.overrides.leave_allocation.LeaveAllocation",

    "Leave Type":
        "avera.overrides.leave_type.LeaveType",

    "Quality Inspection":
        "avera.overrides.quality_inspection.QualityInspection",
    "Gratuity":
        "avera.overrides.gratuity.Gratuity",
    "Employee Separation":
        "avera.overrides.employee_separation.EmployeeSeparation",
    "Landed Cost Voucher":
        "avera.overrides.landed_cost_voucher.LandedCostVoucher",
    "Purchase Receipt": "avera.overrides.purchase_receipt.PurchaseReceipt",
    "Quotation": "avera.overrides.selling_margin.Quotation",
    "Sales Order": "avera.overrides.selling_margin.SalesOrder",
    "Delivery Note": "avera.overrides.selling_margin.DeliveryNote",
    "Sales Invoice": "avera.overrides.selling_margin.SalesInvoice",
}

# Document Events
# ---------------
# Hook on document methods and events
doc_events = {
    "Landed Cost Voucher": {
        "on_submit": "avera.api.product_cost.update_product_cost_from_doc",
        "on_cancel": "avera.api.product_cost.update_product_cost_from_doc",
    },
    "*": {
        "validate": "avera.api.purchase_order.validate_guarded_document_creation"
    },
    "Purchase Order": {
        "validate": "avera.api.purchase_order.validate_purchase_order_status",
        "on_submit": "avera.api.product_cost.update_product_cost_from_doc",
        "on_cancel": "avera.api.product_cost.update_product_cost_from_doc",
    },
    "Leave Encashment": {
        "validate": "avera.payroll.employee_exit.set_encashment_amount_from_salary",
        "on_submit": "avera.payroll.employee_exit.link_additional_salary",
    },
    "Gratuity": {
        "before_submit": "avera.payroll.employee_exit.validate_separation_for_gratuity",
        "on_submit": "avera.payroll.employee_exit.set_employee_left",
        "on_cancel": "avera.payroll.employee_exit.reset_employee_left",
    },
    "Leave Application": {
        "validate": [
            "avera.overrides.leave_application.validate_allocated_lwp_balance",
            "avera.overrides.leave_application.validate_applicable_after_months",
        ]
    },
    "Salary Structure Assignment": {
        "before_validate": "avera.payroll.payroll_payable.set_payroll_payable_account",
    },
    "Salary Slip": {
        "validate": [
            "avera.payroll.employee_exit.set_final_salary_slip",
            "avera.payroll.unpaid_leave.apply_unpaid_leave_deduction",
            "avera.payroll.sick_leave.apply_sick_leave_deduction",
            "avera.payroll.wage_protection.enforce_deduction_cap",  # must run last
        ],
        "before_submit": "avera.payroll.employee_exit.validate_employee_separation_submitted",
    },
    "Purchase Receipt": {
        "before_validate": [
            "avera.qc.purchase_receipt.set_accepted_rejected_qty",
            "avera.api.purchase_order_reference.set_purchase_order_from_items",
        ],
        "on_update": "avera.qc.stock_inspection.create_quality_inspections",
        "before_submit": [
            "avera.qc.stock_inspection.validate_qc_approved",
            "avera.overrides.purchase_receipt.validate_landed_cost_voucher_before_submit",
        ],
        "on_submit": [
            "avera.api.warranty.create_warranty_from_purchase_receipt",
            "avera.overrides.purchase_receipt.submit_draft_landed_cost_vouchers",
            "avera.api.product_cost.update_product_cost_from_doc",
        ],
        "on_cancel": "avera.api.product_cost.update_product_cost_from_doc",
    },
    "Quality Inspection": {
        "before_validate": [
            "avera.qc.quality_inspection.mark_unmeasured_readings_manual",
            "avera.api.purchase_order_reference.set_purchase_order_from_reference",
            "avera.api.sales_order_reference.set_sales_order_from_reference",
        ],
        "validate": [
            "avera.qc.quality_inspection.sync_status_from_readings",
            "avera.qc.quality_inspection.validate_parameters_verified",
        ],
        "on_update": [
            "avera.qc.quality_inspection.sync_qi_status_to_reference",
            "avera.support.warranty_claim.update_claim_from_quality_inspection",
        ],
        "on_submit": [
            "avera.qc.quality_inspection.sync_qi_status_to_reference",
            "avera.qc.stock_inspection.submit_reference_on_qc_approval",
            "avera.support.warranty_claim.update_claim_from_quality_inspection",
        ],
        "on_cancel": "avera.qc.quality_inspection.sync_qi_status_to_reference",
        "on_trash": "avera.qc.quality_inspection.sync_qi_status_to_reference",
    },
    "Delivery Note": {
        "before_validate": [
            "avera.api.sales_return_warehouse.set_sales_return_warehouse",
            "avera.api.sales_order_reference.set_sales_order_from_items",
        ],
        "validate": [
            "avera.api.margin.validate_selling_margin",
            "avera.api.sales_return_request.validate_delivery_note_return",
        ],
        "on_update": "avera.qc.stock_inspection.create_quality_inspections",
        "before_submit": "avera.qc.stock_inspection.validate_qc_approved",
        "on_submit": [
            "avera.api.warranty.create_warranty_from_delivery_note",
            "avera.support.warranty_claim.update_claim_from_delivery_note",
            "avera.api.sales_return_request.update_request_links",
        ],
        "before_cancel": "avera.api.sales_return_request.allow_cancel_of_return",
        "on_cancel": [
            "avera.support.warranty_claim.update_claim_from_delivery_note",
            "avera.api.sales_return_request.update_request_links",
        ],
    },
    "Sales Invoice": {
        "before_validate": [
            "avera.api.sales_return_warehouse.set_sales_return_warehouse",
            "avera.api.sales_order_reference.set_sales_order_from_items",
        ],
        "validate": [
            "avera.api.margin.validate_selling_margin",
            "avera.api.sales_return_request.validate_credit_note",
        ],
        "before_submit": [
            "avera.api.warranty.validate_warranty_submitted_for_sales_invoice",
            "avera.api.margin.validate_margin_discount_approved",
        ],
        "on_update": "avera.api.warranty.link_warranty_to_invoice",
        "on_submit": [
            "avera.api.warranty.link_warranty_to_invoice",
            "avera.api.sales_return_request.update_request_links",
        ],
        "before_cancel": "avera.api.sales_return_request.allow_cancel_of_return",
        "on_cancel": [
            "avera.api.warranty.link_warranty_to_invoice",
            "avera.api.sales_return_request.update_request_links",
        ],
        "on_trash": "avera.api.warranty.link_warranty_to_invoice",
    },
    "Supplier Quotation": {
        "validate": "avera.api.supplier_quotation.validate_one_quotation_per_supplier"
    },
    "Loan Application": {
        "validate": [
            "avera.api.loan_application.set_reporting_manager_email",
            "avera.api.loan_application.set_status_from_workflow",
            "avera.api.loan_application.validate_approvers",
        ],
    },
    "Quotation": {
        "validate": [
            "avera.api.margin.validate_selling_margin",
            "avera.api.quotation_status.set_status",
        ],
        "before_submit": "avera.api.margin.validate_margin_discount_approved",
        "on_submit": "avera.api.crm_status.update_crm_from_quotation",
        "on_cancel": [
            "avera.api.quotation_status.clear_on_cancel",
            "avera.api.crm_status.update_crm_from_quotation",
        ],
    },
    "Sales Order": {
        "validate": "avera.api.margin.validate_selling_margin",
        "on_submit": "avera.marketplace.stock.queue_stock_update",
        "on_cancel": "avera.marketplace.stock.queue_stock_update",
        "on_update_after_submit": "avera.marketplace.stock.queue_stock_update"
    },
    "Stock Entry": {
        "before_validate": "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim.restore_replacement_numbers",
        "before_submit": "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim.validate_replacement_serials",
        "on_submit": "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim.update_claim_from_stock_entry",
        "on_cancel": "avera.avera.doctype.supplier_warranty_claim.supplier_warranty_claim.update_claim_from_stock_entry",
    },
    "Stock Ledger Entry": {
        "on_submit": "avera.marketplace.stock.queue_stock_update"
    },
    "Item": {
        "validate": "avera.api.margin.validate_margin_item_price",
        "on_update": [
            "avera.api.margin.sync_margin_pricing_rule",
            "avera.marketplace.stock.queue_stock_update"
        ],
        "on_trash": "avera.api.margin.delete_margin_pricing_rule"
    },
    "Item Price": {
        "on_update": "avera.api.margin.sync_margin_from_item_price",
        "after_delete": "avera.api.margin.sync_margin_from_item_price",
    },
    "Purchase Invoice": {
        "before_validate": "avera.api.purchase_order_reference.set_purchase_order_from_items",
        "before_submit": "avera.api.warranty.validate_warranty_submitted_for_purchase_invoice",
        "validate": "avera.overrides.purchase_invoice.fix_serial_no_from_pr",
        "on_update": "avera.api.warranty.link_warranty_to_invoice",
        "on_submit": [
            "avera.api.product_cost.update_product_cost_from_doc",
            "avera.api.warranty.link_warranty_to_invoice",
        ],
        "on_cancel": [
            "avera.api.product_cost.update_product_cost_from_doc",
            "avera.support.warranty_claim.clear_debit_note_on_cancel",
            "avera.api.warranty.link_warranty_to_invoice",
        ],
        "on_trash": [
            "avera.support.warranty_claim.clear_debit_note_on_cancel",
            "avera.api.warranty.link_warranty_to_invoice",
        ],
    },
    "Warranty Claim": {
        "before_validate": "avera.support.warranty_claim.set_warranty_details",
        "on_update": "avera.support.warranty_claim.sync_issue",
        "on_trash": "avera.support.warranty_claim.unlink_issue",
    },
    "Issue": {
        "after_insert": "avera.support.issue.send_ticket_acknowledgement",
        "validate": [
            "avera.support.issue.set_invoice_warranty",  # before the warranty status, which uses its expiry
            "avera.support.issue.validate_issue_warranty",
            "avera.support.issue.set_quality_checks",
        ]
    },
    "Communication": {
        "after_insert": "avera.api.email_hook.tag_email_lead"
    },
    "Lead": {
        "before_insert": "avera.api.email_hook.link_email_to_existing_lead",
        "validate": "avera.api.crm_status.apply_lead_status",
    },
    "Opportunity": {
        "validate": "avera.api.crm_status.apply_opportunity_status",
        "on_update": "avera.api.crm_status.update_lead_from_opportunity",
    },
    "Employee": {
        "validate": [
            "avera.api.employee_setup.validate_salary_and_leave",
            "avera.api.employee_setup.validate_holiday_list",
        ],
        "after_insert": "avera.api.employee_setup.create_salary_and_leave_assignments",
        "on_update": "avera.payroll.employee_exit.create_leave_encashments",
    },
    "Customer": {
        "validate": "avera.api.customer_details.validate_new_customer_details",
        "after_insert": [
            "avera.api.customer_details.create_contact_and_addresses",
            "avera.api.lead_opportunity.mark_lead_and_opportunity_converted",
        ],
    },
    "Prospect": {
        "after_insert": "avera.api.lead_opportunity.create_opportunity_from_prospect"
    }
}
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
# 	}


# Scheduled Tasks
# ---------------

scheduler_events = {
    "cron": {
        "* * * * *": [
            "avera.marketplace.stock.push_queued_stock"
        ],
        "*/5 * * * *": [
            "avera.api.meta_webhook.pull_meta_leads",
            "avera.marketplace.noon.sync_orders",
            "avera.marketplace.amazon.sync_orders"
        ],
        "*/30 * * * *": [
            "avera.marketplace.noon.push_all_stock",
            "avera.marketplace.amazon.push_all_stock"
        ]
    },
# 	"all": [
# 		"avera.tasks.all"
# 	],
    "daily": [
        "avera.leave_policy_scheduler.create_joining_date_anniversary_assignments"
    ],
    "daily_long": [
        "avera.leave_policy_scheduler.catch_up_missed_earned_leaves"
    ],
# 	"hourly": [
# 		"avera.tasks.hourly"
# 	],
# 	"weekly": [
# 		"avera.tasks.weekly"
# 	],
# 	"monthly": [
# 		"avera.tasks.monthly"
# 	],
}

# Testing
# -------

# before_tests = "avera.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "avera.event.get_events"
# }
override_whitelisted_methods = {
    "erpnext.stock.doctype.purchase_receipt.purchase_receipt.make_purchase_invoice":
        "avera.overrides.purchase_receipt.make_purchase_invoice",
    "erpnext.buying.doctype.supplier_quotation.supplier_quotation.make_purchase_order":
        "avera.overrides.supplier_quotation.make_purchase_order",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "avera.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["avera.utils.before_request"]
# after_request = ["avera.utils.after_request"]

# Job Events
# ----------
# before_job = ["avera.utils.before_job"]
# after_job = ["avera.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"avera.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []


website_route_rules = [
    {"from_route": "/api/method/meta-webhook", "to_route": "meta_webhook"},
    {"from_route": "/api/method/whatsapp-webhook", "to_route": "whatsapp_webhook"},
]



fixtures = [
    {"dt": "Custom Field", "filters": [["dt", "in", ["Lead", "Loan Application"]]]},
    # site customisations only; system-generated ones are recreated by the apps that own them
    {"dt": "Property Setter", "filters": [["is_system_generated", "=", 0]]},
    # Loan Application approval emails (avera.api.loan_application)
    {"dt": "Notification", "filters": [["name", "in", ["Loan Application - Manager Approval", "Loan Application - HR Approval"]]]},
    {"dt": "Print Format", "filters": [["name", "in",["Tax Invoice Print", "Sales Order Print", "Sales Quotation"]
            ]
        ]
    },
]