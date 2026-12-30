from datetime import date
from decimal import Decimal, InvalidOperation
from math import isfinite

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from agritrace.agritrace.permission import get_linked_farmer, is_privileged_user

FARM_EDIT_FIELDS = {
    "farm_code", "location", "district", "region", "total_size",
    "area_unit", "ownership_type", "registration_date", "status",
}

CROP_CYCLE_EDIT_FIELDS = {
    "planting_date", "expected_harvest_date", "actual_harvest_date",
    "status", "cultivated_area", "cultivated_area_unit", "notes",
}
CROP_CYCLE_CREATE_FIELDS = {
    "crop_cycle_name", "farm", "plot", "crop", "agricultural_season",
}

ACTIVITY_EDIT_FIELDS = {"activity_title", "activity_date", "select_lplq", "note"}
ACTIVITY_CREATE_FIELDS = {"crop_cycle", "activity_type"}

ASSIGNMENT_EDIT_FIELDS = {"start_date", "end_date", "assigned_roles", "status"}
ASSIGNMENT_CREATE_FIELDS = {"worker", "farm", "plot", "crop_cycle"}


def _assignment_values(values, create=False):
    if isinstance(values, str):
        values = frappe.parse_json(values)
    if not isinstance(values, dict):
        frappe.throw(_("Invalid assignment details."))
    allowed = ASSIGNMENT_EDIT_FIELDS | (ASSIGNMENT_CREATE_FIELDS if create else set())
    if set(values) != allowed or any(not isinstance(value, str) for value in values.values()):
        frappe.throw(_("Invalid assignment details."))
    values = {key: value.strip() for key, value in values.items()}
    required = {"start_date", "status"} | ({"worker", "farm"} if create else set())
    if any(not values[field] for field in required):
        frappe.throw(_("Complete all required assignment fields."))
    if values["status"] not in {"Active", "Completed", "Cancelled"}:
        frappe.throw(_("Select a valid assignment status."))
    for field in ("start_date", "end_date"):
        if values[field]:
            try:
                values[field] = date.fromisoformat(values[field]).isoformat()
            except ValueError:
                frappe.throw(_("Enter valid assignment dates."))
        else:
            values[field] = None
    if create:
        for field in ("plot", "crop_cycle"):
            values[field] = values[field] or None
    return values


def has_portal_assignment_payment_links(name, for_update=False):
    return any(
        frappe.db.get_value(doctype, {field: name}, "name", for_update=True)
        if for_update else frappe.db.exists(doctype, {field: name})
        for doctype, field in (
            ("Purchase Invoice", "custom_farm_worker_assignment"),
            ("Purchase Invoice Item", "custom_farm_worker_assignment"),
            ("Farm Worker Payment Allocation", "farm_worker_assignment"),
        )
    )


def is_task_free_portal_assignment(doc, for_update=False):
    return (
        doc.docstatus == 0
        and not doc.get("custom_farm_worker_task")
        and not has_portal_assignment_payment_links(doc.name, for_update=for_update)
    )


def has_portal_assignment_legacy_payments(doc, for_update=False):
    return has_portal_assignment_payment_links(doc.name, for_update=for_update) or any(
        task.amount_paid or task.payment_status in {"Paid", "Partially paid"}
        for task in doc.get("custom_farm_worker_task") or []
    )


