import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from agritrace_tz.agritrace_tz.permission import get_linked_farmer, is_privileged_user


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
