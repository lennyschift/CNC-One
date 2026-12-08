"""Revisionen von Zeichnungen und Modellen: je Kunde angelernte Regel für die Revision im Dateinamen und die Bereiche der
Zeichnung, die beim Revisionsvergleich nicht als Änderung zählen (Schriftfeld, Revisionstabelle). Der Vergleich selbst
läuft im Browser (frontend/src/lib/zeichnungsvergleich.js, modellvergleich.js)."""

import re

import frappe
from frappe import _

from cnc_one.api.stamm import nur_cnc

MAX_ZONEN = 30


def _kunde(kunde):
	nur_cnc()
	if not kunde or not frappe.db.exists("Kunde", kunde):
		frappe.throw(_("Den Kunden gibt es nicht."))
	frappe.has_permission("Kunde", "write", kunde, throw=True)
	return kunde


@frappe.whitelist(methods=["POST"])
def regel_speichern(kunde, regel=None):
	"""Regel für die Revision im Dateinamen: { trenner, anzahl, vonHinten, muster, beispiel } oder leer (löschen)."""
	_kunde(kunde)
	regel = frappe.parse_json(regel) if isinstance(regel, str) else regel
	if not regel:
		frappe.db.set_value("Kunde", kunde, "revision_regel", None)
		return None
	sauber = {
		"trenner": str(regel.get("trenner") or "_ -")[:5],
		"anzahl": max(0, min(30, int(regel.get("anzahl") or 0))),
		"vonHinten": max(1, min(30, int(regel.get("vonHinten") or 1))),
		"muster": str(regel.get("muster") or "^[A-Z0-9]{1,2}$")[:60],
		"beispiel": str(regel.get("beispiel") or "")[:140],
	}
	try:
		re.compile(sauber["muster"])
	except re.error:
		frappe.throw(_("Das Muster der Revision ist ungültig."))
	frappe.db.set_value("Kunde", kunde, "revision_regel", frappe.as_json(sauber))
	return sauber


@frappe.whitelist(methods=["POST"])
def ausblenden_speichern(kunde, bereiche=None):
	"""Bereiche (Anteile der Seite { x, y, b, h }), die beim Zeichnungsvergleich dieses Kunden nicht zählen."""
	_kunde(kunde)
	bereiche = frappe.parse_json(bereiche) if isinstance(bereiche, str) else (bereiche or [])
	if not isinstance(bereiche, list) or len(bereiche) > MAX_ZONEN:
		frappe.throw(_("Zu viele Bereiche."))
	sauber = []
	for z in bereiche:
		try:
			w = {k: round(min(1.0, max(0.0, float(z[k]))), 4) for k in ("x", "y", "b", "h")}
		except (KeyError, TypeError, ValueError):
			continue
		if w["b"] > 0 and w["h"] > 0:
			sauber.append(w)
	frappe.db.set_value("Kunde", kunde, "vergleich_ausblenden", frappe.as_json(sauber) if sauber else None)
	return sauber


@frappe.whitelist()
def quellen(suche="", bauteil=""):
	"""Vergleichsquellen für den manuell ausgelösten Vergleich: Bauteile (nach Suche oder ein bestimmtes) mit ihren
	Revisionen, je mit Zeichnung und/oder 3D-Modell. Höchstens 20 Bauteile."""
	nur_cnc()
	from cnc_one.api.bauteil import revisionen_ui

	if bauteil:
		namen = frappe.get_list("Bauteil", filters={"name": bauteil}, pluck="name")
	else:
		q = (suche or "").strip()
		if len(q) < 2:
			return []
		muster = f"%{q}%"
		namen = frappe.get_list(
			"Bauteil", pluck="name", limit=20, order_by="modified desc",
			or_filters=[["teilenummer", "like", muster], ["bezeichnung", "like", muster], ["zeichnungsnr", "like", muster]],
		)
	out = []
	for n in namen:
		d = frappe.get_doc("Bauteil", n)
		revs = [r for r in revisionen_ui(d) if r["zeichnung"] or r["stepDatei"]]
		if not revs and (d.zeichnung or d.step_datei):
			revs = [{"revision": d.revision or "", "zeichnung": d.zeichnung or "", "stepDatei": d.step_datei or "", "datum": "", "aktuell": True, "aeltereFassung": False}]
		out.append({"id": d.name, "kundeId": d.kunde, "teilenummer": d.teilenummer, "name": d.bezeichnung or "", "revisionen": revs})
	return out
