from datetime import date
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from frappe.website.page_renderers.template_page import TemplatePage
from jinja2 import DictLoader, Environment

from agritrace.agritrace.api import (
    _activity_values,
    _assignment_values,
    _crop_cycle_values,
    _farm_values,
    create_portal_activity,
    create_portal_assignment,
    create_portal_crop_cycle,
    create_portal_daily_work,
    create_portal_farm,
    delete_portal_daily_work,
    get_farmer_dashboard_summary,
    is_basic_portal_activity,
    is_task_free_portal_assignment,
    update_portal_activity,
    update_portal_assignment,
    update_portal_crop_cycle,
    update_portal_daily_work,
    update_portal_farm,
)
from agritrace.agritrace.farmer_portal import ensure_farmer_portal_access

my_farms_page = import_module("agritrace.www.my_farms")
crop_planning_page = import_module("agritrace.www.crop_planning")
operations_page = import_module("agritrace.www.operations")
workers_page = import_module("agritrace.www.workers")
financials_page = import_module("agritrace.www.financials")
inventory_page = import_module("agritrace.www.inventory")
reports_page = import_module("agritrace.www.reports")
dashboard_page = import_module("agritrace.www.farmer_dashboard")


class TestFarmerPortalSecurity(UnitTestCase):
    def test_guest_portal_access_redirects(self):
        with patch(
            "agritrace.agritrace.farmer_portal.frappe.redirect",
            side_effect=RuntimeError("redirect"),
        ):
            with self.assertRaises(RuntimeError):
                ensure_farmer_portal_access("/farmer-dashboard", user="Guest")

    def test_linked_farmer_user_is_allowed(self):
        with patch(
            "agritrace.agritrace.farmer_portal.frappe.get_roles",
            return_value=["Farmer"],
        ), patch(
            "agritrace.agritrace.farmer_portal.get_linked_farmer",
            return_value="FARM-001",
        ):
            self.assertEqual(
                ensure_farmer_portal_access("/farmer-dashboard", user="farmer@example.com"),
                "FARM-001",
            )

    def test_unlinked_farmer_user_is_rejected(self):
        with patch(
            "agritrace.agritrace.farmer_portal.frappe.get_roles",
            return_value=["Farmer"],
        ), patch(
            "agritrace.agritrace.farmer_portal.get_linked_farmer",
            return_value=None,
        ):
            with self.assertRaises(frappe.PermissionError):
                ensure_farmer_portal_access("/farmer-dashboard", user="farmer@example.com")

    def test_my_farms_lists_all_accessible_farms_for_linked_farmer(self):
        portal_context = {
            "current_user": "farmer@example.com",
            "current_farmer": "FARM-001",
            "farmer_name": "Farmer One",
            "page_title": "My Farms",
        }
        farms = [frappe._dict(name=f"Farm {i}", farm_name=f"Farm {i}") for i in range(25)]
        context = frappe._dict()
        with patch.object(my_farms_page, "get_farmer_portal_context", return_value=portal_context), patch.object(
            my_farms_page.frappe, "get_list", return_value=farms
        ) as get_list, patch.object(frappe, "has_permission", return_value=False):
            my_farms_page.get_context(context)

        self.assertEqual(context.farms, farms)
        self.assertEqual(context.no_cache, 1)
        self.assertEqual(get_list.call_args.args, ("Farm",))
        self.assertEqual(get_list.call_args.kwargs["filters"], {"farmer": "FARM-001"})
        self.assertEqual(get_list.call_args.kwargs["limit_page_length"], 0)

    def test_my_farms_shows_actions_only_with_permissions(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "My Farms",
        }
        farms = [frappe._dict(name="Farm A"), frappe._dict(name="Farm B")]
        with patch.object(my_farms_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", return_value=farms
        ), patch.object(
            frappe, "has_permission", side_effect=[True, True, False]
        ):
            context = frappe._dict()
            my_farms_page.get_context(context)
        self.assertTrue(context.can_create_farm)
        self.assertTrue(farms[0].can_edit)
        self.assertFalse(farms[1].can_edit)

    def test_farm_form_escapes_values_and_does_not_allow_renaming(self):
        root = Path(__file__).parents[1]
        env = Environment(loader=DictLoader({
            "my-farms.html": (root / "www/my-farms.html").read_text(),
            "templates/includes/farm_form.html": (root / "templates/includes/farm_form.html").read_text(),
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        farm = frappe._dict(
            name='Farm "A"', farm_name="<Farm>", farm_code='A" onclick="bad',
            location="North", district="", region="", total_size=1, area_unit="Acre",
            ownership_type="", registration_date="2026-01-01", status="Active",
            modified="2026-01-01 10:00:00", can_edit=True,
        )
        html = env.get_template("my-farms.html").render(farms=[farm], can_create_farm=True)
        self.assertIn("Farm &#34;A&#34;", html)
        self.assertIn("&lt;Farm&gt;", html)
        self.assertIn("A&#34; onclick=&#34;bad", html)
        self.assertEqual(html.count('name="farm_name"'), 1)
        farm.can_edit = False
        read_only = env.get_template("my-farms.html").render(farms=[farm], can_create_farm=False)
        self.assertNotIn("data-farm-form", read_only)

    def test_farm_size_must_be_finite_and_positive(self):
        values = {
            "farm_name": "Farm", "farm_code": "F1", "location": "North",
            "district": "", "region": "", "total_size": "2.5", "area_unit": "Acre",
            "ownership_type": "", "registration_date": "2026-01-01", "status": "Active",
        }
        self.assertEqual(_farm_values(values, create=True)["total_size"], 2.5)
        for size in ("", "0", "-1", "NaN", "Infinity", "1e9999", "1e-9999", "text"):
            with self.subTest(size=size), self.assertRaises(frappe.ValidationError):
                _farm_values({**values, "total_size": size}, create=True)

    def test_my_farms_controller_is_discoverable(self):
        page = TemplatePage("my-farms")
        page.set_pymodule()
        self.assertEqual(page.pymodule_name, "agritrace.www.my_farms")

    def test_my_farms_does_not_query_without_portal_access(self):
        with patch.object(
            my_farms_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(my_farms_page.frappe, "get_list") as get_list:
            with self.assertRaises(frappe.PermissionError):
                my_farms_page.get_context(frappe._dict())

        get_list.assert_not_called()

    def test_crop_planning_lists_all_accessible_cycles_for_linked_farmer(self):
        portal_context = {
            "current_user": "farmer@example.com",
            "current_farmer": "FARM-001",
            "farmer_name": "Farmer One",
            "page_title": "Crop Planning",
        }
        cycles = [frappe._dict(name=f"Cycle {i}", farm="Farm B" if i % 2 else "Farm A") for i in range(25)]
        context = frappe._dict()
        with patch.object(
            crop_planning_page, "get_farmer_portal_context", return_value=portal_context
        ) as access, patch.object(crop_planning_page.frappe, "get_list", return_value=cycles) as get_list, patch.object(
            frappe, "has_permission", return_value=False
        ):
            crop_planning_page.get_context(context)

        access.assert_called_once_with("/crop-planning", "Crop Planning")
        self.assertEqual(context.crop_cycles, cycles)
        self.assertEqual(context.cycle_farms, ["Farm A", "Farm B"])
        self.assertEqual(context.no_cache, 1)
        self.assertEqual(get_list.call_args.args, ("Crop Cycle",))
        self.assertEqual(get_list.call_args.kwargs["filters"], {"farmer": "FARM-001"})
        self.assertEqual(get_list.call_args.kwargs["limit_page_length"], 0)

    def test_crop_planning_scopes_choices_and_identifies_missing_access(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Crop Planning",
        }
        def lists(doctype, **kwargs):
            return {
                "Crop Cycle": [frappe._dict(name="Cycle", farm="Farm A")],
                "Farm": [frappe._dict(name="Farm A")],
                "Farm Plot": [
                    frappe._dict(name="Plot A", farm="Farm A", farmer="FARM-001"),
                    frappe._dict(name="Plot B", farm="Farm A", farmer="OTHER"),
                ],
                "Crop": [frappe._dict(name="Crop A")],
                "Agricultural Season": [frappe._dict(name="Season A")],
            }[doctype]

        with patch.object(crop_planning_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", side_effect=lists
        ) as get_list, patch.object(frappe, "has_permission", return_value=True):
            context = frappe._dict()
            crop_planning_page.get_context(context)
        self.assertTrue(context.crop_cycles[0].can_edit)
        self.assertEqual([plot.name for plot in context.available_plots], ["Plot A"])
        self.assertEqual(context.cycle_missing_choices, [])
        calls = {call.args[0]: call.kwargs for call in get_list.call_args_list}
        self.assertEqual(calls["Farm"]["filters"], {"farmer": "FARM-001", "status": "Active"})
        self.assertEqual(calls["Farm Plot"]["filters"]["farm"], ["in", ["Farm A"]])
        self.assertEqual(calls["Agricultural Season"]["filters"]["farmer"], "FARM-001")

        def permission(doctype, ptype, **kwargs):
            return not (doctype == "Crop" and ptype == "read")
        with patch.object(crop_planning_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", return_value=[]
        ) as get_list, patch.object(frappe, "has_permission", side_effect=permission):
            context = frappe._dict()
            crop_planning_page.get_context(context)
        self.assertEqual(context.cycle_missing_access, ["Crop"])
        self.assertEqual(get_list.call_count, 1)

    def test_crop_planning_shows_missing_records_without_a_create_form(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Crop Planning",
        }
        with patch.object(crop_planning_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", return_value=[]
        ), patch.object(frappe, "has_permission", return_value=True):
            context = frappe._dict()
            crop_planning_page.get_context(context)
        self.assertEqual(context.cycle_missing_choices, [
            "active Farm", "active Farm Plot", "active Crop", "non-cancelled Agricultural Season",
        ])
        root = Path(__file__).parents[1]
        env = Environment(loader=DictLoader({
            "crop-planning.html": (root / "www/crop-planning.html").read_text(),
            "templates/includes/crop_cycle_form.html": (root / "templates/includes/crop_cycle_form.html").read_text(),
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        html = env.get_template("crop-planning.html").render(context)
        self.assertIn("active Farm Plot", html)
        self.assertNotIn("data-cycle-form", html)

    def test_crop_cycle_mutations_enforce_document_permissions(self):
        values = {
            "crop_cycle_name": "Cycle", "farm": "Farm", "plot": "Plot", "crop": "Crop",
            "agricultural_season": "Season", "planting_date": "2026-01-01",
            "expected_harvest_date": "", "actual_harvest_date": "", "status": "Planned",
            "cultivated_area": "", "cultivated_area_unit": "", "notes": "",
        }
        farm = Mock(farmer="FARM-001")
        plot = Mock(farmer="FARM-001", farm="Farm")
        crop = Mock()
        crop.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "has_permission", return_value=True
        ), patch.object(frappe, "get_doc", side_effect=[farm, plot, crop]), patch.object(
            frappe, "new_doc"
        ) as new_doc:
            with self.assertRaises(frappe.PermissionError):
                create_portal_crop_cycle(values)
        crop.check_permission.assert_called_once_with("read")
        new_doc.assert_not_called()

        cycle = Mock(farmer="FARM-001", modified="2026-01-01 10:00:00")
        cycle.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "get_doc", return_value=cycle
        ):
            with self.assertRaises(frappe.PermissionError):
                update_portal_crop_cycle("Cycle", cycle.modified, {})
        cycle.check_permission.assert_called_once_with("write")
        cycle.save.assert_not_called()

    def test_crop_cycle_values_reject_invalid_areas_dates_and_fixed_fields(self):
        values = {
            "planting_date": "2026-01-01", "expected_harvest_date": "",
            "actual_harvest_date": "", "status": "Planned",
            "cultivated_area": "", "cultivated_area_unit": "", "notes": "",
        }
        self.assertEqual(_crop_cycle_values(values)["cultivated_area"], 0)
        for area in ("0", "-1", "NaN", "Infinity", "1e9999", "1e-9999", "text"):
            with self.subTest(area=area), self.assertRaises(frappe.ValidationError):
                _crop_cycle_values({**values, "cultivated_area": area})
        for extra in ("farm", "plot", "crop", "agricultural_season", "farmer", "crop_cycle_name"):
            with self.subTest(extra=extra), self.assertRaises(frappe.ValidationError):
                _crop_cycle_values({**values, extra: "changed"})
        with self.assertRaises(frappe.ValidationError):
            _crop_cycle_values({**values, "planting_date": "invalid"})

    def test_crop_cycle_form_escapes_values_and_locks_creation_links(self):
        root = Path(__file__).parents[1]
        env = Environment(loader=DictLoader({
            "crop-planning.html": (root / "www/crop-planning.html").read_text(),
            "templates/includes/crop_cycle_form.html": (root / "templates/includes/crop_cycle_form.html").read_text(),
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        cycle = frappe._dict(
            name='Cycle "A"', crop_cycle_name="<Cycle>", farm="Farm", plot="Plot", crop="Crop",
            agricultural_season="Season", planting_date="2026-01-01", status="Planned",
            modified="2026-01-01 10:00:00", notes="<unsafe>", can_edit=True,
        )
        html = env.get_template("crop-planning.html").render(
            crop_cycles=[cycle], cycle_farms=["Farm"], can_create_cycle=False,
        )
        self.assertIn("&lt;Cycle&gt;", html)
        self.assertIn("&lt;unsafe&gt;", html)
        self.assertIn('data-cycle-name="Cycle &#34;A&#34;"', html)
        self.assertNotIn('name="farm"', html)
        self.assertNotIn('name="crop_cycle_name"', html)
        cycle.can_edit = False
        html = env.get_template("crop-planning.html").render(crop_cycles=[cycle], cycle_farms=["Farm"])
        self.assertNotIn("data-cycle-form", html)

    def test_crop_planning_controller_is_discoverable(self):
        page = TemplatePage("crop-planning")
        page.set_pymodule()
        self.assertEqual(page.pymodule_name, "agritrace.www.crop_planning")

    def test_crop_planning_does_not_query_without_portal_access(self):
        with patch.object(
            crop_planning_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(crop_planning_page.frappe, "get_list") as get_list:
            with self.assertRaises(frappe.PermissionError):
                crop_planning_page.get_context(frappe._dict())

        get_list.assert_not_called()

    def test_operations_lists_only_the_linked_farmers_records(self):
        portal_context = {
            "current_user": "farmer@example.com",
            "current_farmer": "FARM-001",
            "farmer_name": "Farmer One",
            "page_title": "Operations",
        }
        activities = [frappe._dict(farm="Farm A")]
        assignments = [frappe._dict(farm="Farm B")]
        context = frappe._dict()
        with patch.object(
            operations_page, "get_farmer_portal_context", return_value=portal_context
        ) as access, patch.object(
            frappe, "get_list", side_effect=[activities, assignments]
        ) as get_list, patch.object(frappe, "get_roles", return_value=[]), patch.object(
            frappe, "has_permission", return_value=False
        ):
            operations_page.get_context(context)

        access.assert_called_once_with("/operations", "Operations")
        self.assertEqual(context.activities, activities)
        self.assertEqual(context.assignments, assignments)
        self.assertEqual(context.reviewable_work, {})
        self.assertEqual(context.no_cache, 1)
        for call in get_list.call_args_list:
            self.assertEqual(call.kwargs["filters"], {"farmer": "FARM-001"})
            self.assertEqual(call.kwargs["limit_page_length"], 0)

    def test_operations_does_not_query_without_portal_access(self):
        with patch.object(
            operations_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(frappe, "get_list") as get_list:
            with self.assertRaises(frappe.PermissionError):
                operations_page.get_context(frappe._dict())
        get_list.assert_not_called()

    def test_assignment_values_and_fixed_fields(self):
        edits = {"start_date": "2026-01-01", "end_date": "", "assigned_roles": "Field", "status": "Active"}
        self.assertIsNone(_assignment_values(edits)["end_date"])
        for invalid in (
            {"start_date": ""}, {"start_date": "invalid"}, {"end_date": "invalid"}, {"status": "Other"},
            {"farmer": "F2"}, {"farm": "F2"}, {"worker": "W2"}, {"plot": "P2"},
            {"crop_cycle": "C2"}, {"custom_farm_worker_task": "[]"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(frappe.ValidationError):
                _assignment_values({**edits, **invalid})
        create = {**edits, "farm": "F1", "worker": "W1", "plot": "", "crop_cycle": ""}
        self.assertIsNone(_assignment_values(create, create=True)["plot"])

    def test_assignment_guard_preserves_tasks_and_payment_links(self):
        doc = frappe._dict(name="A1", docstatus=0, custom_farm_worker_task=[])
        with patch.object(frappe.db, "exists", return_value=False) as exists:
            self.assertTrue(is_task_free_portal_assignment(doc))
            self.assertEqual(exists.call_count, 3)
            self.assertFalse(is_task_free_portal_assignment(frappe._dict(name="A1", docstatus=0, custom_farm_worker_task=[{}])))
            self.assertFalse(is_task_free_portal_assignment(frappe._dict(name="A1", docstatus=2, custom_farm_worker_task=[])))
        for doctype in ("Purchase Invoice", "Purchase Invoice Item", "Farm Worker Payment Allocation"):
            with self.subTest(doctype=doctype), patch.object(
                frappe.db, "exists", side_effect=lambda name, filters: name == doctype
            ):
                self.assertFalse(is_task_free_portal_assignment(doc))
        with patch.object(frappe.db, "get_value", return_value=None) as get_value:
            self.assertTrue(is_task_free_portal_assignment(doc, for_update=True))
            self.assertEqual(get_value.call_count, 3)
            self.assertTrue(all(call.kwargs["for_update"] for call in get_value.call_args_list))

    def test_assignment_endpoints_enforce_post_permissions_and_write_guard(self):
        self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[create_portal_assignment]), {"POST"})
        self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[update_portal_assignment]), {"POST"})
        values = {
            "worker": "W1", "farm": "F1", "plot": "", "crop_cycle": "",
            "start_date": "2026-01-01", "end_date": "", "status": "Active", "assigned_roles": "",
        }
        worker = Mock(farmer="FARM-001", payment_type="Daily")
        farm = Mock(farmer="FARM-001", name="F1")
        farm.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "has_permission", return_value=True
        ), patch.object(frappe, "get_doc", side_effect=[worker, farm]), patch.object(frappe, "new_doc") as new_doc:
            with self.assertRaises(frappe.PermissionError):
                create_portal_assignment(values)
        farm.check_permission.assert_called_once_with("read")
        new_doc.assert_not_called()
        doc = Mock(farmer="FARM-001", modified="2026-01-01 10:00:00")
        doc.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "get_doc", return_value=doc
        ) as get_doc:
            with self.assertRaises(frappe.PermissionError):
                update_portal_assignment("A1", doc.modified, {})
        get_doc.assert_called_once_with("Farm Worker Assignment", "A1", for_update=True)
        doc.save.assert_not_called()
        doc.check_permission.side_effect = None
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "get_doc", return_value=doc
        ), patch("agritrace.agritrace.api.is_task_free_portal_assignment", return_value=False):
            with self.assertRaises(frappe.ValidationError):
                update_portal_assignment("A1", doc.modified, {})
        doc.save.assert_not_called()

    def test_daily_work_requires_assignment_write_permission(self):
        values = {"activity_type": "Weeding", "work_date": "2026-01-01", "quantity_worked": "1"}
        operations = (
            lambda: create_portal_daily_work("A1", "version", values),
            lambda: update_portal_daily_work("A1", "version", "T1", values),
            lambda: delete_portal_daily_work("A1", "version", "T1"),
        )
        for operation in operations:
            assignment = Mock(farmer="FARM-001")
            assignment.check_permission.side_effect = frappe.PermissionError
            with self.subTest(operation=operation), patch(
                "agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"
            ), patch.object(frappe, "get_roles", return_value=["Farmer"]), patch(
                "agritrace.agritrace.api.nowdate", return_value="2026-06-01"
            ), patch.object(frappe, "get_doc", return_value=assignment) as get_doc, self.assertRaises(
                frappe.PermissionError
            ):
                operation()
            assignment.check_permission.assert_called_once_with("write")
            get_doc.assert_called_once_with("Farm Worker Assignment", "A1")
            assignment.save.assert_not_called()

    def test_assignment_choices_are_farmer_scoped_and_exclude_retired_workers(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Operations",
        }
        def lists(doctype, **kwargs):
            return {
                "Agricultural Activity": [],
                "Farm Worker Assignment": [],
                "Farm": [frappe._dict(name="Farm A")],
                "Farm Worker": [
                    frappe._dict(name="Worker A", payment_type="Daily"),
                    frappe._dict(name="Legacy", payment_type="Per Task"),
                ],
                "Farm Plot": [
                    frappe._dict(name="Plot A", farm="Farm A", farmer="FARM-001"),
                    frappe._dict(name="Plot B", farm="Farm A", farmer="OTHER"),
                ],
                "Crop Cycle": [
                    frappe._dict(name="Cycle A", farm="Farm A", plot="Plot A"),
                    frappe._dict(name="Cycle B", farm="Farm A", plot="Plot B"),
                ],
            }[doctype]
        def permission(doctype, ptype, **kwargs):
            return not (doctype == "Agricultural Activity" and ptype == "create")
        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", side_effect=lists
        ) as get_list, patch.object(frappe, "has_permission", side_effect=permission), patch.object(
            frappe, "get_roles", return_value=[]
        ):
            context = frappe._dict()
            operations_page.get_context(context)
        self.assertEqual([worker.name for worker in context.available_assignment_workers], ["Worker A"])
        self.assertEqual([plot.name for plot in context.available_assignment_plots], ["Plot A"])
        self.assertEqual([cycle.name for cycle in context.available_assignment_cycles], ["Cycle A"])
        self.assertEqual(context.assignment_missing_choices, [])
        calls = {call.args[0]: call.kwargs for call in get_list.call_args_list}
        self.assertEqual(calls["Farm Worker"]["filters"], {"farmer": "FARM-001", "status": "Active"})
        self.assertEqual(calls["Crop Cycle"]["filters"]["farmer"], "FARM-001")

        def no_plot_permission(doctype, ptype, **kwargs):
            return doctype != "Farm Plot" and permission(doctype, ptype, **kwargs)
        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", side_effect=lists
        ), patch.object(frappe, "has_permission", side_effect=no_plot_permission), patch.object(
            frappe, "get_roles", return_value=[]
        ):
            context = frappe._dict()
            operations_page.get_context(context)
        self.assertFalse(context.can_select_assignment_plots)
        self.assertFalse(context.can_select_assignment_cycles)
        self.assertEqual(context.available_assignment_plots, [])
        self.assertEqual(context.available_assignment_cycles, [])

    def test_assignment_form_escapes_values_and_locks_links(self):
        root = Path(__file__).parents[1]
        env = Environment(loader=DictLoader({
            "operations.html": (root / "www/operations.html").read_text(),
            "templates/includes/assignment_form.html": (root / "templates/includes/assignment_form.html").read_text(),
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        assignment = frappe._dict(
            name='A"1', worker="W1", farm="F1", assigned_roles="<Role>",
            start_date="2026-01-01", status="Active", can_edit=True, modified="2026-01-01 10:00:00",
        )
        html = env.get_template("operations.html").render(
            activities=[], assignments=[assignment], reviewable_work={}, assignment_farms=[],
        )
        self.assertIn('data-assignment-name="A&#34;1"', html)
        self.assertIn("&lt;Role&gt;", html)
        self.assertNotIn('name="worker"', html)
        self.assertNotIn('name="farm"', html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[assignment], reviewable_work={}, assignment_farms=[],
            daily_work_assignments={assignment.name},
            daily_work_types=[frappe._dict(name='Work"<type>')],
        )
        self.assertIn('data-daily-work-form data-assignment-name="A&#34;1"', html)
        self.assertIn('Work&#34;&lt;type&gt;', html)
        self.assertNotIn('name="farmer_approved"', html)
        self.assertNotIn('name="amount_paid"', html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[assignment], reviewable_work={}, assignment_farms=[],
            daily_work_assignments={assignment.name},
            daily_work_types=[frappe._dict(name='Work"<type>')],
            correctable_daily_work={assignment.name: [frappe._dict(
                name='T"1', activity_type='Work"<type>', work_date="2026-01-01", quantity_worked=1,
            )]},
        )
        self.assertIn('data-task-name="T&#34;1"', html)
        self.assertIn('value="Work&#34;&lt;type&gt;" selected', html)
        self.assertIn("Remove unapproved work", html)
        self.assertNotIn('name="farmer_approved"', html)
        assignment.can_edit = False
        html = env.get_template("operations.html").render(
            activities=[], assignments=[assignment], reviewable_work={}, assignment_farms=[],
        )
        self.assertNotIn("data-assignment-form", html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[], reviewable_work={}, can_create_assignment=True,
            assignment_missing_access=[], assignment_missing_choices=[],
            available_assignment_workers=[frappe._dict(name="W1", worker_name="<Worker>")],
            available_assignment_farms=[frappe._dict(name="F1")],
            available_assignment_plots=[], available_assignment_cycles=[],
            assignment_worker_filter="W1",
        )
        self.assertIn("&lt;Worker&gt;", html)
        self.assertIn('value="W1" selected', html)
        self.assertIn("Create assignment", html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[], reviewable_work={}, can_create_assignment=True,
            assignment_missing_access=["Farm Worker"], assignment_missing_choices=[],
        )
        self.assertIn("Farm Worker", html)
        self.assertNotIn("data-assignment-form", html)

    def test_activity_values_validate_input_and_lock_links(self):
        values = {
            "activity_title": "Planting", "activity_date": "2026-03-01",
            "select_lplq": "Planned", "note": "",
        }
        self.assertEqual(_activity_values(values), values)
        for invalid in (
            {"activity_date": "invalid"}, {"select_lplq": "Unknown"}, {"activity_title": ""},
            {"farm": "Other Farm"}, {"crop_cycle": "Other Cycle"}, {"activity_type": "Other Type"},
            {"activity_worker": "[]"}, {"docstatus": "1"},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(frappe.ValidationError):
                _activity_values({**values, **invalid})

    def test_activity_endpoints_are_post_only_and_enforce_document_permissions(self):
        self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[create_portal_activity]), {"POST"})
        self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[update_portal_activity]), {"POST"})
        values = {
            "crop_cycle": "Cycle", "activity_type": "Type", "activity_title": "Planting",
            "activity_date": "2026-03-01", "select_lplq": "Planned", "note": "",
        }
        cycle = Mock(farmer="FARM-001", farm="Farm", plot="Plot")
        farm = Mock(farmer="FARM-001")
        plot = Mock(farmer="FARM-001", farm="Farm")
        activity_type = Mock()
        activity_type.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "has_permission", return_value=True
        ), patch.object(frappe, "get_doc", side_effect=[cycle, farm, plot, activity_type]), patch.object(
            frappe, "new_doc"
        ) as new_doc:
            with self.assertRaises(frappe.PermissionError):
                create_portal_activity(values)
        activity_type.check_permission.assert_called_once_with("read")
        new_doc.assert_not_called()

        doc = Mock(farmer="FARM-001", modified="2026-01-01 10:00:00")
        doc.check_permission.side_effect = frappe.PermissionError
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "get_doc", return_value=doc
        ) as get_doc:
            with self.assertRaises(frappe.PermissionError):
                update_portal_activity("ACT-1", doc.modified, {})
        get_doc.assert_called_once_with("Agricultural Activity", "ACT-1", for_update=True)
        doc.check_permission.assert_called_once_with("write")
        doc.save.assert_not_called()

        doc.check_permission.side_effect = None
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch.object(
            frappe, "get_doc", return_value=doc
        ), patch("agritrace.agritrace.api.is_basic_portal_activity", return_value=False):
            with self.assertRaises(frappe.ValidationError):
                update_portal_activity("ACT-1", doc.modified, {})
        doc.save.assert_not_called()

    def test_basic_activity_guard_rejects_children_submitted_and_stock_entries(self):
        doc = frappe._dict(
            name="ACT-1", docstatus=0, activity_worker=[], activity_input=[], custom_stock_entry=None,
        )
        with patch.object(frappe.db, "exists", return_value=False) as exists:
            self.assertTrue(is_basic_portal_activity(doc))
            exists.assert_called_once_with("Stock Entry", {"custom_agricultural_activity": "ACT-1"})
            for changes in ({"docstatus": 1}, {"docstatus": 2}, {"activity_worker": [{}]},
                            {"activity_input": [{}]}, {"custom_stock_entry": "STE-1"}):
                with self.subTest(changes=changes):
                    self.assertFalse(is_basic_portal_activity(frappe._dict({**doc, **changes})))
        with patch.object(frappe.db, "exists", return_value="STE-1"):
            self.assertFalse(is_basic_portal_activity(doc))

    def test_operations_create_choices_and_edit_permissions(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Operations",
        }
        activity = frappe._dict(name="A1", farm="Farm A", docstatus=0)
        doc = frappe._dict(name="A1", docstatus=0, activity_input=[], activity_worker=[])
        def lists(doctype, **kwargs):
            return {
                "Agricultural Activity": [activity],
                "Farm Worker Assignment": [],
                "Farm": [frappe._dict(name="Farm A")],
                "Farm Plot": [frappe._dict(name="Plot A", farm="Farm A", farmer="FARM-001")],
                "Crop Cycle": [
                    frappe._dict(name="Cycle A", farm="Farm A", plot="Plot A"),
                    frappe._dict(name="Cycle B", farm="Farm A", plot="Other"),
                ],
                "Farm Activity Type": [frappe._dict(name="Planting")],
            }[doctype]
        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", side_effect=lists
        ) as get_list, patch.object(
            frappe, "has_permission",
            side_effect=lambda doctype, ptype, **kwargs: not (doctype == "Farm Worker Assignment" and ptype == "create"),
        ), patch.object(
            frappe, "get_roles", return_value=[]
        ), patch.object(frappe, "get_doc", return_value=doc), patch.object(frappe.db, "exists", return_value=False):
            context = frappe._dict()
            operations_page.get_context(context)
        self.assertTrue(activity.can_edit)
        self.assertEqual([cycle.name for cycle in context.available_activity_cycles], ["Cycle A"])
        self.assertEqual(context.activity_missing_choices, [])
        calls = {call.args[0]: call.kwargs for call in get_list.call_args_list}
        self.assertEqual(calls["Crop Cycle"]["filters"]["farmer"], "FARM-001")
        self.assertEqual(calls["Farm Activity Type"]["filters"], {"is_active": 1})

        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "get_list", return_value=[]
        ), patch.object(frappe, "get_roles", return_value=[]), patch.object(
            frappe, "has_permission",
            side_effect=lambda doctype, ptype, **kwargs: doctype != "Crop Cycle"
            and not (doctype == "Farm Worker Assignment" and ptype == "create"),
        ):
            context = frappe._dict()
            operations_page.get_context(context)
        self.assertEqual(context.activity_missing_access, ["Crop Cycle"])

    def test_activity_form_hides_fixed_links_and_escapes_values(self):
        root = Path(__file__).parents[1]
        env = Environment(loader=DictLoader({
            "operations.html": (root / "www/operations.html").read_text(),
            "templates/includes/activity_form.html": (root / "templates/includes/activity_form.html").read_text(),
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        activity = frappe._dict(
            name="ACT-1", activity_title="<Title>", note="<Note>", docstatus=0,
            modified="2026-01-01 10:00:00", can_edit=True,
        )
        html = env.get_template("operations.html").render(
            activities=[activity], assignments=[], reviewable_work={}, activity_farms=[],
        )
        self.assertIn("&lt;Title&gt;", html)
        self.assertIn("&lt;Note&gt;", html)
        self.assertIn('data-activity-name="ACT-1"', html)
        self.assertNotIn('name="crop_cycle"', html)
        self.assertNotIn('name="activity_type"', html)
        activity.can_edit = False
        html = env.get_template("operations.html").render(
            activities=[activity], assignments=[], reviewable_work={}, activity_farms=[],
        )
        self.assertNotIn("data-activity-form", html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[], reviewable_work={}, can_create_activity=True,
            activity_missing_access=[], activity_missing_choices=[],
            available_activity_cycles=[frappe._dict(name='Cycle "A"', farm="Farm", plot="Plot")],
            available_activity_types=[frappe._dict(name="<Planting>")],
        )
        self.assertIn('value="Cycle &#34;A&#34;"', html)
        self.assertIn("&lt;Planting&gt;", html)
        self.assertIn("Create draft activity", html)
        html = env.get_template("operations.html").render(
            activities=[], assignments=[], reviewable_work={}, can_create_activity=True,
            activity_missing_access=[], activity_missing_choices=["active Farm Activity Type"],
        )
        self.assertIn("active Farm Activity Type", html)
        self.assertNotIn("data-activity-form", html)

    def test_workers_lists_farmer_scoped_records_including_unassigned(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Workers",
        }
        workers = [frappe._dict(name="W1"), frappe._dict(name="W2")]
        context = frappe._dict()
        with patch.object(workers_page, "get_farmer_portal_context", return_value=portal) as access, patch.object(
            frappe, "has_permission", return_value=True
        ), patch.object(frappe, "get_list", return_value=workers) as get_list:
            workers_page.get_context(context)
        access.assert_called_once_with("/workers", "Workers")
        self.assertEqual(context.workers, workers)
        self.assertTrue(context.can_view_assignments)
        self.assertEqual(context.no_cache, 1)
        self.assertEqual(get_list.call_args.args, ("Farm Worker",))
        self.assertEqual(get_list.call_args.kwargs["filters"], {"farmer": "FARM-001"})
        self.assertEqual(get_list.call_args.kwargs["limit_page_length"], 0)

    def test_workers_distinguishes_unavailable_from_empty_and_respects_assignment_access(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Workers",
        }
        with patch.object(workers_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "has_permission", return_value=False
        ), patch.object(frappe, "get_list") as get_list:
            context = frappe._dict()
            workers_page.get_context(context)
            self.assertIsNone(context.workers)
            get_list.assert_not_called()

        with patch.object(workers_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "has_permission", side_effect=lambda doctype, permission: doctype == "Farm Worker"
        ), patch.object(frappe, "get_list", return_value=[frappe._dict(name="W1")]):
            context = frappe._dict()
            workers_page.get_context(context)
            self.assertFalse(context.can_view_assignments)

        with patch.object(workers_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe, "has_permission", return_value=True
        ), patch.object(frappe, "get_list", return_value=[]):
            context = frappe._dict()
            workers_page.get_context(context)
            self.assertEqual(context.workers, [])

    def test_workers_rejects_unlinked_user_before_querying(self):
        with patch.object(workers_page, "get_farmer_portal_context", side_effect=frappe.PermissionError), patch.object(
            frappe, "get_list"
        ) as get_list:
            with self.assertRaises(frappe.PermissionError):
                workers_page.get_context(frappe._dict())
        get_list.assert_not_called()

    def test_worker_template_escapes_names_and_encodes_assignment_links(self):
        source = (Path(__file__).resolve().parents[1] / "www" / "workers.html").read_text()
        env = Environment(loader=DictLoader({
            "workers.html": source,
            "templates/web.html": "{% block head_include %}{% endblock %}{% block body_include %}{% endblock %}{% block page_content %}{% endblock %}",
            "templates/includes/site_header.html": "",
            "templates/includes/site_footer.html": "",
        }))
        html = env.get_template("workers.html").render(
            workers=[frappe._dict(name="A&B", worker_name="<script>", status="Active", payment_type="Daily")],
            can_view_assignments=True,
        )
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script></script>", html)
        self.assertIn("/operations?worker=A%26B#assignment-directory-title", html)

    def test_operations_worker_filter_is_farmer_scoped_and_validated(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Operations",
        }
        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe.local, "form_dict", frappe._dict(worker="Worker & Co")
        ), patch.object(frappe, "get_list", side_effect=[[], []]) as get_list, patch.object(
            frappe, "get_roles", return_value=[]
        ), patch.object(frappe, "has_permission", return_value=False):
            context = frappe._dict()
            operations_page.get_context(context)
        self.assertEqual(context.assignment_worker_filter, "Worker & Co")
        self.assertEqual(get_list.call_args_list[0].kwargs["filters"], {"farmer": "FARM-001"})
        self.assertEqual(get_list.call_args_list[1].kwargs["filters"], {
            "farmer": "FARM-001", "worker": "Worker & Co",
        })

        with patch.object(operations_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe.local, "form_dict", frappe._dict(worker=["bad"])
        ), patch.object(frappe, "get_list") as get_list:
            with self.assertRaises(frappe.ValidationError):
                operations_page.get_context(frappe._dict())
            get_list.assert_not_called()

    def test_financials_lists_all_accessible_records_without_currency_totals(self):
        portal_context = {
            "current_user": "farmer@example.com",
            "current_farmer": "FARM-001",
            "farmer_name": "Farmer One",
            "page_title": "Financials",
        }
        incomes = [
            frappe._dict(
                name=f"I-{i}", farm="Farm A", crop_cycle=None, income_date=date(2026, 1, 1),
                income_category="Crop Sales", amount=10, payment_method=None,
            ) for i in range(25)
        ]
        expenses = [
            frappe._dict(
                name="E-1", farm="Farm B", crop_cycle="Cycle B", expense_date=date(2026, 2, 1),
                expense_category="Seeds", amount=0, payment_method="Cash",
            )
        ]
        context = frappe._dict()
        with patch.object(
            financials_page, "get_farmer_portal_context", return_value=portal_context
        ) as access, patch.object(frappe, "get_list", side_effect=[incomes, expenses]) as get_list:
            financials_page.get_context(context)

        access.assert_called_once_with("/financials", "Financials")
        self.assertEqual((context.income_count, context.expense_count), (25, 1))
        self.assertEqual(context.records[0]["name"], "E-1")
        self.assertEqual(context.records[0]["amount"], 0)
        self.assertEqual(context.record_farms, ["Farm A", "Farm B"])
        self.assertEqual(context.no_cache, 1)
        self.assertEqual([call.args[0] for call in get_list.call_args_list], ["Farm Income", "Farm Expense"])
        for call in get_list.call_args_list:
            self.assertEqual(call.kwargs["filters"], {"farmer": "FARM-001"})
            self.assertEqual(call.kwargs["limit_page_length"], 0)

    def test_financials_does_not_query_without_portal_access(self):
        with patch.object(
            financials_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(frappe, "get_list") as get_list:
            with self.assertRaises(frappe.PermissionError):
                financials_page.get_context(frappe._dict())
        get_list.assert_not_called()

    def test_financials_does_not_hide_expense_permission_errors(self):
        portal_context = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Financials",
        }
        with patch.object(
            financials_page, "get_farmer_portal_context", return_value=portal_context
        ), patch.object(frappe, "get_list", side_effect=[[], frappe.PermissionError]):
            with self.assertRaises(frappe.PermissionError):
                financials_page.get_context(frappe._dict())

    def test_inventory_shows_only_accessible_stock_in_owned_warehouses(self):
        portal_context = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Inventory",
        }
        warehouses = {
            "WH-1": frappe._dict(name="WH-1", custom_farm="Farm A", custom_farmer="FARM-001"),
            "WH-2": frappe._dict(name="WH-2", custom_farm="Farm B", custom_farmer="OTHER"),
        }
        bins = [
            frappe._dict(warehouse="WH-1", item_code="SEED", actual_qty=0, stock_uom="Kg"),
            frappe._dict(warehouse="WH-1", item_code="HIDDEN", actual_qty=2, stock_uom="Kg"),
            frappe._dict(warehouse="WH-2", item_code="SEED", actual_qty=9, stock_uom="Kg"),
        ]
        context = frappe._dict()
        with patch.object(
            inventory_page, "get_farmer_portal_context", return_value=portal_context
        ), patch.object(
            inventory_page, "get_consistently_owned_warehouses", return_value=warehouses
        ) as owned, patch.object(frappe, "has_permission", return_value=True), patch.object(
            frappe, "get_list", side_effect=[bins, [frappe._dict(name="SEED", item_name="Seeds")]]
        ) as get_list:
            inventory_page.get_context(context)

        self.assertEqual(owned.call_args.args[0]["custom_farmer"], "FARM-001")
        self.assertEqual([row.name for row in context.warehouses], ["WH-1"])
        self.assertEqual(len(context.stock), 1)
        self.assertEqual(context.stock[0]["actual_qty"], 0)
        self.assertEqual(context.stock[0]["stock_uom"], "Kg")
        self.assertEqual(context.stock_farms, ["Farm A"])
        self.assertEqual(context.no_cache, 1)
        self.assertEqual(get_list.call_args_list[0].kwargs["filters"]["warehouse"], ["in", ["WH-1"]])
        self.assertEqual(set(get_list.call_args_list[1].kwargs["filters"]["name"][1]), {"SEED", "HIDDEN"})
        self.assertTrue(all(call.kwargs["limit_page_length"] == 0 for call in get_list.call_args_list))

    def test_inventory_does_not_query_bins_without_permission_or_warehouses(self):
        portal_context = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Inventory",
        }
        warehouse = frappe._dict(name="WH-1", custom_farm="Farm A", custom_farmer="FARM-001")
        for can_read, warehouses in [(False, {"WH-1": warehouse}), (True, {})]:
            with self.subTest(can_read=can_read, warehouses=bool(warehouses)), patch.object(
                inventory_page, "get_farmer_portal_context", return_value=portal_context
            ), patch.object(
                inventory_page, "get_consistently_owned_warehouses", return_value=warehouses
            ), patch.object(frappe, "has_permission", return_value=can_read), patch.object(
                frappe, "get_list"
            ) as get_list:
                context = frappe._dict()
                inventory_page.get_context(context)
                self.assertEqual(context.stock, [])
                self.assertEqual(context.can_view_stock, can_read)
                get_list.assert_not_called()

    def test_inventory_does_not_query_without_portal_access(self):
        with patch.object(
            inventory_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(inventory_page, "get_consistently_owned_warehouses") as warehouses:
            with self.assertRaises(frappe.PermissionError):
                inventory_page.get_context(frappe._dict())
        warehouses.assert_not_called()

    def test_reports_scope_dates_and_group_harvests_by_cycle_and_unit(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Reports",
        }
        cycles = [frappe._dict(status="Active"), frappe._dict(status=None)]
        harvests = [
            frappe._dict(farm="Farm A", crop_cycle="Cycle A", uom="kg", total_quantity=1.2),
            frappe._dict(farm="Farm A", crop_cycle="Cycle A", uom="kg", total_quantity=2.3),
            frappe._dict(farm="Farm A", crop_cycle="Cycle A", uom="box", total_quantity=4),
            frappe._dict(farm="Farm A", crop_cycle="Cycle B", uom=None, total_quantity=5),
            frappe._dict(farm="Farm B", crop_cycle="Cycle A", uom="kg", total_quantity=None),
        ]
        context = frappe._dict()
        with patch.object(reports_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe.local, "form_dict", frappe._dict(from_date="2026-01-01", to_date="2026-12-31")
        ), patch.object(frappe, "has_permission", return_value=True), patch.object(
            frappe, "get_list", side_effect=[cycles, harvests, [frappe._dict(name="I")], []]
        ) as get_list:
            reports_page.get_context(context)

        self.assertEqual(context.cycle_statuses, [("Active", 1), ("Not recorded", 1)])
        self.assertEqual((context.harvest_count, context.income_count, context.expense_count), (5, 1, 0))
        groups = {(g["farm"], g["crop_cycle"], g["uom"]): g for g in context.harvest_groups}
        self.assertEqual(groups[("Farm A", "Cycle A", "kg")]["total"], Decimal("3.5"))
        self.assertEqual(groups[("Farm A", "Cycle A", "box")]["total"], Decimal("4"))
        self.assertFalse(groups[("Farm A", "Cycle B", "")]["complete"])
        self.assertFalse(groups[("Farm B", "Cycle A", "kg")]["complete"])
        self.assertEqual(context.no_cache, 1)
        date_fields = ["planting_date", "harvest_date", "income_date", "expense_date"]
        for call, date_field in zip(get_list.call_args_list, date_fields, strict=True):
            filters = call.kwargs["filters"]
            self.assertIn(["farmer", "=", "FARM-001"], filters)
            self.assertIn([date_field, ">=", date(2026, 1, 1)], filters)
            self.assertIn([date_field, "<=", date(2026, 12, 31)], filters)
            self.assertEqual(call.kwargs["limit_page_length"], 0)
        self.assertIn(["docstatus", "=", 1], get_list.call_args_list[1].kwargs["filters"])

    def test_reports_distinguish_unavailable_data_from_empty_results(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Reports",
        }
        with patch.object(reports_page, "get_farmer_portal_context", return_value=portal), patch.object(
            frappe.local, "form_dict", frappe._dict()
        ), patch.object(
            frappe, "has_permission", side_effect=lambda doctype, permission: doctype == "Crop Cycle"
        ), patch.object(frappe, "get_list", return_value=[]) as get_list:
            context = frappe._dict()
            reports_page.get_context(context)
        self.assertEqual(context.cycle_count, 0)
        self.assertIsNone(context.harvest_count)
        self.assertIsNone(context.income_count)
        self.assertIsNone(context.expense_count)
        get_list.assert_called_once()

    def test_reports_reject_invalid_dates_and_unauthorized_access_before_querying(self):
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Reports",
        }
        for dates in [
            {"from_date": "invalid"},
            {"from_date": "20260101"},
            {"from_date": "2026-02-01", "to_date": "2026-01-01"},
        ]:
            with self.subTest(dates=dates), patch.object(
                reports_page, "get_farmer_portal_context", return_value=portal
            ), patch.object(frappe.local, "form_dict", frappe._dict(dates)), patch.object(
                frappe, "get_list"
            ) as get_list:
                with self.assertRaises(frappe.ValidationError):
                    reports_page.get_context(frappe._dict())
                get_list.assert_not_called()
        with patch.object(
            reports_page, "get_farmer_portal_context", side_effect=frappe.PermissionError
        ), patch.object(frappe, "get_list") as get_list:
            with self.assertRaises(frappe.PermissionError):
                reports_page.get_context(frappe._dict())
            get_list.assert_not_called()

    def test_daily_work_review_excludes_ineligible_dates_and_workers(self):
        rows = [
            frappe._dict(name="A1", worker="W1", status="Active"),
            frappe._dict(name="A2", worker="W2", status="Active"),
            frappe._dict(name="A3", worker="W1", status="Completed"),
        ]
        worker = frappe._dict(name="W1", status="Active", payment_type="Daily", custom_employee="EMP-1")
        assignment = Mock(
            farmer="FARM-001", worker="W1", status="Active",
            start_date="2026-01-01", end_date="2026-12-31",
        )
        assignment.has_permission.return_value = True
        assignment.get.return_value = [
            frappe._dict(work_date="2026-06-01", completion_status="Complete", farmer_approved=0, activity_type="Planting"),
            frappe._dict(work_date="2026-06-02", completion_status="Complete", farmer_approved=1, activity_type="Weeding"),
            frappe._dict(work_date="2026-06-02", completion_status="Complete", farmer_approved=0, activity_type="Harvesting"),
            frappe._dict(work_date="2026-07-01", completion_status="Complete", farmer_approved=0, activity_type="Future"),
            frappe._dict(work_date="2026-06-03", completion_status="In Progress", farmer_approved=0, activity_type="Incomplete"),
        ]
        with patch.object(frappe, "get_list", return_value=[worker]) as get_list, patch.object(
            frappe, "get_doc", return_value=assignment
        ) as get_doc, patch.object(operations_page, "nowdate", return_value="2026-06-30"):
            result = operations_page.get_reviewable_daily_work(rows, "FARM-001")

        self.assertEqual(result, {"A1": [{"date": "2026-06-01", "tasks": ["Planting"]}]})
        self.assertEqual(get_list.call_args.kwargs["filters"]["farmer"], "FARM-001")
        get_doc.assert_called_once_with("Farm Worker Assignment", "A1")
        assignment.check_permission.assert_called_once_with("read")
        assignment.has_permission.assert_called_once_with("write")

    def test_daily_work_review_requires_current_owner_and_write_permission(self):
        rows = [
            frappe._dict(name="A1", worker="W1", status="Active"),
            frappe._dict(name="A2", worker="W1", status="Active"),
        ]
        worker = frappe._dict(name="W1", status="Active", payment_type="Daily", custom_employee="EMP-1")
        other_owner = Mock(farmer="FARM-002", worker="W1", status="Active")
        no_write = Mock(farmer="FARM-001", worker="W1", status="Active")
        no_write.has_permission.return_value = False
        with patch.object(frappe, "get_list", return_value=[worker]), patch.object(
            frappe, "get_doc", side_effect=[other_owner, no_write]
        ), patch.object(operations_page, "nowdate", return_value="2026-06-30"):
            result = operations_page.get_reviewable_daily_work(rows, "FARM-001")
        self.assertEqual(result, {})
        other_owner.get.assert_not_called()
        no_write.get.assert_not_called()

    def test_dashboard_summary_uses_permission_aware_farmer_scoped_queries(self):
        def get_records(doctype, **kwargs):
            self.assertEqual(kwargs["filters"]["farmer"], "FARM-001")
            if kwargs["fields"] == [{"COUNT": "name", "as": "total"}]:
                return [frappe._dict(total=7 if doctype == "Farm" else 0)]
            return [frappe._dict(name=f"{doctype}-1")]

        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch(
            "agritrace.agritrace.api.nowdate", return_value="2026-06-30"
        ), patch.object(frappe, "has_permission", return_value=True), patch.object(
            frappe, "get_list", side_effect=get_records
        ) as get_list, patch.object(frappe, "get_all") as get_all, patch.object(
            frappe.db, "get_value", return_value="Farmer One"
        ):
            payload = get_farmer_dashboard_summary()

        self.assertEqual(payload["metrics"]["farm_count"], 7)
        self.assertEqual(payload["metrics"]["income_count"], 0)
        self.assertNotIn("income_total", payload["metrics"])
        self.assertNotIn("expense_total", payload["metrics"])
        self.assertEqual(len(payload["farms"]), 1)
        get_all.assert_not_called()
        calls = {call.args[0]: call for call in get_list.call_args_list if call.kwargs["fields"] == [
            {"COUNT": "name", "as": "total"}
        ]}
        self.assertEqual(calls["Farm"].kwargs["filters"]["status"], "Active")
        for doctype, field in [("Farm Income", "income_date"), ("Farm Expense", "expense_date")]:
            self.assertEqual(
                calls[doctype].kwargs["filters"][field],
                ["between", [date(2026, 1, 1), date(2026, 6, 30)]],
            )
        harvest_list = next(
            call for call in get_list.call_args_list
            if call.args[0] == "Harvest Record" and call.kwargs["fields"] != [{"COUNT": "name", "as": "total"}]
        )
        self.assertIn("uom", harvest_list.kwargs["fields"])

    def test_dashboard_unreadable_data_is_unavailable_not_zero(self):
        def get_records(doctype, **kwargs):
            return [frappe._dict(total=0)] if kwargs["fields"] == [{"COUNT": "name", "as": "total"}] else []

        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch(
            "agritrace.agritrace.api.nowdate", return_value="2026-06-30"
        ), patch.object(
            frappe, "has_permission", side_effect=lambda doctype, permission: doctype == "Crop Cycle"
        ), patch.object(frappe, "get_list", side_effect=get_records) as get_list, patch.object(
            frappe.db, "get_value", return_value="Farmer One"
        ):
            payload = get_farmer_dashboard_summary()
        self.assertIsNone(payload["farms"])
        self.assertIsNone(payload["recent_activity"])
        self.assertIsNone(payload["metrics"]["income_count"])
        self.assertIsNone(payload["metrics"]["harvest_count"])
        self.assertEqual(payload["metrics"]["crop_cycle_count"], 0)
        self.assertIsNone(payload["upcoming_activities"])
        self.assertEqual(payload["upcoming_harvests"], [])
        self.assertEqual(get_list.call_count, 2)
        self.assertTrue(all(call.args[0] == "Crop Cycle" for call in get_list.call_args_list))

    def test_dashboard_harvest_dates_are_unavailable_without_crop_cycle_read_permission(self):
        def get_records(doctype, **kwargs):
            return [frappe._dict(total=0)] if kwargs["fields"] == [{"COUNT": "name", "as": "total"}] else []

        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch(
            "agritrace.agritrace.api.nowdate", return_value="2026-06-30"
        ), patch.object(
            frappe, "has_permission", side_effect=lambda doctype, permission: doctype == "Agricultural Activity"
        ), patch.object(frappe, "get_list", side_effect=get_records) as get_list, patch.object(
            frappe.db, "get_value", return_value="Farmer One"
        ):
            payload = get_farmer_dashboard_summary()
        self.assertEqual(payload["upcoming_activities"], [])
        self.assertIsNone(payload["upcoming_harvests"])
        self.assertTrue(all(call.args[0] == "Agricultural Activity" for call in get_list.call_args_list))

    def test_dashboard_upcoming_queries_scope_dates_status_and_limit(self):
        activities = [frappe._dict(name="A1", activity_date=date(2026, 6, 30))]
        cycles = [frappe._dict(name="C1", expected_harvest_date=date(2026, 7, 1))]

        def get_records(doctype, **kwargs):
            if kwargs["fields"] == [{"COUNT": "name", "as": "total"}]:
                return [frappe._dict(total=0)]
            if doctype == "Agricultural Activity":
                return activities
            if doctype == "Crop Cycle":
                return cycles
            return []

        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", return_value="FARM-001"), patch(
            "agritrace.agritrace.api.nowdate", return_value="2026-06-30"
        ), patch.object(frappe, "has_permission", return_value=True), patch.object(
            frappe, "get_list", side_effect=get_records
        ) as get_list, patch.object(frappe.db, "get_value", return_value="Farmer One"):
            payload = get_farmer_dashboard_summary()

        self.assertEqual(payload["upcoming_activities"], activities)
        self.assertEqual(payload["upcoming_harvests"], cycles)
        upcoming = {
            call.args[0]: call.kwargs for call in get_list.call_args_list
            if call.args[0] in ("Agricultural Activity", "Crop Cycle")
            and call.kwargs["fields"] != [{"COUNT": "name", "as": "total"}]
        }
        activity = upcoming["Agricultural Activity"]
        cycle = upcoming["Crop Cycle"]
        self.assertEqual(activity["filters"], {
            "farmer": "FARM-001", "activity_date": [">=", date(2026, 6, 30)],
            "select_lplq": ["in", ["Planned", "In Progress"]], "docstatus": ["<", 2],
        })
        self.assertEqual(cycle["filters"], {
            "farmer": "FARM-001", "expected_harvest_date": [">=", date(2026, 6, 30)],
            "status": ["in", ["Planned", "Planted", "Growing", "Harvesting"]],
        })
        for kwargs, field in ((activity, "activity_date"), (cycle, "expected_harvest_date")):
            self.assertEqual(kwargs["order_by"], f"{field} asc, name asc")
            self.assertEqual(kwargs["limit_page_length"], 5)

    def test_dashboard_rejects_unlinked_user_before_reading_records(self):
        with patch("agritrace.agritrace.api._resolve_farmer_for_portal", side_effect=frappe.PermissionError), patch.object(
            frappe, "get_list"
        ) as get_list:
            with self.assertRaises(frappe.PermissionError):
                get_farmer_dashboard_summary()
        get_list.assert_not_called()

    def test_dashboard_controller_is_discoverable_and_disables_cache(self):
        page = TemplatePage("farmer-dashboard")
        page.set_pymodule()
        self.assertEqual(page.pymodule_name, "agritrace.www.farmer_dashboard")
        portal = {
            "current_user": "farmer@example.com", "current_farmer": "FARM-001",
            "farmer_name": "Farmer One", "page_title": "Farmer Dashboard",
        }
        with patch.object(dashboard_page, "get_farmer_portal_context", return_value=portal) as access:
            context = frappe._dict()
            dashboard_page.get_context(context)
        access.assert_called_once_with("/farmer-dashboard", "Farmer Dashboard")
        self.assertEqual(context.no_cache, 1)


