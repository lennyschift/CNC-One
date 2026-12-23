"""Lieferscheine an Lieferanten: Warenausgang zur Fremdvergabe (Eloxieren, Härten …) und andere Ware, die nicht zum Kunden geht.

Ein solcher Lieferschein (art „Lieferant“) zählt nie als Lieferung an den Kunden: kein Lieferstand im Auftrag, keine Rechnung,
keine Buchung im Fertigbauteil Lager (die Teile sind noch in Arbeit). Auftrag, Fertigung und Arbeitsgang stehen nur als Bezug
an der Position. In der Fertigung hängt er an der Sendung des Fremd-Arbeitsgangs:

    anlegen → Sendung geplant, „Ware ist raus“ → Sendung weg, stornieren → Sendung entfällt, die Menge ist wieder offen.
"""

import frappe
from frappe import _
from frappe.utils import today

from cnc_one.api.bauteil import bild, bild_zur_auftragsposition
from cnc_one.api.stamm import ag_text, nur_cnc
from cnc_one.logic import fertigung as regel
from cnc_one.logic import richtext
from cnc_one.logic.daten import datum
from cnc_one.logic.serien import STANDARD_STELLEN

LIEFERANT = "Lieferant"
EINLEITUNG = "Wir senden Ihnen folgende Teile zur Bearbeitung:"


def _adresse(lieferant):
	text = frappe.db.get_value("Lieferant", lieferant, "adresse") or ""
	return [z.strip() for z in text.splitlines() if z.strip()]


# ----------------------------------------------------------------- Vorschläge
def _bereit(doc, ag):
	"""Wie viele Stück haben alle Arbeitsgänge vor diesem durchlaufen? → (Stück, erster davor noch offener Arbeitsgang)"""
	davor = []
	for a in doc.arbeitsgaenge:
		if a.ag_id == ag.ag_id:
			break
		davor.append(a)
	if not davor:
		return doc.menge, ""
	offen = next((a.bezeichnung or "" for a in davor if (a.gebucht or 0) < doc.menge), "")
	return min(int(a.gebucht or 0) for a in davor), offen


def _zeilen(doc):
	"""Was von einem Fertigungsbauteil noch zu Lieferanten muss: geplante Sendungen ohne Lieferschein und der Rest."""
	aus = []
	for ag in doc.arbeitsgaenge:
		if ag.typ != "Fremd":
			continue
		sendungen = doc.sendungen_von(ag.ag_id)
		geplant = [s for s in sendungen if not s.datum_weg and not s.datum_zurueck and not s.lieferschein]
		rest = regel.noch_nicht_gesendet(doc.menge, sendungen)
		posten = [(s.name, int(s.menge or 0)) for s in geplant] + ([("", rest)] if rest else [])
		if not posten:
			continue
		durch, offen_davor = _bereit(doc, ag)
		frei = max(0, durch - regel.gesendet([s for s in sendungen if s not in geplant]))
		for sendung, menge in posten:
			bereit = min(menge, frei)
			frei -= bereit
			aus.append({
				"fertigungId": doc.name, "agId": ag.ag_id, "sendungId": sendung, "lieferant": ag.lieferant or "",
				"arbeitsgang": ag_text(ag.bezeichnung, ag.eigenschaften), "bestellung": ag.bestellung or "",
				# geplante Sendung: ihre Menge; sonst was schon fertig zum Versenden ist, ersatzweise alles Offene
				"menge": menge if sendung else (bereit or menge), "offen": menge, "bereit": bereit, "gesamt": doc.menge, "offenDavor": offen_davor,
				"auftragId": doc.auftrag or "", "auftragPosKey": doc.auftragsposition_key or "", "kundeName": doc.kunde_name or "", "fertigBis": datum(doc.fertig_bis),
				"teil": {
					"name": doc.bezeichnung or "", "teilenummer": doc.teilenummer or "", "zeichnungsnr": doc.zeichnungsnr or "", "material": doc.material or "",
					"vorschaubild": bild(doc.bauteil, doc.revision) or bild_zur_auftragsposition(doc.auftrag, doc.auftragsposition_key),
				},
			})
	return aus


