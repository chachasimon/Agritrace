from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from agritrace_tz.agritrace_tz.warehouse import validate_warehouse


class TestWarehouseValidation(UnitTestCase):
    def test_standard_and_group_warehouses_do_not_require_farm_ownership(self):
        for warehouse in (
            frappe._dict(is_group=1),
            frappe._dict(is_group=0, custom_is_agritrace_warehouse=0),
        ):
            with self.subTest(warehouse=warehouse), patch.object(frappe.db, "exists") as exists:
                validate_warehouse(warehouse)
                exists.assert_not_called()

    def test_agritrace_warehouse_requires_farmer_and_farm(self):
        for farmer, farm in ((None, "FARM-1"), ("FARMER-1", None)):
            warehouse = frappe._dict(
                is_group=0, custom_is_agritrace_warehouse=1,
                custom_farmer=farmer, custom_farm=farm,
            )
            with self.subTest(farmer=farmer, farm=farm), self.assertRaises(frappe.ValidationError):
                validate_warehouse(warehouse)

    def test_agritrace_warehouse_requires_matching_existing_ownership(self):
        warehouse = frappe._dict(
            is_group=0, custom_is_agritrace_warehouse=1,
            custom_farmer="FARMER-1", custom_farm="FARM-1",
        )
        with patch.object(frappe.db, "exists", return_value=True), patch.object(
            frappe.db, "get_value", return_value="OTHER-FARMER"
        ), self.assertRaises(frappe.ValidationError):
            validate_warehouse(warehouse)
        with patch.object(frappe.db, "exists", return_value=True), patch.object(
            frappe.db, "get_value", return_value="FARMER-1"
        ):
            validate_warehouse(warehouse)

    def test_agritrace_warehouse_rejects_missing_linked_records(self):
        warehouse = frappe._dict(
            is_group=0, custom_is_agritrace_warehouse=1,
            custom_farmer="FARMER-1", custom_farm="FARM-1",
        )
        for existing in ((False,), (True, False)):
            with self.subTest(existing=existing), patch.object(
                frappe.db, "exists", side_effect=existing
            ), self.assertRaises(frappe.ValidationError):
                validate_warehouse(warehouse)