class TestWorkersPortalIntegration(IntegrationTestCase):
    def test_worker_directory_and_assignments_are_scoped_to_linked_farmer(self):
        suffix = frappe.generate_hash(length=8)
        role = f"Worker Test Reader {suffix}"
        frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        from frappe.permissions import add_permission

        for doctype in ("Farm Worker", "Farm Worker Assignment", "Agricultural Activity"):
            add_permission(doctype, role, ptype="read")
            frappe.clear_cache(doctype=doctype)

        def make_user(index):
            user = frappe.get_doc({
                "doctype": "User", "email": f"worker-portal-{suffix}-{index}@example.com",
                "first_name": f"Portal Test {index}", "send_welcome_email": 0,
                "roles": [{"role": "Farmer"}, {"role": role}],
            }).insert(ignore_permissions=True)
            return user.name

        def make_farmer(user, index):
            frappe.set_user(user)
            return frappe.get_doc({
                "doctype": "Farmer", "farmer_name": f"Portal Farmer {suffix} {index}",
                "user_account": user, "phone_number": "0000000000",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True).name

        try:
            user_one, user_two, unlinked = (make_user(index) for index in (1, 2, 3))
            farmer_one = make_farmer(user_one, 1)
            farmer_two = make_farmer(user_two, 2)
            frappe.set_user("Administrator")
            workers = [
                frappe.get_doc({
                    "doctype": "Farm Worker", "worker_name": f"Portal Worker {suffix} {index}",
                    "farmer": farmer, "status": "Active", "payment_type": "",
                }).insert(ignore_permissions=True)
                for index, farmer in ((1, farmer_one), (2, farmer_one), (3, farmer_two))
            ]
            farm = frappe.get_doc({
                "doctype": "Farm", "farm_name": f"Portal Farm {suffix}", "farm_code": f"F-{suffix}",
                "farmer": farmer_one, "location": "Test", "total_size": 1,
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True)
            assignment = frappe.get_doc({
                "doctype": "Farm Worker Assignment", "farmer": farmer_one,
                "worker": workers[0].name, "farm": farm.name, "start_date": "2026-01-01",
            }).insert(ignore_permissions=True)

            frappe.set_user(user_one)
            context = frappe._dict()
            workers_page.get_context(context)
            self.assertEqual({worker.name for worker in context.workers}, {workers[0].name, workers[1].name})
            self.assertTrue(context.can_view_assignments)
            with patch.object(frappe.local, "form_dict", frappe._dict(worker=workers[0].name)):
                context = frappe._dict()
                operations_page.get_context(context)
            self.assertEqual([row.name for row in context.assignments], [assignment.name])
            with patch.object(frappe.local, "form_dict", frappe._dict(worker=workers[2].name)):
                context = frappe._dict()
                operations_page.get_context(context)
            self.assertEqual(context.assignments, [])

            frappe.set_user(user_two)
            context = frappe._dict()
            workers_page.get_context(context)
            self.assertEqual([worker.name for worker in context.workers], [workers[2].name])

            frappe.set_user(unlinked)
            with self.assertRaises(frappe.PermissionError):
                workers_page.get_context(frappe._dict())
        finally:
            frappe.set_user("Administrator")


class TestFarmPortalIntegration(IntegrationTestCase):
    def test_create_edit_ownership_permissions_and_stale_changes(self):
        from frappe.permissions import add_permission

        suffix = frappe.generate_hash(length=8)
        role = f"Farm Portal Test {suffix}"
        frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        permission = add_permission("Farm", role, ptype="read")
        frappe.db.set_value("Custom DocPerm", permission, {"create": 1, "write": 1})
        reader_role = f"Farm Portal Reader {suffix}"
        frappe.get_doc({"doctype": "Role", "role_name": reader_role}).insert(ignore_permissions=True)
        add_permission("Farm", reader_role, ptype="read")
        frappe.clear_cache(doctype="Farm")

        def make_farmer(index, assigned_role):
            frappe.set_user("Administrator")
            user = frappe.get_doc({
                "doctype": "User", "email": f"farm-portal-{suffix}-{index}@example.com",
                "first_name": f"Farm Portal {index}", "send_welcome_email": 0,
                "roles": [{"role": "Farmer"}, {"role": assigned_role}],
            }).insert(ignore_permissions=True).name
            frappe.set_user(user)
            farmer = frappe.get_doc({
                "doctype": "Farmer", "farmer_name": f"Farm Portal Farmer {suffix} {index}",
                "user_account": user, "phone_number": "0000000000",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True).name
            return user, farmer

        try:
            user_one, farmer_one = make_farmer(1, role)
            user_two, _farmer_two = make_farmer(2, role)
            reader, reader_farmer = make_farmer(3, reader_role)
            frappe.set_user(user_one)
            values = {
                "farm_name": f"Portal Farm {suffix}", "farm_code": f"FP-{suffix}",
                "location": "North", "district": "", "region": "", "total_size": "2",
                "area_unit": "Acre", "ownership_type": "", "registration_date": "2026-01-01",
                "status": "Active",
            }
            with self.assertRaises(frappe.ValidationError):
                create_portal_farm({**values, "farmer": "other"})
            with self.assertRaises(frappe.ValidationError):
                create_portal_farm({**values, "total_size": "0"})
            result = create_portal_farm(values)
            doc = frappe.get_doc("Farm", result["name"])
            self.assertEqual(doc.farmer, farmer_one)
            original_modified = str(doc.modified)
            edits = {key: value for key, value in values.items() if key != "farm_name"}
            edits["location"] = "South"
            update_portal_farm(doc.name, original_modified, edits)
            self.assertEqual(frappe.db.get_value("Farm", doc.name, "location"), "South")
            with self.assertRaises(frappe.ValidationError):
                update_portal_farm(doc.name, original_modified, edits)
            with self.assertRaises(frappe.ValidationError):
                update_portal_farm(doc.name, str(frappe.get_doc("Farm", doc.name).modified), {
                    **edits, "farm_name": "Renamed",
                })
            frappe.set_user(user_two)
            with self.assertRaises(frappe.PermissionError):
                update_portal_farm(doc.name, original_modified, edits)
            frappe.set_user("Administrator")
            reader_farm = frappe.get_doc({
                "doctype": "Farm", **values, "farm_name": f"Reader Farm {suffix}",
                "farm_code": f"FR-{suffix}", "farmer": reader_farmer, "total_size": 2,
            }).insert()
            frappe.set_user(reader)
            read_only = frappe._dict(read=1, write=0, create=0, if_owner={}, has_if_owner_enabled=0)
            with patch("frappe.permissions.get_role_permissions", return_value=read_only):
                with self.assertRaises(frappe.PermissionError):
                    create_portal_farm({**values, "farm_name": f"Denied Farm {suffix}"})
                with self.assertRaises(frappe.PermissionError):
                    update_portal_farm(reader_farm.name, str(reader_farm.modified), edits)
        finally:
            frappe.set_user("Administrator")
            frappe.clear_cache(doctype="Farm")


class TestCropCyclePortalIntegration(IntegrationTestCase):
    def test_create_edit_permissions_relationships_and_validation(self):
        from frappe.permissions import add_permission

        suffix = frappe.generate_hash(length=8)
        role = f"Cycle Portal Test {suffix}"
        doctypes = ("Farm", "Farm Plot", "Crop", "Agricultural Season", "Crop Cycle")
        frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        for doctype in doctypes:
            permission = add_permission(doctype, role, ptype="read")
            if doctype == "Crop Cycle":
                frappe.db.set_value("Custom DocPerm", permission, {"create": 1, "write": 1})
            frappe.clear_cache(doctype=doctype)

        def make_farmer(index):
            frappe.set_user("Administrator")
            user = frappe.get_doc({
                "doctype": "User", "email": f"cycle-portal-{suffix}-{index}@example.com",
                "first_name": f"Cycle Portal {index}", "send_welcome_email": 0,
                "roles": [{"role": "Farmer"}, {"role": role}],
            }).insert(ignore_permissions=True).name
            frappe.set_user(user)
            farmer = frappe.get_doc({
                "doctype": "Farmer", "farmer_name": f"Cycle Farmer {suffix} {index}",
                "user_account": user, "phone_number": "0000000000",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True).name
            frappe.set_user("Administrator")
            farm = frappe.get_doc({
                "doctype": "Farm", "farm_name": f"Cycle Farm {suffix} {index}",
                "farm_code": f"CF-{suffix}-{index}", "farmer": farmer, "location": "Test",
                "total_size": 5, "area_unit": "Acre",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True)
            plot = frappe.get_doc({
                "doctype": "Farm Plot", "plot_name": f"Cycle Plot {suffix} {index}",
                "plot_code": f"CP-{suffix}-{index}", "farm": farm.name, "farmer": farmer,
                "plot_size": 1, "area_unit": "Acre", "status": "Active",
            }).insert(ignore_permissions=True)
            season = frappe.get_doc({
                "doctype": "Agricultural Season", "season_name": f"Cycle Season {suffix} {index}",
                "farmer": farmer, "start_date": "2026-01-01", "end_date": "2026-12-31",
                "status": "Planned",
            }).insert(ignore_permissions=True)
            return user, farmer, farm, plot, season

        try:
            user, farmer, farm, plot, season = make_farmer(1)
            other_user, _other_farmer, other_farm, other_plot, other_season = make_farmer(2)
            crop = frappe.get_doc({
                "doctype": "Crop", "crop_name": f"Cycle Crop {suffix}", "default_unit": "Nos",
                "crop_category": "Other", "is_active": 1,
            }).insert(ignore_permissions=True)
            values = {
                "crop_cycle_name": f"Cycle {suffix}", "farm": farm.name, "plot": plot.name,
                "crop": crop.name, "agricultural_season": season.name,
                "planting_date": "2026-02-01", "expected_harvest_date": "2026-03-01",
                "actual_harvest_date": "", "status": "Planned",
                "cultivated_area": "1.5", "cultivated_area_unit": "Acre", "notes": "Initial",
            }
            frappe.set_user(user)
            context = frappe._dict()
            crop_planning_page.get_context(context)
            self.assertIn(farm.name, [item.name for item in context.available_farms])
            self.assertNotIn(other_farm.name, [item.name for item in context.available_farms])
            self.assertNotIn(other_plot.name, [item.name for item in context.available_plots])
            self.assertNotIn(other_season.name, [item.name for item in context.available_seasons])
            for field, value in (("farm", other_farm.name), ("plot", other_plot.name),
                                 ("agricultural_season", other_season.name)):
                with self.subTest(field=field), self.assertRaises(frappe.PermissionError):
                    create_portal_crop_cycle({**values, field: value})
            for changes in (
                {"planting_date": "2025-12-31"},
                {"expected_harvest_date": "2026-01-01"},
                {"actual_harvest_date": "2026-02-10"},
                {"cultivated_area_unit": ""},
                {"cultivated_area": "-1"},
            ):
                with self.subTest(changes=changes), self.assertRaises(frappe.ValidationError):
                    create_portal_crop_cycle({**values, **changes})
            result = create_portal_crop_cycle(values)
            doc = frappe.get_doc("Crop Cycle", result["name"])
            self.assertEqual(doc.farmer, farmer)
            original_modified = str(doc.modified)
            edits = {key: value for key, value in values.items() if key not in {
                "crop_cycle_name", "farm", "plot", "crop", "agricultural_season",
            }}
            edits["notes"] = "Updated"
            update_portal_crop_cycle(doc.name, original_modified, edits)
            self.assertEqual(frappe.db.get_value("Crop Cycle", doc.name, "notes"), "Updated")
            with self.assertRaises(frappe.ValidationError):
                update_portal_crop_cycle(doc.name, original_modified, edits)
            current_modified = str(frappe.get_doc("Crop Cycle", doc.name).modified)
            with self.assertRaises(frappe.ValidationError):
                update_portal_crop_cycle(doc.name, current_modified, {**edits, "farm": farm.name})
            frappe.set_user(other_user)
            with self.assertRaises(frappe.PermissionError):
                update_portal_crop_cycle(doc.name, current_modified, edits)
            frappe.set_user(user)
            with patch.object(frappe, "has_permission", return_value=False):
                with self.assertRaises(frappe.PermissionError):
                    create_portal_crop_cycle({**values, "crop_cycle_name": f"Denied {suffix}"})
        finally:
            frappe.set_user("Administrator")
            for doctype in doctypes:
                frappe.clear_cache(doctype=doctype)


class TestActivityPortalIntegration(IntegrationTestCase):
    def test_basic_draft_create_edit_and_access(self):
        from frappe.permissions import add_permission

        suffix = frappe.generate_hash(length=8)
        role = f"Activity Portal Test {suffix}"
        doctypes = ("Farm", "Farm Plot", "Crop Cycle", "Farm Activity Type", "Agricultural Activity")
        frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        for doctype in doctypes:
            permission = add_permission(doctype, role, ptype="read")
            if doctype == "Agricultural Activity":
                frappe.db.set_value("Custom DocPerm", permission, {"create": 1, "write": 1})
            frappe.clear_cache(doctype=doctype)

        def make_farmer(index):
            frappe.set_user("Administrator")
            user = frappe.get_doc({
                "doctype": "User", "email": f"activity-portal-{suffix}-{index}@example.com",
                "first_name": f"Activity Portal {index}", "send_welcome_email": 0,
                "roles": [{"role": "Farmer"}, {"role": role}],
            }).insert(ignore_permissions=True).name
            frappe.set_user(user)
            farmer = frappe.get_doc({
                "doctype": "Farmer", "farmer_name": f"Activity Farmer {suffix} {index}",
                "user_account": user, "phone_number": "0000000000",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True).name
            frappe.set_user("Administrator")
            farm = frappe.get_doc({
                "doctype": "Farm", "farm_name": f"Activity Farm {suffix} {index}",
                "farm_code": f"AF-{suffix}-{index}", "farmer": farmer, "location": "Test",
                "total_size": 5, "area_unit": "Acre", "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True)
            plot = frappe.get_doc({
                "doctype": "Farm Plot", "plot_name": f"Activity Plot {suffix} {index}",
                "plot_code": f"AP-{suffix}-{index}", "farm": farm.name, "farmer": farmer,
                "plot_size": 1, "area_unit": "Acre", "status": "Active",
            }).insert(ignore_permissions=True)
            season = frappe.get_doc({
                "doctype": "Agricultural Season", "season_name": f"Activity Season {suffix} {index}",
                "farmer": farmer, "start_date": "2026-01-01", "end_date": "2026-12-31", "status": "Planned",
            }).insert(ignore_permissions=True)
            return user, farmer, farm, plot, season

        try:
            user, farmer, farm, plot, season = make_farmer(1)
            other_user, other_farmer, other_farm, other_plot, other_season = make_farmer(2)
            crop = frappe.get_doc({
                "doctype": "Crop", "crop_name": f"Activity Crop {suffix}", "default_unit": "Nos",
                "crop_category": "Other", "is_active": 1,
            }).insert(ignore_permissions=True)
            def make_cycle(index, cycle_farmer, cycle_farm, cycle_plot, cycle_season):
                return frappe.get_doc({
                    "doctype": "Crop Cycle", "crop_cycle_name": f"Activity Cycle {suffix} {index}",
                    "farmer": cycle_farmer, "farm": cycle_farm.name, "plot": cycle_plot.name,
                    "crop": crop.name, "agricultural_season": cycle_season.name,
                    "planting_date": "2026-02-01", "status": "Planned",
                }).insert(ignore_permissions=True)
            cycle = make_cycle(1, farmer, farm, plot, season)
            other_cycle = make_cycle(2, other_farmer, other_farm, other_plot, other_season)
            activity_type = frappe.get_doc({
                "doctype": "Farm Activity Type", "activity_type_name": f"Activity Type {suffix}",
                "is_active": 1, "wage_per_acre": 1,
            }).insert(ignore_permissions=True)
            values = {
                "crop_cycle": cycle.name, "activity_type": activity_type.name,
                "activity_title": "Preparing field", "activity_date": "2026-02-05",
                "select_lplq": "Planned", "note": "Initial",
            }
            frappe.set_user(user)
            context = frappe._dict()
            operations_page.get_context(context)
            self.assertIn(cycle.name, [item.name for item in context.available_activity_cycles])
            self.assertNotIn(other_cycle.name, [item.name for item in context.available_activity_cycles])
            with self.assertRaises(frappe.PermissionError):
                create_portal_activity({**values, "crop_cycle": other_cycle.name})
            with self.assertRaises(frappe.ValidationError):
                create_portal_activity({**values, "farmer": other_farmer})
            frappe.set_user("Administrator")
            frappe.db.set_value("Crop Cycle", cycle.name, "status", "Cancelled")
            frappe.set_user(user)
            with self.assertRaises(frappe.ValidationError):
                create_portal_activity(values)
            frappe.set_user("Administrator")
            frappe.db.set_value("Crop Cycle", cycle.name, "status", "Planned")
            frappe.db.set_value("Farm Activity Type", activity_type.name, "is_active", 0)
            frappe.set_user(user)
            with self.assertRaises(frappe.ValidationError):
                create_portal_activity(values)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Activity Type", activity_type.name, "is_active", 1)
            frappe.set_user(user)
            result = create_portal_activity(values)
            doc = frappe.get_doc("Agricultural Activity", result["name"])
            self.assertEqual((doc.farmer, doc.farm, doc.farm_plot, doc.docstatus), (farmer, farm.name, plot.name, 0))
            edits = {key: value for key, value in values.items() if key not in {"crop_cycle", "activity_type"}}
            edits["note"] = "Updated"
            original_modified = str(doc.modified)
            update_portal_activity(doc.name, original_modified, edits)
            self.assertEqual(frappe.db.get_value("Agricultural Activity", doc.name, "note"), "Updated")
            with self.assertRaises(frappe.ValidationError):
                update_portal_activity(doc.name, original_modified, edits)
            current_modified = str(frappe.get_doc("Agricultural Activity", doc.name).modified)
            with self.assertRaises(frappe.ValidationError):
                update_portal_activity(doc.name, current_modified, {**edits, "farm": farm.name})
            frappe.set_user(other_user)
            with self.assertRaises(frappe.PermissionError):
                update_portal_activity(doc.name, current_modified, edits)
            frappe.set_user(user)
            with patch.object(frappe, "has_permission", return_value=False):
                with self.assertRaises(frappe.PermissionError):
                    create_portal_activity(values)
            frappe.set_user("Administrator")
            frappe.db.set_value("Agricultural Activity", doc.name, "docstatus", 1, update_modified=False)
            frappe.set_user(user)
            with self.assertRaises(frappe.ValidationError):
                update_portal_activity(doc.name, current_modified, edits)
        finally:
            frappe.set_user("Administrator")
            for doctype in doctypes:
                frappe.clear_cache(doctype=doctype)


class TestAssignmentPortalIntegration(IntegrationTestCase):
    def test_create_edit_and_task_protection(self):
        from frappe.permissions import add_permission

        suffix = frappe.generate_hash(length=8)
        role = f"Assignment Portal Test {suffix}"
        doctypes = ("Farm", "Farm Plot", "Farm Worker", "Crop Cycle", "Agricultural Activity", "Farm Worker Assignment", "Farm Activity Type")
        frappe.get_doc({"doctype": "Role", "role_name": role}).insert(ignore_permissions=True)
        for doctype in doctypes:
            permission = add_permission(doctype, role, ptype="read")
            if doctype == "Farm Worker Assignment":
                frappe.db.set_value("Custom DocPerm", permission, {"create": 1, "write": 1})
            frappe.clear_cache(doctype=doctype)

        def make_farmer(index):
            frappe.set_user("Administrator")
            user = frappe.get_doc({
                "doctype": "User", "email": f"assignment-portal-{suffix}-{index}@example.com",
                "first_name": f"Assignment Portal {index}", "send_welcome_email": 0,
                "roles": [{"role": "Farmer"}, {"role": role}],
            }).insert(ignore_permissions=True).name
            frappe.set_user(user)
            farmer = frappe.get_doc({
                "doctype": "Farmer", "farmer_name": f"Assignment Farmer {suffix} {index}",
                "user_account": user, "phone_number": "0000000000",
                "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True).name
            frappe.set_user("Administrator")
            farm = frappe.get_doc({
                "doctype": "Farm", "farm_name": f"Assignment Farm {suffix} {index}",
                "farm_code": f"AF-{suffix}-{index}", "farmer": farmer, "location": "Test",
                "total_size": 5, "area_unit": "Acre", "registration_date": "2026-01-01", "status": "Active",
            }).insert(ignore_permissions=True)
            plot = frappe.get_doc({
                "doctype": "Farm Plot", "plot_name": f"Assignment Plot {suffix} {index}",
                "plot_code": f"AP-{suffix}-{index}", "farm": farm.name, "farmer": farmer,
                "plot_size": 1, "area_unit": "Acre", "status": "Active",
            }).insert(ignore_permissions=True)
            worker = frappe.get_doc({
                "doctype": "Farm Worker", "worker_name": f"Assignment Worker {suffix} {index}",
                "farmer": farmer, "status": "Active", "payment_type": "",
            }).insert(ignore_permissions=True)
            season = frappe.get_doc({
                "doctype": "Agricultural Season", "season_name": f"Assignment Season {suffix} {index}",
                "farmer": farmer, "start_date": "2026-01-01", "end_date": "2026-12-31", "status": "Planned",
            }).insert(ignore_permissions=True)
            return user, farmer, farm, plot, worker, season

        try:
            user, farmer, farm, plot, worker, season = make_farmer(1)
            other_user, other_farmer, other_farm, other_plot, other_worker, other_season = make_farmer(2)
            crop = frappe.get_doc({
                "doctype": "Crop", "crop_name": f"Assignment Crop {suffix}", "default_unit": "Nos",
                "crop_category": "Other", "is_active": 1,
            }).insert(ignore_permissions=True)
            def make_cycle(index, owner, cycle_farm, cycle_plot, cycle_season):
                return frappe.get_doc({
                    "doctype": "Crop Cycle", "crop_cycle_name": f"Assignment Cycle {suffix} {index}",
                    "farmer": owner, "farm": cycle_farm.name, "plot": cycle_plot.name,
                    "crop": crop.name, "agricultural_season": cycle_season.name,
                    "planting_date": "2026-02-01", "status": "Planned",
                }).insert(ignore_permissions=True)
            cycle = make_cycle(1, farmer, farm, plot, season)
            other_cycle = make_cycle(2, other_farmer, other_farm, other_plot, other_season)
            activity_type = frappe.get_doc({
                "doctype": "Farm Activity Type", "activity_type_name": f"Assignment Type {suffix}",
                "is_active": 1, "wage_per_acre": 1,
            }).insert(ignore_permissions=True)
            values = {
                "worker": worker.name, "farm": farm.name, "plot": plot.name, "crop_cycle": cycle.name,
                "start_date": "2026-02-01", "end_date": "2026-03-01", "assigned_roles": "Planting",
                "status": "Active",
            }
            frappe.set_user(user)
            context = frappe._dict()
            operations_page.get_context(context)
            self.assertIn(worker.name, [item.name for item in context.available_assignment_workers])
            self.assertNotIn(other_worker.name, [item.name for item in context.available_assignment_workers])
            self.assertIn(cycle.name, [item.name for item in context.available_assignment_cycles])
            self.assertNotIn(other_cycle.name, [item.name for item in context.available_assignment_cycles])
            for field, foreign in (("worker", other_worker.name), ("farm", other_farm.name),
                                   ("plot", other_plot.name), ("crop_cycle", other_cycle.name)):
                with self.subTest(field=field), self.assertRaises(frappe.PermissionError):
                    create_portal_assignment({**values, field: foreign})
            with self.assertRaises(frappe.ValidationError):
                create_portal_assignment({**values, "end_date": "2026-01-01"})
            with self.assertRaises(frappe.ValidationError):
                create_portal_assignment({**values, "farmer": other_farmer})
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker", worker.name, "payment_type", "Per Task")
            frappe.set_user(user)
            with self.assertRaises(frappe.ValidationError):
                create_portal_assignment(values)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker", worker.name, "payment_type", "")
            frappe.set_user(user)
            result = create_portal_assignment(values)
            doc = frappe.get_doc("Farm Worker Assignment", result["name"])
            self.assertEqual((doc.farmer, doc.worker, doc.farm), (farmer, worker.name, farm.name))
            edits = {key: values[key] for key in ("start_date", "end_date", "assigned_roles", "status")}
            edits["assigned_roles"] = "Weeding"
            original_modified = str(doc.modified)
            update_portal_assignment(doc.name, original_modified, edits)
            self.assertEqual(frappe.db.get_value("Farm Worker Assignment", doc.name, "assigned_roles"), "Weeding")
            with self.assertRaises(frappe.ValidationError):
                update_portal_assignment(doc.name, original_modified, edits)
            current_modified = str(frappe.get_doc("Farm Worker Assignment", doc.name).modified)
            with self.assertRaises(frappe.ValidationError):
                update_portal_assignment(doc.name, current_modified, {**edits, "worker": worker.name})
            frappe.set_user(other_user)
            with self.assertRaises(frappe.PermissionError):
                update_portal_assignment(doc.name, current_modified, edits)
            frappe.set_user(user)
            with patch.object(frappe, "has_permission", return_value=False):
                with self.assertRaises(frappe.PermissionError):
                    create_portal_assignment(values)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker", worker.name, {
                "payment_type": "Daily", "custom_employee": "EMP-PORTAL-TEST",
            })
            frappe.set_user(user)
            work = {"activity_type": activity_type.name, "work_date": "2026-02-05", "quantity_worked": "1"}
            self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[create_portal_daily_work]), {"POST"})
            context = frappe._dict()
            operations_page.get_context(context)
            self.assertIn(doc.name, context.daily_work_assignments)
            self.assertIn(activity_type.name, [item.name for item in context.daily_work_types])
            with patch.object(frappe, "get_roles", return_value=[]), patch(
                "agritrace.agritrace.api.is_privileged_user", return_value=True
            ), self.assertRaises(frappe.PermissionError):
                create_portal_daily_work(doc.name, current_modified, work)
            for changes in (
                {"quantity_worked": "0"}, {"quantity_worked": "NaN"},
                {"quantity_worked": "0.0000000001"}, {"quantity_worked": "1000000000000"},
                {"work_date": "2026-01-01"}, {"work_date": "2099-01-01"},
                {"farmer_approved": "1"},
            ):
                with self.subTest(changes=changes), self.assertRaises(frappe.ValidationError):
                    create_portal_daily_work(doc.name, current_modified, {**work, **changes})
            frappe.set_user("Administrator")
            for worker_changes in (
                {"payment_type": "Weekly"}, {"status": "Inactive"}, {"custom_employee": ""},
            ):
                frappe.db.set_value("Farm Worker", worker.name, worker_changes)
                frappe.set_user(user)
                with self.subTest(worker_changes=worker_changes), self.assertRaises(frappe.ValidationError):
                    create_portal_daily_work(doc.name, current_modified, work)
                frappe.set_user("Administrator")
                frappe.db.set_value("Farm Worker", worker.name, {
                    "payment_type": "Daily", "status": "Active", "custom_employee": "EMP-PORTAL-TEST",
                })
            frappe.db.set_value("Farm Worker Assignment", doc.name, "end_date", None, update_modified=False)
            frappe.set_user(user)
            with self.assertRaisesRegex(frappe.ValidationError, "start and end date"):
                create_portal_daily_work(doc.name, current_modified, work)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Assignment", doc.name, "end_date", "2026-03-01", update_modified=False)
            frappe.set_user(other_user)
            with self.assertRaises(frappe.PermissionError):
                create_portal_daily_work(doc.name, current_modified, work)
            frappe.set_user(user)
            with patch("agritrace.agritrace.api.has_portal_assignment_payment_links", return_value=True):
                with self.assertRaisesRegex(frappe.ValidationError, "legacy task payments"):
                    create_portal_daily_work(doc.name, current_modified, work)
            create_portal_daily_work(doc.name, current_modified, work)
            doc = frappe.get_doc("Farm Worker Assignment", doc.name)
            self.assertEqual(len(doc.custom_farm_worker_task), 1)
            task = doc.custom_farm_worker_task[0]
            self.assertEqual(task.completion_status, "Complete")
            self.assertFalse(task.farmer_approved)
            self.assertFalse(task.attendance)
            self.assertFalse(task.amount_paid)
            self.assertIn(doc.name, operations_page.get_reviewable_daily_work([doc], farmer))
            context = frappe._dict()
            operations_page.get_context(context)
            self.assertEqual([row.name for row in context.correctable_daily_work[doc.name]], [task.name])
            has_permission = frappe.has_permission
            with patch.object(frappe, "has_permission", side_effect=lambda doctype, *args, **kwargs: (
                False if doctype == "Farm Activity Type" else has_permission(doctype, *args, **kwargs)
            )):
                context = frappe._dict()
                operations_page.get_context(context)
            self.assertFalse(context.daily_work_types)
            self.assertEqual([row.name for row in context.correctable_daily_work[doc.name]], [task.name])
            for endpoint in (update_portal_daily_work, delete_portal_daily_work):
                self.assertEqual(set(frappe.allowed_http_methods_for_whitelisted_func[endpoint]), {"POST"})
            version = str(doc.modified)
            with self.assertRaises(frappe.ValidationError):
                update_portal_daily_work(doc.name, version, task.name, {**work, "attendance": "ATT-1"})
            with self.assertRaises(frappe.ValidationError):
                delete_portal_daily_work(doc.name, version, "NOT-THIS-TASK")
            frappe.set_user(other_user)
            with self.assertRaises(frappe.PermissionError):
                update_portal_daily_work(doc.name, version, task.name, work)
            with self.assertRaises(frappe.PermissionError):
                delete_portal_daily_work(doc.name, version, task.name)
            frappe.set_user("Administrator")
            other_type = frappe.get_doc({
                "doctype": "Farm Activity Type", "activity_type_name": f"Correction Type {suffix}",
                "is_active": 1, "wage_per_acre": 5,
            }).insert(ignore_permissions=True)
            frappe.set_user(user)
            corrected = {**work, "activity_type": other_type.name, "quantity_worked": "2"}
            update_portal_daily_work(doc.name, version, task.name, corrected)
            doc = frappe.get_doc("Farm Worker Assignment", doc.name)
            self.assertEqual(doc.custom_farm_worker_task[0].quantity_worked, 2)
            self.assertEqual(doc.custom_farm_worker_task[0].activity_type, other_type.name)
            self.assertEqual(doc.custom_farm_worker_task[0].rate_per_task, 5)
            with self.assertRaises(frappe.ValidationError):
                delete_portal_daily_work(doc.name, version, task.name)
            create_portal_daily_work(doc.name, str(doc.modified), work)
            doc = frappe.get_doc("Farm Worker Assignment", doc.name)
            second = doc.custom_farm_worker_task[1]
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", second.name, "farmer_approved", 1, update_modified=False)
            frappe.set_user(user)
            with self.assertRaisesRegex(frappe.ValidationError, "already has approved work"):
                update_portal_daily_work(doc.name, str(doc.modified), task.name, corrected)
            with self.assertRaisesRegex(frappe.ValidationError, "already has approved work"):
                delete_portal_daily_work(doc.name, str(doc.modified), task.name)
            with self.assertRaisesRegex(frappe.ValidationError, "unapproved work"):
                delete_portal_daily_work(doc.name, str(doc.modified), second.name)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", second.name, "farmer_approved", 0, update_modified=False)
            frappe.set_user(user)
            delete_portal_daily_work(doc.name, str(doc.modified), second.name)
            doc = frappe.get_doc("Farm Worker Assignment", doc.name)
            self.assertEqual([row.name for row in doc.custom_farm_worker_task], [task.name])
            other_assignment = create_portal_assignment(values)["name"]
            other_doc = frappe.get_doc("Farm Worker Assignment", other_assignment)
            create_portal_daily_work(other_assignment, str(other_doc.modified), work)
            other_doc = frappe.get_doc("Farm Worker Assignment", other_assignment)
            other_task = other_doc.custom_farm_worker_task[0]
            with self.assertRaisesRegex(frappe.ValidationError, "not part of the assignment"):
                delete_portal_daily_work(doc.name, str(doc.modified), other_task.name)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", other_task.name, "farmer_approved", 1, update_modified=False)
            frappe.set_user(user)
            with self.assertRaisesRegex(frappe.ValidationError, "already has approved work"):
                delete_portal_daily_work(doc.name, str(doc.modified), task.name)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", other_task.name, "work_date", "2026-02-06", update_modified=False)
            frappe.set_user(user)
            with self.assertRaisesRegex(frappe.ValidationError, "already has approved work"):
                update_portal_daily_work(
                    doc.name, str(doc.modified), task.name, {**corrected, "work_date": "2026-02-06"},
                )
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", other_task.name, "farmer_approved", 0, update_modified=False)
            frappe.set_user(user)
            with self.assertRaises(frappe.ValidationError):
                create_portal_daily_work(doc.name, current_modified, work)
            with self.assertRaises(frappe.ValidationError):
                update_portal_assignment(doc.name, str(doc.modified), edits)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", task.name, {
                "amount_paid": 0.5, "payment_status": "Partially paid",
            }, update_modified=False)
            frappe.set_user(user)
            context = frappe._dict()
            operations_page.get_context(context)
            self.assertNotIn(doc.name, context.daily_work_assignments)
            with self.assertRaisesRegex(frappe.ValidationError, "legacy task payments"):
                create_portal_daily_work(doc.name, str(doc.modified), work)
            with self.assertRaisesRegex(frappe.ValidationError, "legacy task payments"):
                update_portal_daily_work(doc.name, str(doc.modified), task.name, corrected)
            with self.assertRaisesRegex(frappe.ValidationError, "legacy task payments"):
                delete_portal_daily_work(doc.name, str(doc.modified), task.name)
            frappe.set_user("Administrator")
            frappe.db.set_value("Farm Worker Task", task.name, {
                "amount_paid": 0, "payment_status": "Unpaid",
            }, update_modified=False)
            frappe.db.set_value("Farm Worker Task", task.name, "farmer_approved", 1, update_modified=False)
            frappe.set_user(user)
            with self.assertRaisesRegex(frappe.ValidationError, "already has approved work"):
                create_portal_daily_work(doc.name, str(doc.modified), work)
            with self.assertRaisesRegex(frappe.ValidationError, "unapproved work"):
                update_portal_daily_work(doc.name, str(doc.modified), task.name, corrected)
            with self.assertRaisesRegex(frappe.ValidationError, "unapproved work"):
                delete_portal_daily_work(doc.name, str(doc.modified), task.name)
            remaining = frappe.get_doc("Farm Worker Assignment", doc.name).custom_farm_worker_task
            self.assertEqual(len(remaining), 1)
            self.assertEqual(str(remaining[0].work_date), "2026-02-05")
            self.assertEqual(remaining[0].activity_type, other_type.name)
        finally:
            frappe.set_user("Administrator")
            for doctype in doctypes:
                frappe.clear_cache(doctype=doctype)
