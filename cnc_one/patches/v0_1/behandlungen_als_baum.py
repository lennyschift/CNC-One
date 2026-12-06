"""Behandlungen als einfacher Baum: Behandlung → Eigenschaften → Werte.

Bisher hing an einer Arbeitsgangart (z. B. „Oberfläche“) eine Liste von Verfahren (Eloxieren, Hartcoatieren …) mit Farben
und Schichtdicken. Jetzt ist jede Behandlung eine eigene Fremdvergabe-Arbeitsgangart mit Eigenschaften (Farbe,
Schichtdicke, Härte …). Jedes Verfahren wird zur eigenen Behandlung (gibt es eine Art mit dem Namen schon, bekommt sie die
Eigenschaften, wenn sie noch keine hat). Eine Sammel-Art ohne Verwendung im Arbeitsplan wird danach deaktiviert.
Härten bekommt übliche Eigenschaften, wenn es noch keine hat. Gewählte Verfahren in Arbeitsplänen (falls vorhanden)
werden mit überführt: Arbeitsgang heißt dann wie das Verfahren, Farbe/Schicht stehen in den Eigenschaften."""

import json

import frappe

HAERTEN = [
	{"name": "Verfahren", "werte": ["Einsatzhärten", "Vergüten", "Induktionshärten", "Nitrieren", "Durchhärten"]},
	{"name": "Härte", "werte": ["50-55 HRC", "55-60 HRC", "58-62 HRC", "60-64 HRC"]},
	{"name": "Härtetiefe", "werte": ["0,3 mm", "0,5 mm", "0,8 mm", "1,0 mm"]},
]


def _liste(wert):
	try:
		w = json.loads(wert) if isinstance(wert, str) and wert.strip() else wert
	except ValueError:
		return []
	return w if isinstance(w, list) else []


def _eigenschaften(v):
	aus = []
	if v.get("farben"):
		aus.append({"name": "Farbe", "werte": v["farben"]})
	if v.get("schichten"):
		aus.append({"name": "Schichtdicke", "werte": v["schichten"]})
	return aus


def execute():
	for art in frappe.get_all("Arbeitsgangart", fields=["name", "bezeichnung", "verfahren"]):
		verfahren = [v for v in _liste(art.verfahren) if isinstance(v, dict) and (v.get("name") or "").strip()]
		if not verfahren:
			continue
		for v in verfahren:
			name = v["name"].strip()
			ziel = frappe.db.get_value("Arbeitsgangart", {"bezeichnung": name}, ["name", "eigenschaften"], as_dict=True)
			if not ziel:
				frappe.get_doc({
					"doctype": "Arbeitsgangart", "bezeichnung": name, "typ": "Fremd", "aktiv": 1,
					"eigenschaften": json.dumps(_eigenschaften(v), ensure_ascii=False),
					"schreibweisen": json.dumps(v.get("schreibweisen") or [], ensure_ascii=False),
				}).insert(ignore_permissions=True)
			elif not _liste(ziel.eigenschaften):
				frappe.db.set_value("Arbeitsgangart", ziel.name, {
					"eigenschaften": json.dumps(_eigenschaften(v), ensure_ascii=False), "typ": "Fremd", "aktiv": 1,
					"schreibweisen": json.dumps(v.get("schreibweisen") or [], ensure_ascii=False),
				}, update_modified=False)
		# gewählte Verfahren in Arbeitsplänen und Fertigung überführen
		for tabelle in ("Arbeitsgang Plan", "Fertigungsarbeitsgang"):
			for r in frappe.get_all(tabelle, filters={"bezeichnung": art.bezeichnung, "verfahren": ["is", "set"]}, fields=["name", "verfahren", "farbe", "schicht"]):
				e = {k: w for k, w in (("Farbe", r.farbe), ("Schichtdicke", r.schicht)) if (w or "").strip()}
				frappe.db.set_value(tabelle, r.name, {"bezeichnung": r.verfahren, "eigenschaften": json.dumps(e, ensure_ascii=False) if e else None}, update_modified=False)
		frappe.db.set_value("Arbeitsgangart", art.name, "verfahren", None, update_modified=False)
		benutzt = any(frappe.db.exists(t, {"bezeichnung": art.bezeichnung}) for t in ("Arbeitsgang Plan", "Fertigungsarbeitsgang"))
		if not benutzt:
			frappe.db.set_value("Arbeitsgangart", art.name, "aktiv", 0, update_modified=False)
	h = frappe.db.get_value("Arbeitsgangart", {"bezeichnung": "Härten"}, ["name", "eigenschaften"], as_dict=True)
	if h and not _liste(h.eigenschaften):
		frappe.db.set_value("Arbeitsgangart", h.name, "eigenschaften", json.dumps(HAERTEN, ensure_ascii=False), update_modified=False)
	# Leistungen der Lieferanten im alten Format (art + verfahren + farben) umstellen
	for l in frappe.get_all("Lieferant", filters={"leistungen": ["is", "set"]}, fields=["name", "leistungen"]):
		try:
			d = json.loads(l.leistungen)
		except ValueError:
			continue
		neu = []
		for b in d.get("behandlungen") or []:
			if not isinstance(b, dict):
				continue
			if "werte" in b:
				neu.append(b)
				continue
			art = (b.get("verfahren") or b.get("art") or "").strip()
			if art:
				neu.append({"art": art, "werte": {"Farbe": b["farben"]} if b.get("farben") else {}})
		d["behandlungen"] = neu
		frappe.db.set_value("Lieferant", l.name, "leistungen", json.dumps(d, ensure_ascii=False), update_modified=False)
