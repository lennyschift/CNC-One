"""Standard-Regelsatz fürs Schwärzen: die Kopfwörter aus dem Schwärz-Werkzeug und die Zellen-Stichwörter ergänzen.
Bisher war der Standard fast leer, die Erkennung fand deshalb auf den meisten Zeichnungen nichts. Eigene Einträge bleiben."""

import json

import frappe


def execute():
	if not frappe.db.exists("Schwaerzregelsatz", "Standard"):
		return
	from cnc_one.api.schwaerzen import STANDARD_REGELN, regeln_bereinigen
	from cnc_one.logic.daten import als_json

	doc = frappe.get_doc("Schwaerzregelsatz", "Standard")
	r = regeln_bereinigen(als_json(doc.regeln) or {})
	for k in ("headerKeywords", "changeTableKeywords", "cellKeywords"):
		vorhanden = {x.lower() for x in r.get(k) or []}
		r[k] = (r.get(k) or []) + [x for x in STANDARD_REGELN[k] if x.lower() not in vorhanden]
	doc.regeln = json.dumps(regeln_bereinigen(r), ensure_ascii=False)
	doc.save(ignore_permissions=True)
