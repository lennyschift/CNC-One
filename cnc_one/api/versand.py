"""Versandprotokoll in der Oberfläche: alle gesendeten Mails mit Status (angenommen, abgelehnt, nicht zugestellt …)."""

import frappe
from frappe.utils import cint

from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import versand

STATUS = ("Angenommen", "Zugestellt", "Teilweise abgelehnt", "Verzögert", "Nicht zugestellt")


@frappe.whitelist(methods=["POST"])
def liste(status="", suche="", bezug_typ="", bezug_name="", limit=300):
	"""Neueste zuerst. `status` = einer aus STATUS oder „probleme“ (abgelehnt, verzögert, nicht zugestellt, Kopie fehlt)."""
	nur_cnc()
	frappe.has_permission(versand.DOCTYPE, "read", throw=True)
	filters, oder = [], []
	if status == "probleme":
		oder = [["status", "in", list(versand.FEHLER)], ["kopie_ok", "=", 0]]
	elif status in STATUS:
		filters.append(["status", "=", status])
	if bezug_typ:
		filters.append(["bezug_doctype", "=", bezug_typ])
	if bezug_name:
		filters.append(["bezug_name", "like", f"%{bezug_name}%"])
	suche = (suche or "").strip()
	if suche:
		oder_suche = [[f, "like", f"%{suche}%"] for f in ("betreff", "empfaenger", "bezug_name", "message_id")]
		if oder:  # beides: Probleme UND Suchtreffer – Suche in Python nachfiltern
			treffer = set(frappe.get_all(versand.DOCTYPE, filters=filters, or_filters=oder_suche, pluck="name", limit=2000))
		else:
			oder, treffer = oder_suche, None
	else:
		treffer = None
	zeilen = frappe.get_all(
		versand.DOCTYPE, filters=filters, or_filters=oder or None, fields=versand.FELDER, order_by="datum desc", limit=min(cint(limit) or 300, 1000),
	)
	if treffer is not None:
		zeilen = [z for z in zeilen if z.name in treffer]
	zaehler = {s: 0 for s in STATUS}
	for s in STATUS:
		zaehler[s] = frappe.db.count(versand.DOCTYPE, {"status": s})
	zaehler["kopieFehlt"] = frappe.db.count(versand.DOCTYPE, {"kopie_ok": 0})
	return {"zeilen": [versand.ui(z) for z in zeilen], "zaehler": zaehler, "status": list(STATUS)}


@frappe.whitelist(methods=["POST"])
def fuer(bezug_typ, bezug_name):
	"""Die Mails zu einem Beleg (z. B. Rechnung, Auftrag), neueste zuerst."""
	nur_cnc()
	if not frappe.has_permission(versand.DOCTYPE, "read"):
		return []
	frappe.has_permission(bezug_typ, "read", doc=bezug_name, throw=True)
	zeilen = frappe.get_all(
		versand.DOCTYPE, filters={"bezug_doctype": bezug_typ, "bezug_name": ["like", f"%{bezug_name}%"]}, fields=versand.FELDER, order_by="datum desc", limit=50,
	)
	return [versand.ui(z) for z in zeilen if bezug_name in [x.strip() for x in (z.bezug_name or "").split(",")]]
