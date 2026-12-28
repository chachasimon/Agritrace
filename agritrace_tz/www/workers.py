import frappe

from agritrace_tz.agritrace_tz.farmer_portal import get_farmer_portal_context


def get_context(context):
    portal_context = get_farmer_portal_context("/workers", "Workers")
    context.current_user = portal_context["current_user"]
    context.current_farmer = portal_context["current_farmer"]
    context.farmer_name = portal_context["farmer_name"]
    context.page_title = portal_context["page_title"]
    context.no_cache = 1
    context.full_width = True
    context.workers = None
    context.can_view_assignments = False

    if not frappe.has_permission("Farm Worker", "read"):
        return

    context.workers = frappe.get_list(
        "Farm Worker",
        filters={"farmer": context.current_farmer},
        fields=["name", "worker_name", "status", "payment_type", "worker_type"],
        order_by="worker_name asc, name asc",
        limit_page_length=0,
    )
    if context.workers:
        context.can_view_assignments = (
            frappe.has_permission("Farm Worker Assignment", "read")
            and frappe.has_permission("Agricultural Activity", "read")
        )