@frappe.whitelist(methods=["POST"])
def vorschlaege(auftrag="", fertigung=""):
	"""Offene Fremdvergaben aus der laufenden Fertigung, für die noch kein Lieferschein da ist (berechnet, nicht gespeichert):
	erst was versandbereit ist, dann nach „Fertig bis“. Dazu die Anschriften aller aktiven Lieferanten."""
	nur_cnc()
	bedingung, werte = "", {}
	if fertigung:
		bedingung, werte["fb"] = " and f.name = %(fb)s", fertigung
	if auftrag:
		bedingung, werte["auf"] = bedingung + " and f.auftrag = %(auf)s", auftrag
	namen = frappe.db.sql_list(
		f"""select distinct f.name from `tabFertigungsbauteil` f join `tabFertigungsarbeitsgang` g on g.parent = f.name
		left join `tabAuftrag` a on a.name = f.auftrag
		where g.typ = 'Fremd' and f.status != 'Fertig' and ifnull(a.status, '') != 'Storniert'{bedingung}""", werte)
	zeilen = [z for n in namen for z in _zeilen(frappe.get_doc("Fertigungsbauteil", n))]
	zeilen.sort(key=lambda z: (z["bereit"] == 0, z["fertigBis"] or "9999", z["fertigungId"]))
	lieferanten = frappe.get_all("Lieferant", filters={"aktiv": 1}, fields=["name", "adresse", "leistung"], order_by="name asc")
	return {"zeilen": zeilen, "lieferanten": [{"id": l.name, "adresse": l.adresse or "", "leistung": l.leistung or ""} for l in lieferanten]}


# ----------------------------------------------------------------- Anlegen
def _hinweis(ag):
	"""Vorbelegter Text unter der Position (im Blatt änderbar): was zu tun ist und unsere Bestellung."""
	esc = frappe.utils.escape_html
	zeilen = [f"<b>Arbeitsgang: {esc(ag_text(ag.bezeichnung, ag.eigenschaften))}</b>"]
	if ag.bestellung:
		zeilen.append(f"Unsere Bestellung: {esc(ag.bestellung)}")
	return richtext.bereinigen("<br>".join(zeilen))


@frappe.whitelist(methods=["POST"])
def anlegen(lieferant, positionen, lieferdatum=None, bemerkung="", adresse="", adresse_merken=0):
	"""Lieferschein an einen Lieferanten. `positionen`: { fertigungId, agId, sendungId, menge } für einen Fremd-Arbeitsgang
	(ohne sendungId entsteht die Sendung) oder { bezeichnung, menge, hinweis } für andere Ware (Beistellung, Rücksendung …)."""
	from cnc_one.api.lieferschein import lieferschein_ui

	nur_cnc()
	if isinstance(positionen, str):
		positionen = frappe.parse_json(positionen)
	if not positionen:
		frappe.throw(_("Der Lieferschein braucht mindestens eine Position."))
	if not lieferant or not frappe.db.exists("Lieferant", lieferant):
		frappe.throw(_("Bitte den Lieferanten wählen."))
	anschrift = [z.strip() for z in (adresse or "").splitlines() if z.strip()] or _adresse(lieferant)
	# in der Fertigung darf nicht jeder Stammdaten ändern: dann gilt die Anschrift nur für diesen Lieferschein
	if int(adresse_merken or 0) and (adresse or "").strip() and frappe.has_permission("Lieferant", "write"):
		l = frappe.get_doc("Lieferant", lieferant)
		l.adresse = "\n".join(anschrift)
		l.save()
	ls = frappe.new_doc("Lieferschein")
	ls.update({
		"art": LIEFERANT, "lieferant": lieferant, "status": "Bereit", "lieferdatum": lieferdatum or None, "einleitung": EINLEITUNG,
		"bemerkung": (bemerkung or "").strip(),
		# steht der Name schon in der Anschrift, nicht doppelt
		"lieferadresse": "\n".join(anschrift if anschrift and anschrift[0].lower().startswith(lieferant.lower()) else [lieferant] + anschrift),
	})
	fbs, sendungen = {}, []
	for p in positionen:
		menge = int(p.get("menge") or 0)
		if menge <= 0:
			frappe.throw(_("Die Liefermenge muss größer als null sein."))
		if not p.get("fertigungId"):
			if not (p.get("bezeichnung") or "").strip():
				frappe.throw(_("Jede freie Position braucht eine Bezeichnung."))
			ls.append("positionen", {"bezeichnung": p["bezeichnung"].strip()[:140], "menge": menge, "hinweis": richtext.bereinigen(p.get("hinweis") or "")})
			continue
		fb = fbs.get(p["fertigungId"]) or fbs.setdefault(p["fertigungId"], frappe.get_doc("Fertigungsbauteil", p["fertigungId"]))
		ag = fb.arbeitsgang(p.get("agId"))
		if ag.typ != "Fremd":
			frappe.throw(_("{0} ist keine Fremdvergabe.").format(ag.bezeichnung or _("Der Arbeitsgang")))
		if p.get("sendungId"):
			s = fb._sendung(ag.ag_id, p["sendungId"])
			if s in sendungen or s.lieferschein or s.datum_weg:
				frappe.throw(_("{0}: Die Sendung ist schon unterwegs oder hat schon einen Lieferschein.").format(fb.teilenummer or fb.name))
			s.menge = menge
		else:
			fb.sendung_anlegen(ag.ag_id, menge)
			s = fb.sendungen[-1]
		sendungen.append(s)
		# Lieferant am Arbeitsgang nachtragen; ist noch nichts anderes unterwegs, gilt der gewählte
		if not ag.lieferant or all(x in sendungen for x in fb.sendungen_von(ag.ag_id)):
			ag.lieferant = lieferant
		# Nummern nur, wenn alle Teile gehen: welche bei einer Teilmenge dabei sind, weiß nur die Werkstatt
		ganz = fb.serien_von and menge == fb.menge
		ls.append("positionen", {
			"bauteil": fb.bauteil or None, "teilenummer": fb.teilenummer, "bezeichnung": fb.bezeichnung, "zeichnungsnr": fb.zeichnungsnr, "menge": menge,
			"bezug_auftrag": fb.auftrag or "", "bezug_fertigung": fb.name, "bezug_ag": ag.ag_id,
			"arbeitsgang": ag_text(ag.bezeichnung, ag.eigenschaften)[:140], "material": fb.material or "", "hinweis": _hinweis(ag),
			"serien_von": fb.serien_von if ganz else 0, "serien_bis": fb.serien_bis if ganz else 0, "serien_stellen": fb.serien_stellen or STANDARD_STELLEN,
		})
	ls.insert()
	for s in sendungen:
		s.lieferschein = ls.name
	for fb in fbs.values():
		fb.save(ignore_permissions=True)
	return lieferschein_ui(ls)


