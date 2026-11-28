"""Lieferscheine bekommen einen eigenen Einleitungstext (bearbeitbar in der Vorschau); bisher stand er fest in der Vorlage."""

import frappe


def execute():
	from cnc_one.api.lieferschein import EINLEITUNG

	frappe.db.sql("update `tabLieferschein` set einleitung = %s where ifnull(einleitung, '') = ''", (EINLEITUNG,))
