"""Bestehende Ansprechpartner der Kunden in den Bereich „Einkauf“ (bisher gab es keine Bereiche)."""

import frappe


def execute():
	frappe.db.sql("update `tabKunde Kontakt` set bereich = %s where ifnull(bereich, '') = ''", ("Einkauf",))
