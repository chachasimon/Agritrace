from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from agritrace.agritrace.permission import (
    get_document_farmer,
    get_farmer_permission_query,
    get_ownership_fields,
)


class TestOwnershipPermissionFields(UnitTestCase):
    def test_ownership_fields_support_standard_and_agritrace_names(self):
        standard_meta = frappe._dict(
            fields=[frappe._dict(fieldname="farmer"), frappe._dict(fieldname="farm")]
        )
        custom_meta = frappe._dict(
            fields=[
                frappe._dict(fieldname="custom_farmer"),
                frappe._dict(fieldname="custom_farm"),
            ]
        )

        with patch.object(frappe, "get_meta", return_value=standard_meta):
            self.assertEqual(get_ownership_fields("Farm"), ("farmer", "farm"))
        with patch.object(frappe, "get_meta", return_value=custom_meta):
            self.assertEqual(
                get_ownership_fields("Purchase Invoice"),
                ("custom_farmer", "custom_farm"),
            )

    def test_permission_query_rejects_guest_and_cross_farmer_records(self):
        with patch.dict(frappe.session, {"user": "Guest"}):
            self.assertEqual(get_farmer_permission_query("Farm"), "1=0")

        with patch(
            "agritrace.agritrace.permission.is_privileged_user",
            return_value=False,
        ), patch(
            "agritrace.agritrace.permission.get_linked_farmer",
            return_value="Farmer-1",
        ), patch.object(
            frappe,
            "get_meta",
            return_value=frappe._dict(
                fields=[
                    frappe._dict(fieldname="farmer"),
                    frappe._dict(fieldname="farm"),
                ]
            ),
        ), patch.object(
            frappe.db,
            "escape",
            side_effect=lambda value: "'{}'".format(value),
        ):
            condition = get_farmer_permission_query("Farm")
            self.assertIn("`tabFarm`.`farmer` = 'Farmer-1'", condition)
            self.assertIn("`tabFarm`.`farm`", condition)

    def test_document_farmer_requires_consistent_direct_and_farm_ownership(self):
        doc = frappe._dict(
            doctype="Farm",
            farmer="Farmer-1",
            farm=None,
        )
        with patch(
            "agritrace.agritrace.permission.get_ownership_fields",
            return_value=("farmer", "farm"),
        ), patch.object(frappe.db, "get_value", return_value="Farmer-1"):
            self.assertEqual(get_document_farmer(doc), "Farmer-1")
