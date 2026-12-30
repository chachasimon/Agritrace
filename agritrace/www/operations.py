import frappe
from frappe.utils import getdate, nowdate

from agritrace.agritrace.api import (
    has_portal_assignment_legacy_payments,
    is_basic_portal_activity,
    is_task_free_portal_assignment,
    is_unapproved_portal_daily_task,
)
from agritrace.agritrace.farmer_portal import get_farmer_portal_context


def get_context(context):
    portal_context = get_farmer_portal_context("/operations", "Operations")
    context.current_user = portal_context["current_user"]
    context.current_farmer = portal_context["current_farmer"]
    context.farmer_name = portal_context["farmer_name"]
    context.page_title = portal_context["page_title"]
    context.no_cache = 1
    context.full_width = True
    requested_worker = (getattr(frappe.local, "form_dict", None) or {}).get("worker")
    if requested_worker is not None and not isinstance(requested_worker, str):
        frappe.throw("Invalid worker filter.", frappe.ValidationError)
    context.assignment_worker_filter = requested_worker
    assignment_filters = {"farmer": context.current_farmer}
    if requested_worker:
        assignment_filters["worker"] = requested_worker
    context.activities = frappe.get_list(
        "Agricultural Activity",
        filters={"farmer": context.current_farmer},
        fields=[
            "name", "activity_title", "activity_type", "activity_date", "farm", "farm_plot",
            "crop_cycle", "select_lplq", "docstatus", "note", "modified",
        ],
        order_by="activity_date desc, name asc",
        limit_page_length=0,
    )
    context.assignments = frappe.get_list(
        "Farm Worker Assignment",
        filters=assignment_filters,
        fields=[
            "name", "worker", "farm", "plot", "crop_cycle", "start_date", "end_date",
            "assigned_roles", "status", "modified", "docstatus",
        ],
        order_by="start_date desc, name asc",
        limit_page_length=0,
    )
    context.activity_farms = sorted({row.farm for row in context.activities if row.farm})
    context.assignment_farms = sorted({row.farm for row in context.assignments if row.farm})
    for assignment in context.assignments:
        assignment.can_edit = (
            frappe.has_permission("Farm Worker Assignment", "write", doc=assignment.name)
            and is_task_free_portal_assignment(frappe.get_doc("Farm Worker Assignment", assignment.name))
        )
    context.can_create_assignment = frappe.has_permission("Farm Worker Assignment", "create")
    context.assignment_missing_access = []
    context.assignment_missing_choices = []
    context.can_select_assignment_plots = False
    context.can_select_assignment_cycles = False
    if context.can_create_assignment:
        context.assignment_missing_access = [
            doctype for doctype in ("Farm", "Farm Worker") if not frappe.has_permission(doctype, "read")
        ]
        if not context.assignment_missing_access:
            context.available_assignment_farms = frappe.get_list(
                "Farm", filters={"farmer": context.current_farmer, "status": "Active"},
                fields=["name"], order_by="name asc", limit_page_length=0,
            )
            workers = frappe.get_list(
                "Farm Worker", filters={"farmer": context.current_farmer, "status": "Active"},
                fields=["name", "worker_name", "payment_type"], order_by="worker_name asc", limit_page_length=0,
            )
            context.available_assignment_workers = [worker for worker in workers if worker.payment_type != "Per Task"]
            context.assignment_missing_choices = [
                label for label, choices in (
                    ("active Farm", context.available_assignment_farms),
                    ("active non-Per-Task worker", context.available_assignment_workers),
                ) if not choices
            ]
            farm_names = [farm.name for farm in context.available_assignment_farms]
            context.can_select_assignment_plots = frappe.has_permission("Farm Plot", "read")
            context.can_select_assignment_cycles = (
                context.can_select_assignment_plots and frappe.has_permission("Crop Cycle", "read")
            )
            plots = frappe.get_list(
                "Farm Plot", filters={"farm": ["in", farm_names], "status": "Active"},
                fields=["name", "farm", "farmer"], order_by="name asc", limit_page_length=0,
            ) if farm_names and context.can_select_assignment_plots else []
            context.available_assignment_plots = [
                plot for plot in plots if not plot.farmer or plot.farmer == context.current_farmer
            ]
            plot_farms = {plot.name: plot.farm for plot in context.available_assignment_plots}
            cycles = frappe.get_list(
                "Crop Cycle",
                filters={"farmer": context.current_farmer, "farm": ["in", farm_names], "status": ["!=", "Cancelled"]},
                fields=["name", "farm", "plot"], order_by="name asc", limit_page_length=0,
            ) if farm_names and context.can_select_assignment_cycles else []
            context.available_assignment_cycles = [
                cycle for cycle in cycles if plot_farms.get(cycle.plot) == cycle.farm
            ]
    for activity in context.activities:
        activity.can_edit = (
            activity.docstatus == 0
            and frappe.has_permission("Agricultural Activity", "write", doc=activity.name)
            and is_basic_portal_activity(frappe.get_doc("Agricultural Activity", activity.name))
        )
    context.can_create_activity = frappe.has_permission("Agricultural Activity", "create")
    context.activity_missing_access = []
    context.activity_missing_choices = []
    if context.can_create_activity:
        doctypes = ("Farm", "Farm Plot", "Crop Cycle", "Farm Activity Type")
        context.activity_missing_access = [doctype for doctype in doctypes if not frappe.has_permission(doctype, "read")]
        if not context.activity_missing_access:
            farms = frappe.get_list(
                "Farm", filters={"farmer": context.current_farmer, "status": "Active"},
                fields=["name"], limit_page_length=0,
            )
            farm_names = [farm.name for farm in farms]
            plots = frappe.get_list(
                "Farm Plot", filters={"farm": ["in", farm_names], "status": "Active"},
                fields=["name", "farm", "farmer"], limit_page_length=0,
            ) if farm_names else []
            plot_farms = {
                plot.name: plot.farm for plot in plots
                if not plot.farmer or plot.farmer == context.current_farmer
            }
            cycles = frappe.get_list(
                "Crop Cycle",
                filters={"farmer": context.current_farmer, "farm": ["in", farm_names], "status": ["!=", "Cancelled"]},
                fields=["name", "farm", "plot"], order_by="name asc", limit_page_length=0,
            ) if farm_names else []
            context.available_activity_cycles = [cycle for cycle in cycles if plot_farms.get(cycle.plot) == cycle.farm]
            context.available_activity_types = frappe.get_list(
                "Farm Activity Type", filters={"is_active": 1}, fields=["name"],
                order_by="name asc", limit_page_length=0,
            )
            context.activity_missing_choices = [
                label for label, choices in (
                    ("non-cancelled Crop Cycle with an active Farm and Plot", context.available_activity_cycles),
                    ("active Farm Activity Type", context.available_activity_types),
                ) if not choices
            ]
    context.daily_approval_available = (
        "Farmer" in frappe.get_roles(context.current_user)
        and frappe.has_permission("Farm Worker", "read")
        and frappe.has_permission("Farm Worker Assignment", "write")
    )
    context.reviewable_work = (
        get_reviewable_daily_work(context.assignments, context.current_farmer)
        if context.daily_approval_available else {}
    )
    context.daily_work_types = []
    context.daily_work_assignments = set()
    context.correctable_daily_work = {}
    if context.daily_approval_available:
        candidates = [
            row for row in context.assignments
            if row.docstatus == 0 and row.status == "Active" and row.worker and row.start_date and row.end_date
        ]
        if candidates:
            workers = frappe.get_list(
                "Farm Worker",
                filters={
                    "farmer": context.current_farmer, "status": "Active", "payment_type": "Daily",
                    "name": ["in", list({row.worker for row in candidates})],
                },
                fields=["name", "custom_employee"], limit_page_length=0,
            )
            daily_workers = {worker.name for worker in workers if worker.custom_employee}
            for row in candidates:
                if row.worker not in daily_workers or not frappe.has_permission(
                    "Farm Worker Assignment", "write", doc=row.name
                ):
                    continue
                assignment = frappe.get_doc("Farm Worker Assignment", row.name)
                if not has_portal_assignment_legacy_payments(assignment):
                    context.daily_work_assignments.add(row.name)
                    approved_dates = {
                        getdate(task.work_date)
                        for task in assignment.get("custom_farm_worker_task") or []
                        if task.work_date and task.farmer_approved
                    }
                    context.correctable_daily_work[row.name] = [
                        task for task in assignment.get("custom_farm_worker_task") or []
                        if is_unapproved_portal_daily_task(task)
                        and (not task.work_date or getdate(task.work_date) not in approved_dates)
                    ]
            if context.daily_work_assignments and frappe.has_permission("Farm Activity Type", "read"):
                context.daily_work_types = frappe.get_list(
                    "Farm Activity Type",
                    filters={"is_active": 1, "wage_per_acre": [">", 0]},
                    fields=["name"], order_by="name asc", limit_page_length=0,
                )


