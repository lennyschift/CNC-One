"""Adressvorschläge für alle Mail-Felder: Ansprechpartner aus den Stammdaten und Adressen aus dem bisherigen Mailverkehr."""

import re
from email.utils import getaddresses

import frappe
from frappe.utils import add_days, now_datetime

from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import zeichnungsschutz

ADRESSE = re.compile(r"^[^\s@,;<>\"]+@[^\s@,;<>\"]+\.[^\s@,;<>\".]{2,}$")
# An diese Adressen schreibt niemand von Hand
AUTOMAT = re.compile(r"^(no-?reply|do-?not-?reply|mailer-daemon|postmaster|bounces?)([+\-_.][^@]*)?@", re.I)
TAGE = 730  # so weit zurück zählt der Mailverkehr
MAX_MAILS = 5000


def _name(*teile):
	return " ".join(t.strip() for t in teile if t and t.strip())


def sammeln():
	"""[{ email, name, firma, art, zusatz, anzahl, zuletzt }] – jede Adresse einmal, Stammdaten vor Mailverkehr."""
	out = {}

	def dazu(email, name="", firma="", art="", zusatz=""):
		email = (email or "").strip().lower()
		if not ADRESSE.match(email):
			return
		e = out.setdefault(email, {"email": email, "name": "", "firma": "", "art": "", "zusatz": "", "anzahl": 0, "zuletzt": ""})
		# Die erste Quelle mit Firma gewinnt, spätere füllen nur Lücken derselben Firma
		if e["firma"] and firma and e["firma"] != firma:
			return
		for feld, wert in (("name", name), ("firma", firma), ("art", art), ("zusatz", zusatz)):
			e[feld] = e[feld] or (wert or "").strip()

	if frappe.has_permission("Kunde", "read"):
		kunden = {k.name: k for k in frappe.get_all("Kunde", fields=["name", "kundenname", "rechnung_email", "aktiv"]) if k.aktiv}
		for c in frappe.get_all("Kunde Kontakt", filters={"parenttype": "Kunde", "email": ["is", "set"]}, fields=["parent", "vorname", "nachname", "email", "bereich"], order_by="parent asc, idx asc"):
			if c.parent in kunden:
				dazu(c.email, _name(c.vorname, c.nachname), kunden[c.parent].kundenname, "Kunde", c.bereich)
		for k in kunden.values():
			for _n, a in getaddresses([k.rechnung_email or ""]):
				dazu(a, "", k.kundenname, "Kunde", "Rechnungen")
	if frappe.has_permission("Lieferant", "read"):
		lieferanten = {x.name: x for x in frappe.get_all("Lieferant", fields=["name", "lieferantenname", "email", "weitere_emails", "aktiv"]) if x.aktiv}
		for c in frappe.get_all("Lieferant Kontakt", filters={"parenttype": "Lieferant", "email": ["is", "set"]}, fields=["parent", "vorname", "nachname", "email", "funktion"], order_by="parent asc, idx asc"):
			if c.parent in lieferanten:
				dazu(c.email, _name(c.vorname, c.nachname), lieferanten[c.parent].lieferantenname, "Lieferant", c.funktion)
		for x in lieferanten.values():
			for a in [x.email or "", *(x.weitere_emails or "").splitlines()]:
				dazu(a, "", x.lieferantenname, "Lieferant")

	ab = add_days(now_datetime(), -TAGE)
	# Mailverkehr nur fürs Büro: die Fertigung sieht weder Posteingang noch Versandprotokoll
	if not zeichnungsschutz.nur_fertigung():
		eigene = [(frappe.db.get_single_value("Mail Einstellungen", "benutzer") or ""), (frappe.db.get_single_value("Firma", "email") or "")]
		for a in eigene:
			dazu(a, "", "", "Eigene Adresse")
		if frappe.has_permission("Mail Versand", "read"):
			# Was nicht ankam oder abgelehnt wurde, wird nicht vorgeschlagen
			for v in frappe.get_all("Mail Versand", filters={"datum": [">=", ab], "status": ["not in", ["Nicht zugestellt", "Teilweise abgelehnt"]]}, fields=["empfaenger", "datum"], order_by="datum desc", limit=MAX_MAILS):
				for _n, a in getaddresses([v.empfaenger or ""]):
					dazu(a)
					e = out.get(a.strip().lower())
					if e:
						e["anzahl"] += 1
						e["zuletzt"] = e["zuletzt"] or str(v.datum)
		if frappe.has_permission("Mail Anfrage", "read"):
			kundennamen = dict(frappe.get_all("Kunde", fields=["name", "kundenname"], as_list=True))
			for m in frappe.get_all("Mail Anfrage", filters={"datum": [">=", ab], "status": ["!=", "Keine Anfrage"], "von_email": ["is", "set"]}, fields=["von_email", "von_name", "kunde", "datum"], order_by="datum desc", limit=MAX_MAILS):
				if AUTOMAT.match(m.von_email):
					continue
				name = "" if "@" in (m.von_name or "") else m.von_name
				dazu(m.von_email, name, kundennamen.get(m.kunde, ""), "Kunde" if m.kunde else "")
				e = out.get(m.von_email.strip().lower())
				if e:
					e["anzahl"] += 1
					e["zuletzt"] = max(e["zuletzt"], str(m.datum))
	return sorted(out.values(), key=lambda e: e["email"])


@frappe.whitelist(methods=["POST"])
def liste():
	nur_cnc()
	return sammeln()
