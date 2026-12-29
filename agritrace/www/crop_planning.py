import frappe

from agritrace.agritrace.farmer_portal import get_farmer_portal_context


def get_context(context):
    portal_context = get_farmer_portal_context("/crop-planning", "Crop Planning")
    context.current_user = portal_context["current_user"]
    context.current_farmer = portal_context["current_farmer"]
    context.farmer_name = portal_context["farmer_name"]
    context.page_title = portal_context["page_title"]
    context.no_cache = 1
    context.full_width = True
    context.crop_cycles = frappe.get_list(
        "Crop Cycle",
        filters={"farmer": context.current_farmer},
        fields=[
            "name", "crop_cycle_name", "farm", "plot", "crop", "agricultural_season",
            "planting_date", "expected_harvest_date", "actual_harvest_date", "status",
            "cultivated_area", "cultivated_area_unit", "notes", "modified",
        ],
        order_by="planting_date desc, name asc",
        limit_page_length=0,
    )
    context.cycle_farms = sorted({cycle.farm for cycle in context.crop_cycles if cycle.farm})
    for cycle in context.crop_cycles:
        cycle.can_edit = frappe.has_permission("Crop Cycle", "write", doc=cycle.name)

    context.can_create_cycle = frappe.has_permission("Crop Cycle", "create")
    context.cycle_missing_access = []
    context.cycle_missing_choices = []
    if not context.can_create_cycle:
        return
    doctypes = ("Farm", "Farm Plot", "Crop", "Agricultural Season")
    context.cycle_missing_access = [
        doctype for doctype in doctypes if not frappe.has_permission(doctype, "read")
    ]
    if context.cycle_missing_access:
        return

    context.available_farms = frappe.get_list(
        "Farm", filters={"farmer": context.current_farmer, "status": "Active"},
        fields=["name"], order_by="name asc", limit_page_length=0,
    )
    farm_names = [farm.name for farm in context.available_farms]
    plots = frappe.get_list(
        "Farm Plot", filters={"farm": ["in", farm_names], "status": "Active"},
        fields=["name", "farm", "farmer"], order_by="name asc", limit_page_length=0,
    ) if farm_names else []
    context.available_plots = [
        plot for plot in plots if not plot.farmer or plot.farmer == context.current_farmer
    ]
    context.available_crops = frappe.get_list(
        "Crop", filters={"is_active": 1}, fields=["name"], order_by="name asc",
        limit_page_length=0,
    )
    context.available_seasons = frappe.get_list(
        "Agricultural Season",
        filters={"farmer": context.current_farmer, "status": ["!=", "Cancelled"]},
        fields=["name", "start_date", "end_date"], order_by="name asc", limit_page_length=0,
    )
    context.cycle_missing_choices = [
        label for label, choices in (
            ("active Farm", context.available_farms),
            ("active Farm Plot", context.available_plots),
            ("active Crop", context.available_crops),
            ("non-cancelled Agricultural Season", context.available_seasons),
        ) if not choices
    ]