def get_reviewable_daily_work(assignments, farmer):
    candidates = [row for row in assignments if row.status == "Active" and row.worker]
    if not candidates:
        return {}

    workers = frappe.get_list(
        "Farm Worker",
        filters={"farmer": farmer, "name": ["in", list({row.worker for row in candidates})]},
        fields=["name", "status", "payment_type", "custom_employee"],
        limit_page_length=0,
    )
    daily_workers = {
        row.name for row in workers
        if row.status == "Active" and row.payment_type == "Daily" and row.custom_employee
    }
    today = getdate(nowdate())
    reviewable = {}
    for row in candidates:
        if row.worker not in daily_workers:
            continue
        assignment = frappe.get_doc("Farm Worker Assignment", row.name)
        assignment.check_permission("read")
        if (
            assignment.farmer != farmer
            or assignment.worker not in daily_workers
            or assignment.status != "Active"
            or not assignment.has_permission("write")
            or not assignment.start_date
        ):
            continue
        approved_dates = {
            getdate(task.work_date)
            for task in assignment.get("custom_farm_worker_task") or []
            if task.work_date and task.farmer_approved
        }
        by_date = {}
        for task in assignment.get("custom_farm_worker_task") or []:
            if not task.work_date or task.completion_status != "Complete" or task.farmer_approved:
                continue
            work_date = getdate(task.work_date)
            if (
                work_date in approved_dates
                or work_date > today
                or work_date < getdate(assignment.start_date)
                or (assignment.end_date and work_date > getdate(assignment.end_date))
            ):
                continue
            by_date.setdefault(work_date.isoformat(), []).append(task.activity_type or "Work task")
        if by_date:
            reviewable[row.name] = [
                {"date": day, "tasks": by_date[day]} for day in sorted(by_date, reverse=True)
            ]
    return reviewable