# ----------------------------------------------------------------- Status: Fertigung mitziehen
def _sendungen(ls):
	"""[(Fertigungsbauteil, seine Sendungen mit diesem Lieferschein)]"""
	namen = list(dict.fromkeys(frappe.get_all("Fertigungssendung", filters={"lieferschein": ls, "parenttype": "Fertigungsbauteil"}, pluck="parent")))
	return [(d, [s for s in d.sendungen if s.lieferschein == ls]) for d in (frappe.get_doc("Fertigungsbauteil", n) for n in namen)]


def ware_ist_raus(doc):
	for fb, sendungen in _sendungen(doc.name):
		for s in sendungen:
			s.datum_weg = s.datum_weg or today()
			fb.neu_bewerten(fb.arbeitsgang(s.ag_id))
		fb.save(ignore_permissions=True)


def storniert(doc):
	betroffen = _sendungen(doc.name)
	if any(s.datum_zurueck for _fb, sendungen in betroffen for s in sendungen):
		frappe.throw(_("Die Ware ist schon zurück gebucht. Der Lieferschein lässt sich nicht mehr stornieren."))
	for fb, sendungen in betroffen:
		for s in sendungen:
			ag = fb.arbeitsgang(s.ag_id)
			fb.remove(s)
			fb.neu_bewerten(ag)
		fb.save(ignore_permissions=True)


def vor_buchung(fb, ag_id, sendung):
	"""„Ware weg“ oder „Ware zurück“ in der Fertigung: ist der Lieferschein der Sendung noch bereit, geht er damit raus.
	Liefert, ob sich dadurch das Fertigungsbauteil geändert hat (dann neu laden)."""
	from cnc_one.api.lieferschein import geliefert_setzen

	ls = fb._sendung(ag_id, sendung).lieferschein
	if ls and frappe.db.get_value("Lieferschein", ls, "status") == "Bereit":
		geliefert_setzen(ls)
		return True
	return False


def entfernen_pruefen(sendungen):
	"""Sendungen mit Lieferschein verschwinden nur über dessen Storno."""
	ls = next((s.lieferschein for s in sendungen if s.lieferschein), None)
	if ls:
		frappe.throw(_("Zu dieser Sendung gehört der Lieferschein {0}. Bitte zuerst den Lieferschein stornieren.").format(ls))
