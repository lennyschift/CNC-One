"""Die Arbeitsgangart „Oberfläche“ (Standard extern) mit üblichen Verfahren, Farben und Schichtdicken anlegen.
Gibt es sie schon, bekommt sie die Verfahren nur, wenn sie noch keine hat. Alles lässt sich in den Stammdaten ändern."""

import frappe

VERFAHREN = [
	{"name": "Eloxieren", "farben": ["natur (E6/EV1)", "schwarz", "rot", "blau", "gold", "grün"], "schichten": ["5 µm", "10 µm", "15 µm", "20 µm", "25 µm"]},
	{"name": "Hartcoatieren", "farben": ["natur", "schwarz"], "schichten": ["25 µm", "40 µm", "50 µm", "60 µm"]},
	{"name": "Chemisch Vernickeln", "farben": [], "schichten": ["10 µm", "20 µm", "30 µm", "50 µm"]},
	{"name": "Galvanisch Verzinken", "farben": ["blau passiviert", "gelb passiviert", "schwarz passiviert", "Dickschicht transparent"], "schichten": ["5 µm", "8 µm", "12 µm"]},
	{"name": "Zink-Nickel", "farben": ["transparent", "schwarz"], "schichten": ["8 µm", "12 µm"]},
	{"name": "Brünieren", "farben": ["schwarz"], "schichten": []},
	{"name": "Chromatieren", "farben": ["farblos", "gelb"], "schichten": []},
	{"name": "Pulverbeschichten", "farben": ["RAL 9005 tiefschwarz", "RAL 7035 lichtgrau", "RAL 9010 reinweiß"], "schichten": ["60–80 µm", "80–120 µm"]},
	{"name": "Passivieren", "farben": [], "schichten": []},
]


def execute():
	name = frappe.db.get_value("Arbeitsgangart", {"bezeichnung": "Oberfläche"})
	if not name:
		frappe.get_doc({"doctype": "Arbeitsgangart", "bezeichnung": "Oberfläche", "typ": "Fremd", "aktiv": 1, "verfahren": frappe.as_json(VERFAHREN)}).insert(ignore_permissions=True)
	elif not frappe.db.get_value("Arbeitsgangart", name, "verfahren"):
		frappe.db.set_value("Arbeitsgangart", name, "verfahren", frappe.as_json(VERFAHREN))
