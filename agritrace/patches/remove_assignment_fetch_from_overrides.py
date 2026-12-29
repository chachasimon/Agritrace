import frappe


def execute():
    frappe.db.delete(
        "Property Setter",
        {
            "doc_type": "Farm Worker Assignment",
            "doctype_or_field": "DocField",
            "property": "fetch_from",
        },
    )