@frappe.whitelist(methods=["POST"])
def create_portal_assignment(values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not frappe.has_permission("Farm Worker Assignment", "create"):
        frappe.throw(_("You do not have permission to create assignments."), frappe.PermissionError)
    values = _assignment_values(values, create=True)
    worker = frappe.get_doc("Farm Worker", values["worker"])
    farm = frappe.get_doc("Farm", values["farm"])
    worker.check_permission("read")
    farm.check_permission("read")
    if worker.farmer != farmer or farm.farmer != farmer:
        frappe.throw(_("You cannot use the selected worker or farm."), frappe.PermissionError)
    if worker.payment_type == "Per Task":
        frappe.throw(_("Per Task is retired for new assignments."))
    if values["plot"]:
        plot = frappe.get_doc("Farm Plot", values["plot"])
        plot.check_permission("read")
        if plot.farm != farm.name or (plot.farmer and plot.farmer != farmer):
            frappe.throw(_("You cannot use the selected plot."), frappe.PermissionError)
    if values["crop_cycle"]:
        cycle = frappe.get_doc("Crop Cycle", values["crop_cycle"])
        cycle.check_permission("read")
        if cycle.farmer != farmer or cycle.farm != farm.name or (values["plot"] and cycle.plot != values["plot"]):
            frappe.throw(_("You cannot use the selected crop cycle."), frappe.PermissionError)
    doc = frappe.new_doc("Farm Worker Assignment")
    doc.update(values)
    doc.farmer = farmer
    doc.insert()
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def update_portal_assignment(name, modified, values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not isinstance(name, str) or not name or not isinstance(modified, str) or not modified:
        frappe.throw(_("Invalid assignment details."))
    doc = frappe.get_doc("Farm Worker Assignment", name, for_update=True)
    if doc.farmer != farmer:
        frappe.throw(_("You cannot edit this assignment."), frappe.PermissionError)
    doc.check_permission("write")
    if str(doc.modified) != modified:
        frappe.throw(_("This assignment has changed. Refresh the page before editing it again."))
    if not is_task_free_portal_assignment(doc, for_update=True):
        frappe.throw(_("Only current assignments without tasks or linked payment records can be edited here."))
    doc.update(_assignment_values(values))
    doc.save()
    return {"name": doc.name}


def _daily_work_values(values):
    if isinstance(values, str):
        values = frappe.parse_json(values)
    fields = {"activity_type", "work_date", "quantity_worked"}
    if not isinstance(values, dict) or set(values) != fields or any(
        not isinstance(value, str) or not value.strip() for value in values.values()
    ):
        frappe.throw(_("Complete all daily work fields."))
    values = {key: value.strip() for key, value in values.items()}
    try:
        work_date = date.fromisoformat(values["work_date"])
        quantity = Decimal(values["quantity_worked"])
    except (ValueError, InvalidOperation):
        frappe.throw(_("Enter a valid work date and positive acres worked."))
    if not quantity.is_finite() or not Decimal("0.000000001") <= quantity <= Decimal("999999999999"):
        frappe.throw(_("Enter acres worked between 0.000000001 and 999999999999."))
    if work_date > getdate(nowdate()):
        frappe.throw(_("Future work cannot be recorded as completed."))
    return {"activity_type": values["activity_type"], "work_date": work_date, "quantity_worked": float(quantity)}


def _daily_work_assignment(name, modified):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if "Farmer" not in frappe.get_roles(frappe.session.user):
        frappe.throw(_("Only the linked Farmer can manage daily work."), frappe.PermissionError)
    if not isinstance(name, str) or not name or not isinstance(modified, str) or not modified:
        frappe.throw(_("Invalid daily work details."))
    assignment = frappe.get_doc("Farm Worker Assignment", name)
    if assignment.farmer != farmer:
        frappe.throw(_("You cannot record work for this assignment."), frappe.PermissionError)
    assignment.check_permission("write")
    worker = frappe.get_doc("Farm Worker", assignment.worker, for_update=True)
    worker.check_permission("read")
    assignment = frappe.get_doc("Farm Worker Assignment", name, for_update=True)
    if assignment.farmer != farmer or assignment.worker != worker.name:
        frappe.throw(_("This assignment has changed. Refresh the page before recording work."))
    assignment.check_permission("write")
    if str(assignment.modified) != modified:
        frappe.throw(_("This assignment has changed. Refresh the page before recording work."))
    if assignment.docstatus != 0 or assignment.status != "Active":
        frappe.throw(_("Daily work requires an active draft assignment."))
    if worker.farmer != farmer or worker.status != "Active" or worker.payment_type != "Daily" or not worker.custom_employee:
        frappe.throw(_("Daily work requires an active Daily worker linked to an Employee."))
    if not assignment.start_date or not assignment.end_date:
        frappe.throw(_("An assignment start and end date are required to record work."))
    if has_portal_assignment_legacy_payments(assignment, for_update=True):
        frappe.throw(_("Assignments with legacy task payments cannot be changed here."))
    return assignment, worker


def _validate_daily_work(assignment, worker, values):
    work_date = values["work_date"]
    if not getdate(assignment.start_date) <= work_date <= getdate(assignment.end_date):
        frappe.throw(_("Work Date must fall within this Assignment."))
    activity_type = frappe.get_doc("Farm Activity Type", values["activity_type"])
    activity_type.check_permission("read")
    if not activity_type.is_active:
        frappe.throw(_("Select an active Activity Type."))
    _check_unapproved_work_date(worker.name, work_date)


def _check_unapproved_work_date(worker, work_date):
    if frappe.db.sql(
        """
        SELECT task.name
        FROM `tabFarm Worker Assignment` assignment
        INNER JOIN `tabFarm Worker Task` task ON task.parent = assignment.name
        WHERE assignment.worker = %s AND assignment.docstatus < 2
            AND task.parenttype = 'Farm Worker Assignment'
            AND task.parentfield = 'custom_farm_worker_task'
            AND task.work_date = %s AND task.farmer_approved = 1
        LIMIT 1 FOR UPDATE
        """,
        (worker, work_date),
    ):
        frappe.throw(_("This worker already has approved work for this date."))


def is_unapproved_portal_daily_task(task):
    return task.completion_status == "Complete" and not any(
        task.get(field) for field in ("farmer_approved", "farmer_approved_by", "farmer_approved_on", "attendance")
    )


def _unapproved_daily_task(assignment, worker, task_name):
    if not isinstance(task_name, str) or not task_name:
        frappe.throw(_("Invalid daily work details."))
    task = next(
        (row for row in assignment.get("custom_farm_worker_task") or [] if row.name == task_name),
        None,
    )
    if not task:
        frappe.throw(_("This work task is not part of the assignment."))
    if not is_unapproved_portal_daily_task(task):
        frappe.throw(_("Only completed, unapproved work can be changed here."))
    if task.work_date:
        _check_unapproved_work_date(worker.name, getdate(task.work_date))
    return task


@frappe.whitelist(methods=["POST"])
def create_portal_daily_work(name, modified, values):
    values = _daily_work_values(values)
    assignment, worker = _daily_work_assignment(name, modified)
    _validate_daily_work(assignment, worker, values)
    assignment.append("custom_farm_worker_task", {
        **values,
        "completion_status": "Complete",
    })
    assignment.save()
    return {"name": assignment.name}


@frappe.whitelist(methods=["POST"])
def update_portal_daily_work(name, modified, task_name, values):
    values = _daily_work_values(values)
    assignment, worker = _daily_work_assignment(name, modified)
    task = _unapproved_daily_task(assignment, worker, task_name)
    _validate_daily_work(assignment, worker, values)
    if task.activity_type != values["activity_type"]:
        task.rate_per_task = 0
    task.update(values)
    assignment.save()
    return {"name": assignment.name}


@frappe.whitelist(methods=["POST"])
def delete_portal_daily_work(name, modified, task_name):
    assignment, worker = _daily_work_assignment(name, modified)
    task = _unapproved_daily_task(assignment, worker, task_name)
    assignment.remove(task)
    assignment.save()
    return {"name": assignment.name}


def _activity_values(values, create=False):
    if isinstance(values, str):
        values = frappe.parse_json(values)
    if not isinstance(values, dict):
        frappe.throw(_("Invalid activity details."))
    allowed = ACTIVITY_EDIT_FIELDS | (ACTIVITY_CREATE_FIELDS if create else set())
    if set(values) != allowed or any(not isinstance(value, str) for value in values.values()):
        frappe.throw(_("Invalid activity details."))
    values = {key: value.strip() for key, value in values.items()}
    required = {"activity_title", "activity_date", "select_lplq"} | (ACTIVITY_CREATE_FIELDS if create else set())
    if any(not values[field] for field in required):
        frappe.throw(_("Complete all required activity fields."))
    if values["select_lplq"] not in {"Planned", "In Progress", "Completed", "Cancelled"}:
        frappe.throw(_("Select a valid activity status."))
    try:
        values["activity_date"] = date.fromisoformat(values["activity_date"]).isoformat()
    except ValueError:
        frappe.throw(_("Enter a valid activity date."))
    return values


def is_basic_portal_activity(doc):
    return (
        doc.docstatus == 0
        and not doc.get("activity_worker")
        and not doc.get("activity_input")
        and not doc.get("custom_stock_entry")
        and not frappe.db.exists("Stock Entry", {"custom_agricultural_activity": doc.name})
    )


@frappe.whitelist(methods=["POST"])
def create_portal_activity(values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not frappe.has_permission("Agricultural Activity", "create"):
        frappe.throw(_("You do not have permission to create activities."), frappe.PermissionError)
    values = _activity_values(values, create=True)
    cycle = frappe.get_doc("Crop Cycle", values["crop_cycle"])
    cycle.check_permission("read")
    if cycle.farmer != farmer:
        frappe.throw(_("You cannot use this crop cycle."), frappe.PermissionError)
    farm = frappe.get_doc("Farm", cycle.farm)
    plot = frappe.get_doc("Farm Plot", cycle.plot)
    activity_type = frappe.get_doc("Farm Activity Type", values["activity_type"])
    for doc in (farm, plot, activity_type):
        doc.check_permission("read")
    if farm.farmer != farmer or plot.farm != cycle.farm or (plot.farmer and plot.farmer != farmer):
        frappe.throw(_("You cannot use this crop cycle."), frappe.PermissionError)
    doc = frappe.new_doc("Agricultural Activity")
    doc.update(values)
    doc.farmer = farmer
    doc.farm = cycle.farm
    doc.farm_plot = cycle.plot
    doc.insert()
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def update_portal_activity(name, modified, values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not isinstance(name, str) or not name or not isinstance(modified, str) or not modified:
        frappe.throw(_("Invalid activity details."))
    doc = frappe.get_doc("Agricultural Activity", name, for_update=True)
    if doc.farmer != farmer:
        frappe.throw(_("You cannot edit this activity."), frappe.PermissionError)
    doc.check_permission("write")
    if str(doc.modified) != modified:
        frappe.throw(_("This activity has changed. Refresh the page before editing it again."))
    if not is_basic_portal_activity(doc):
        frappe.throw(_("Only draft activities without workers, inputs or stock entries can be edited here."))
    doc.update(_activity_values(values))
    doc.save()
    return {"name": doc.name}


def _crop_cycle_values(values, create=False):
    if isinstance(values, str):
        values = frappe.parse_json(values)
    if not isinstance(values, dict):
        frappe.throw(_("Invalid crop cycle details."))
    allowed = CROP_CYCLE_EDIT_FIELDS | (CROP_CYCLE_CREATE_FIELDS if create else set())
    if set(values) != allowed or any(not isinstance(value, str) for value in values.values()):
        frappe.throw(_("Invalid crop cycle details."))
    values = {key: value.strip() for key, value in values.items()}
    required = {"planting_date", "status"} | (CROP_CYCLE_CREATE_FIELDS if create else set())
    if any(not values[field] for field in required):
        frappe.throw(_("Complete all required crop cycle fields."))
    for field in ("planting_date", "expected_harvest_date", "actual_harvest_date"):
        if values[field]:
            try:
                values[field] = date.fromisoformat(values[field]).isoformat()
            except ValueError:
                frappe.throw(_("Enter valid crop cycle dates."))
        else:
            values[field] = None
    if values["cultivated_area"]:
        try:
            area = Decimal(values["cultivated_area"])
        except InvalidOperation:
            frappe.throw(_("Measured cultivated area must be a positive number."))
        if not area.is_finite() or area <= 0 or not isfinite(float(area)) or float(area) == 0:
            frappe.throw(_("Measured cultivated area must be a positive number."))
        values["cultivated_area"] = float(area)
    else:
        values["cultivated_area"] = 0
    return values


@frappe.whitelist(methods=["POST"])
def create_portal_crop_cycle(values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not frappe.has_permission("Crop Cycle", "create"):
        frappe.throw(_("You do not have permission to create crop cycles."), frappe.PermissionError)
    values = _crop_cycle_values(values, create=True)
    linked_docs = {}
    for field, doctype in (
        ("farm", "Farm"), ("plot", "Farm Plot"), ("crop", "Crop"),
        ("agricultural_season", "Agricultural Season"),
    ):
        linked_docs[field] = frappe.get_doc(doctype, values[field])
        linked_docs[field].check_permission("read")
    if (
        linked_docs["farm"].farmer != farmer
        or linked_docs["plot"].farm != values["farm"]
        or (linked_docs["plot"].farmer and linked_docs["plot"].farmer != farmer)
        or linked_docs["agricultural_season"].farmer != farmer
    ):
        frappe.throw(_("You cannot use the selected crop cycle links."), frappe.PermissionError)
    doc = frappe.new_doc("Crop Cycle")
    doc.update(values)
    doc.farmer = farmer
    doc.insert()
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def update_portal_crop_cycle(name, modified, values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not isinstance(name, str) or not name or not isinstance(modified, str) or not modified:
        frappe.throw(_("Invalid crop cycle details."))
    doc = frappe.get_doc("Crop Cycle", name)
    if doc.farmer != farmer:
        frappe.throw(_("You cannot edit this crop cycle."), frappe.PermissionError)
    doc.check_permission("write")
    if str(doc.modified) != modified:
        frappe.throw(_("This crop cycle has changed. Refresh the page before editing it again."))
    doc.update(_crop_cycle_values(values))
    doc.save()
    return {"name": doc.name}


def _farm_values(values, create=False):
    if isinstance(values, str):
        values = frappe.parse_json(values)
    if not isinstance(values, dict):
        frappe.throw(_("Invalid farm details."))
    allowed = FARM_EDIT_FIELDS | ({"farm_name"} if create else set())
    if set(values) != allowed or any(not isinstance(value, str) for value in values.values()):
        frappe.throw(_("Invalid farm details."))
    values = {key: value.strip() for key, value in values.items()}
    if any(not values[field] for field in ("farm_code", "location", "registration_date", "status")):
        frappe.throw(_("Farm code, location, registration date and status are required."))
    if create and not values["farm_name"]:
        frappe.throw(_("Farm name is required."))
    try:
        size = Decimal(values["total_size"])
    except InvalidOperation:
        frappe.throw(_("Farm size must be a positive number."))
    if not size.is_finite() or size <= 0 or not isfinite(float(size)) or float(size) == 0:
        frappe.throw(_("Farm size must be a positive number."))
    values["total_size"] = float(size)
    return values


@frappe.whitelist(methods=["POST"])
def create_portal_farm(values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not frappe.has_permission("Farm", "create"):
        frappe.throw(_("You do not have permission to create farms."), frappe.PermissionError)
    doc = frappe.new_doc("Farm")
    doc.update(_farm_values(values, create=True))
    doc.farmer = farmer
    doc.insert()
    return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
def update_portal_farm(name, modified, values):
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    if not isinstance(name, str) or not name or not isinstance(modified, str) or not modified:
        frappe.throw(_("Invalid farm details."))
    doc = frappe.get_doc("Farm", name)
    if doc.farmer != farmer:
        frappe.throw(_("You cannot edit this farm."), frappe.PermissionError)
    doc.check_permission("write")
    if str(doc.modified) != modified:
        frappe.throw(_("This farm has changed. Refresh the page before editing it again."))
    doc.update(_farm_values(values))
    doc.save()
    return {"name": doc.name}


def _resolve_farmer_for_portal(user):
    """Resolve the logged-in Farmer without allowing cross-Farmer access."""
    if not user or user == "Guest":
        frappe.throw(_("Please log in to access your dashboard."), frappe.PermissionError)

    roles = frappe.get_roles(user)
    if not (is_privileged_user(user) or "Farmer" in roles):
        frappe.throw(_("You do not have access to the farmer portal."), frappe.PermissionError)

    farmer = get_linked_farmer(user)
    if not farmer:
        frappe.throw(
            _("Your user account is not linked to a Farmer record."),
            frappe.PermissionError,
        )

    return farmer


@frappe.whitelist()
def get_farmer_dashboard_summary():
    """Return a Farmer-scoped summary intended for the dashboard and portal pages."""
    farmer = _resolve_farmer_for_portal(frappe.session.user)
    today = getdate(nowdate())
    year_start = today.replace(month=1, day=1)

    def count_records(doctype, filters):
        if not frappe.has_permission(doctype, "read"):
            return None
        return frappe.get_list(
            doctype,
            filters={"farmer": farmer, **filters},
            fields=[{"COUNT": "name", "as": "total"}],
        )[0].total

    can_read_farms = frappe.has_permission("Farm", "read")
    can_read_harvests = frappe.has_permission("Harvest Record", "read")
    can_read_activities = frappe.has_permission("Agricultural Activity", "read")
    can_read_cycles = frappe.has_permission("Crop Cycle", "read")
    farms = frappe.get_list(
        "Farm", filters={"farmer": farmer}, fields=["name", "farm_name", "status"],
        order_by="creation desc", limit_page_length=5,
    ) if can_read_farms else None
    recent_harvests = frappe.get_list(
        "Harvest Record", filters={"farmer": farmer},
        fields=["name", "farm", "harvest_date", "total_quantity", "uom"],
        order_by="creation desc", limit_page_length=5,
    ) if can_read_harvests else None
    upcoming_activities = frappe.get_list(
        "Agricultural Activity",
        filters={
            "farmer": farmer, "activity_date": [">=", today],
            "select_lplq": ["in", ["Planned", "In Progress"]], "docstatus": ["<", 2],
        },
        fields=["name", "activity_title", "activity_type", "activity_date", "farm", "select_lplq"],
        order_by="activity_date asc, name asc", limit_page_length=5,
    ) if can_read_activities else None
    upcoming_harvests = frappe.get_list(
        "Crop Cycle",
        filters={
            "farmer": farmer, "expected_harvest_date": [">=", today],
            "status": ["in", ["Planned", "Planted", "Growing", "Harvesting"]],
        },
        fields=["name", "crop_cycle_name", "crop", "farm", "expected_harvest_date", "status"],
        order_by="expected_harvest_date asc, name asc", limit_page_length=5,
    ) if can_read_cycles else None

    return {
        "farmer": farmer,
        "farmer_name": frappe.db.get_value("Farmer", farmer, "farmer_name"),
        "farms": farms,
        "metrics": {
            "farm_count": count_records("Farm", {"status": "Active"}),
            "crop_cycle_count": count_records("Crop Cycle", {}),
            "activity_count": count_records("Agricultural Activity", {}),
            "harvest_count": count_records("Harvest Record", {}),
            "expense_count": count_records("Farm Expense", {"expense_date": ["between", [year_start, today]]}),
            "income_count": count_records("Farm Income", {"income_date": ["between", [year_start, today]]}),
        },
        "recent_activity": recent_harvests,
        "upcoming_activities": upcoming_activities,
        "upcoming_harvests": upcoming_harvests,
    }


@frappe.whitelist()
def get_current_farmer_context():
    user = frappe.session.user
    farmer = _resolve_farmer_for_portal(user)

    return {
        "user": user,
        "farmer": farmer,
        "farmer_name": frappe.db.get_value("Farmer", farmer, "farmer_name"),
    }
