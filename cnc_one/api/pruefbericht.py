"""Ausgaben eines Prüflaufs: Prüfbericht als PDF (Druckvorlage mit Firmenkopf, PDF/A-3), markierte Zeichnung (Balloons
eingebrannt), Excel, CSV und alles zusammen als ZIP; dazu der Versand per Mail.

Alles entsteht hier auf dem Server aus den gespeicherten Daten. Die Zeichnung wird nur gelesen; die markierte Fassung ist
eine Kopie mit einer zusätzlichen Ebene (pypdf + WeasyPrint), es geht nichts an fremde Dienste.
"""

import base64
import csv
import io
import json
import zipfile

import frappe

from cnc_one.logic import zeichnungsschutz
from frappe import _
from frappe.utils import getdate

from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import pruefplan as pp

SPALTEN_JE_BLOCK = 8
STATUS_TEXT = pp.STATUS_TEXT


def _lauf(id, recht="read"):
	nur_cnc()
	d = frappe.get_doc("Prueflauf", id)
	d.check_permission(recht)
	return d


def _dateiname(l, endung, zusatz=""):
	teil = "".join(c if c.isalnum() or c in "-_." else "_" for c in (l["teilenummer"] or "Teil"))
	return f"Pruefbericht_{teil}_{l['id']}{zusatz}.{endung}"


def _wert_text(m, w):
	if m.get("pruefung") == "lehre":
		return w.get("g") or ""
	return pp.de(w.get("w")) if w.get("w") is not None else ""


def _tabelle(l):
	"""Zeilen für alle Ausgaben: je Merkmal Texte, Werte je Spalte und Ergebnis."""
	from cnc_one.api.angebot import _bild

	je = {(w["m"], w["s"]): w for w in l["werte"]}
	info = l["pruefmittelInfo"]
	zeilen = []
	for m in l["merkmale"]:
		pm = info.get(l["pruefmittel"].get(m["key"]) or "", {})
		zeilen.append({
			"m": m, "nr": m["nr"], "bezeichnung": m["bezeichnung"], "nenn": m["nennText"] or pp.de(m["nenn"]), "einheit": m["einheit"],
			"toleranz": m.get("toleranzText") or pp.toleranz_text(m, l["allgKlasse"]),
			"grenzen": (f"{pp.de(m['grenzen'][0])} … {pp.de(m['grenzen'][1])}" if m.get("grenzen") else "") if "grenzen" in m else pp.grenzen_text(m, l["allgKlasse"]),
			"pruefmittel": pm.get("text", ""), "bild": _bild(m["ausschnitt"]) if m.get("imBericht") and m.get("ausschnitt") else "",
			"werte": [_wert_text(m, je.get((m["key"], s), {})) for s in range(len(l["spalten"]))],
			"status": l["bewertung"]["einzel"].get(m["key"], []), "gesamt": l["bewertung"]["zeile"].get(m["key"], "offen"),
		})
	return zeilen


# ----------------------------------------------------------------- PDF
def pdf_erzeugen(d):
	from cnc_one.api.belegdruck import _vorlage
	from cnc_one.api.firma import firma_ui
	from cnc_one.api.pruefplan import charge_text, lauf_ui
	from cnc_one.logic import pdf

	l = lauf_ui(d)
	zeilen = _tabelle(l)
	n = len(l["spalten"])
	bloecke = [list(range(i, min(i + SPALTEN_JE_BLOCK, n))) for i in range(0, max(n, 1), SPALTEN_JE_BLOCK)]
	fb = frappe.db.get_value("Fertigungsbauteil", d.fertigungsbauteil, ["zeichnungsnr", "material", "kunden_serialnr", "auftrag"], as_dict=True) or frappe._dict()
	bestellung = frappe.db.get_value("Auftrag", fb.auftrag, "kundenbestellnr") if fb.auftrag else ""
	firma = firma_ui()
	html = _vorlage("pruefbericht_pdf.html", {
		"l": l, "f": firma, "zeilen": zeilen, "bloecke": bloecke, "fb": fb, "bestellung": bestellung or "",
		"klasse": f"ISO 2768-{l['allgKlasse']} ({pp.KLASSE_TEXT.get(l['allgKlasse'], '')})", "status_text": STATUS_TEXT,
		"datum": getdate(d.datum) if d.datum else None,
		"bestelldatum": getdate(l["material"]["bestelldatum"]) if l["material"]["bestelldatum"] else None, "charge_text": charge_text,
		"stempel": "ERSETZT" if d.status == "Ersetzt" else ("ENTWURF" if d.status == "Offen" else ""),
	})
	return pdf.pdf_a3(html, titel=f"Prüfbericht {d.name}", autor=firma.get("firmenname", ""))


def pdf_ablegen(d):
	"""Das endgültige PDF am Prüflauf (beim Abschluss)."""
	from cnc_one.api.belegdruck import _ablegen
	from cnc_one.api.pruefplan import _berichtname

	return _ablegen("Prueflauf", d, _berichtname(d), False, lambda: pdf_erzeugen(d), neu=True)


def _pdf(d):
	"""Abgeschlossen: das abgelegte PDF; offen: frisch erzeugt (mit „Entwurf“)."""
	from cnc_one.api.pruefplan import _berichtname

	if d.status != "Offen":
		name = frappe.db.get_value("File", {"attached_to_doctype": "Prueflauf", "attached_to_name": d.name, "file_name": _berichtname(d)}, "name")
		if name:
			with open(frappe.get_doc("File", name).get_full_path(), "rb") as fh:
				return fh.read()
	return pdf_erzeugen(d)


# ----------------------------------------------------------------- markierte Zeichnung
def _datei_lesen(url):
	from cnc_one.api.angebot import _bild

	pfad = _bild(url)
	if not pfad:
		frappe.throw(_("Die Zeichnung ist nicht zu finden."))
	with open(pfad[len("file://"):], "rb") as fh:
		return fh.read()


def zeichnung_markiert(zeichnung, merkmale, stil):
	"""Original-PDF mit eingebrannten Balloons. Balloons sind in PDF-Punkten der Seite (Ursprung unten links)."""
	from pypdf import PdfReader, PdfWriter, Transformation
	from weasyprint import HTML

	reader = PdfReader(io.BytesIO(_datei_lesen(zeichnung)))
	writer = PdfWriter(clone_from=reader)
	r = float(stil.get("radiusMm") or 4) * 72 / 25.4
	schrift = float(stil.get("schrift") or 10)
	farbe = stil.get("farbe") or "#dc2626"
	for i, seite in enumerate(writer.pages):
		hier = [m for m in merkmale if int(m.get("seite") or 0) == i]
		if not hier:
			continue
		mb = seite.mediabox
		x0, y0, w, h = float(mb.left), float(mb.bottom), float(mb.width), float(mb.height)
		kreise = "".join(
			f'<div style="left:{float(m["x"]) - x0 - r:.2f}pt;top:{h - (float(m["y"]) - y0) - r:.2f}pt">{int(m["nr"])}</div>' for m in hier
		)
		html = (
			f"<style>@page{{size:{w:.2f}pt {h:.2f}pt;margin:0}}body{{margin:0}}"
			f"div{{position:absolute;width:{2 * r:.2f}pt;height:{2 * r:.2f}pt;display:flex;align-items:center;justify-content:center;border:1pt solid {farbe};border-radius:50%;"
			f"box-sizing:border-box;line-height:1;font:bold {schrift:.1f}pt sans-serif;color:{farbe};background:rgba(255,255,255,0.75)}}</style>{kreise}"
		)
		ebene = PdfReader(io.BytesIO(HTML(string=html).write_pdf())).pages[0]
		seite.merge_transformed_page(ebene, Transformation().translate(x0, y0))
	out = io.BytesIO()
	writer.write(out)
	return out.getvalue()


def _zeichnung_des_laufs(d):
	from cnc_one.api.pruefplan import _json, _stil, merkmal_ui

	if d.status != "Offen":
		stand = _json(d.stand, {})
		return stand.get("zeichnung"), stand.get("merkmale") or [], stand.get("stil") or {}
	p = frappe.get_doc("Pruefplan", d.pruefplan)
	return p.zeichnung, [merkmal_ui(r) for r in p.merkmale], _stil(p.stil)


# ----------------------------------------------------------------- Excel und CSV
FUELLUNG = {"ok": "FFDCFCE7", "nok": "FFFDE2E2", "offen": "FFF1F2F5"}


def excel(d):
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Font, PatternFill
	from openpyxl.utils import get_column_letter

	from cnc_one.api.pruefplan import charge_text, lauf_ui

	l = lauf_ui(d)
	zeilen = _tabelle(l)
	wb = Workbook()
	ws = wb.active
	ws.title = "Prüfbericht"
	kopf = [
		("Prüfbericht", l["id"] + (f" (Fassung {l['fassung']})" if l["fassung"] > 1 else "")), ("Kunde", l["kundeName"]), ("Auftrag", l["auftragId"]),
		("Teilenummer", l["teilenummer"]), ("Bezeichnung", l["name"]), ("Revision", l["revision"]), ("Allgemeintoleranz", f"ISO 2768-{l['allgKlasse']}"),
		("Art", l["art"] + (" (Stichprobe)" if l["stichprobe"] else "")), ("Prüfer", l["pruefer"]), ("Datum", getdate(l["datum"]) if l["datum"] else ""),
		("Ergebnis", l["ergebnis"]), ("Status", l["status"]),
		("Ihre Bestellnummer", l["material"]["bestellnr"]), ("Einkäufer", l["material"]["einkaeufer"]),
		("Werkstoff", " · ".join(x for x in (l["material"]["werkstoff"], l["material"]["rohteil"]) if x)),
		("Materialcharge", "; ".join(charge_text(c) for c in l["material"]["chargen"])),
	]
	for i, (k, v) in enumerate(kopf, start=1):
		ws.cell(i, 1, k).font = Font(bold=True)
		c = ws.cell(i, 2, _sicher(v))
		if k == "Datum" and v:
			c.number_format = "DD.MM.YYYY"
	start = len(kopf) + 2
	titel = ["Nr.", "Merkmal", "Nennmaß", "Toleranz", "Grenzen", "Einheit", "Prüfmittel", *l["spalten"], "Ergebnis"]
	for j, t in enumerate(titel, start=1):
		c = ws.cell(start, j, _sicher(t))
		c.font = Font(bold=True)
		c.fill = PatternFill("solid", fgColor="FFEEF0F3")
	je = {(w["m"], w["s"]): w for w in l["werte"]}
	for i, z in enumerate(zeilen, start=start + 1):
		m = z["m"]
		werte = [z["nr"], z["bezeichnung"], z["nenn"], z["toleranz"], z["grenzen"], z["einheit"], z["pruefmittel"]]
		for j, v in enumerate(werte, start=1):
			ws.cell(i, j, _sicher(v)).alignment = Alignment(wrap_text=True, vertical="top")
		for s in range(len(l["spalten"])):
			w = je.get((m["key"], s), {})
			wert = w.get("g") or None if m["pruefung"] == "lehre" else w.get("w")
			c = ws.cell(i, 8 + s, wert)
			if isinstance(wert, (int, float)):
				c.number_format = "0.0###"
			c.fill = PatternFill("solid", fgColor=FUELLUNG[z["status"][s] if s < len(z["status"]) else "offen"])
		c = ws.cell(i, 8 + len(l["spalten"]), STATUS_TEXT[z["gesamt"]])
		c.fill = PatternFill("solid", fgColor=FUELLUNG[z["gesamt"]])
		c.font = Font(bold=True)
	# Ergebnis je Teil
	if zeilen:
		i = start + len(zeilen) + 1
		ws.cell(i, 7, "Ergebnis je Teil").font = Font(bold=True)
		for s, st in enumerate(l["bewertung"].get("teile", [])):
			c = ws.cell(i, 8 + s, STATUS_TEXT[st])
			c.fill = PatternFill("solid", fgColor=FUELLUNG[st])
			c.font = Font(bold=True)
		c = ws.cell(i, 8 + len(l["spalten"]), STATUS_TEXT[l["bewertung"]["gesamt"]])
		c.fill = PatternFill("solid", fgColor=FUELLUNG[l["bewertung"]["gesamt"]])
		c.font = Font(bold=True)
	breiten = [6, 32, 14, 24, 18, 8, 26] + [11] * len(l["spalten"]) + [10]
	for j, b in enumerate(breiten, start=1):
		ws.column_dimensions[get_column_letter(j)].width = b
	ws.freeze_panes = ws.cell(start + 1, 3)
	out = io.BytesIO()
	wb.save(out)
	return out.getvalue()


def _sicher(v):
	"""Text, den Excel/Calc als Formel lesen würde (= + - @ Tab CR am Anfang), mit Apostroph entschärfen."""
	if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
		return "'" + v
	return v


def csv_text(d):
	from cnc_one.api.pruefplan import lauf_ui

	l = lauf_ui(d)
	zeilen = _tabelle(l)
	out = io.StringIO()
	w = csv.writer(out, delimiter=";", lineterminator="\r\n", quoting=csv.QUOTE_MINIMAL)
	w.writerow(["Nr.", "Merkmal", "Nennmaß", "Toleranz", "Grenzen", "Einheit", "Prüfmittel", *[_sicher(s) for s in l["spalten"]], "Ergebnis"])
	for z in zeilen:
		# Messwerte sind Zahlen mit Komma (Excel liest sie als Zahl); alles Freitextliche wird entschärft
		w.writerow([z["nr"], *[_sicher(x) for x in (z["bezeichnung"], z["nenn"], z["toleranz"], z["grenzen"], z["einheit"], z["pruefmittel"])], *z["werte"], STATUS_TEXT[z["gesamt"]]])
	if zeilen:
		w.writerow(["", "", "", "", "", "", "Ergebnis je Teil", *[STATUS_TEXT[t] for t in l["bewertung"].get("teile", [])], STATUS_TEXT[l["bewertung"]["gesamt"]]])
	return ("﻿" + out.getvalue()).encode("utf-8")


# ----------------------------------------------------------------- Abruf
ARTEN = {
	"pdf": ("application/pdf", "pdf"),
	"zeichnung": ("application/pdf", "pdf"),
	"xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
	"csv": ("text/csv", "csv"),
	"zip": ("application/zip", "zip"),
}


def erzeugen(d, art):
	l = {"id": d.name, "teilenummer": d.teilenummer}
	if art == "pdf":
		return _dateiname(l, "pdf"), _pdf(d)
	if art == "zeichnung":
		z, merkmale, stil = _zeichnung_des_laufs(d)
		return _dateiname(l, "pdf", "_Zeichnung"), zeichnung_markiert(z, merkmale, stil)
	if art == "xlsx":
		return _dateiname(l, "xlsx"), excel(d)
	if art == "csv":
		return _dateiname(l, "csv"), csv_text(d)
	if art == "zip":
		puffer = io.BytesIO()
		with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
			for teil in ("pdf", "zeichnung", "xlsx", "csv"):
				name, inhalt = erzeugen(d, teil)
				z.writestr(name, inhalt)
		return _dateiname(l, "zip"), puffer.getvalue()
	frappe.throw(_("Unbekannte Ausgabe {0}.").format(art))


@frappe.whitelist(methods=["POST"])
def ausgabe(id, art):
	"""Eine Ausgabe des Prüflaufs zum Herunterladen: { name, typ, inhalt (base64) }."""
	d = _lauf(id)
	if art not in ARTEN:
		frappe.throw(_("Unbekannte Ausgabe {0}.").format(art))
	if art in ("pdf", "zeichnung", "zip"):  # enthalten die Originalzeichnung; Messwerte (Excel/CSV) gehen immer
		zeichnungsschutz.pruefbericht_pruefen()
	name, inhalt = erzeugen(d, art)
	return {"name": name, "typ": ARTEN[art][0], "inhalt": base64.b64encode(inhalt).decode()}


@frappe.whitelist(methods=["POST"])
def plan_zeichnung(id):
	"""Markierte Zeichnung eines Prüfplans (ohne Messwerte), z. B. zum Ausdrucken für die Messung."""
	nur_cnc()
	from cnc_one.api.pruefplan import _stil, merkmal_ui

	p = frappe.get_doc("Pruefplan", id)
	p.check_permission("read")
	# ohne Recht auf das Original: die Ballons auf der freigegebenen Fassung ohne Kundendaten (gleiche Seitengröße)
	url = p.zeichnung if zeichnungsschutz.darf_pruefbericht() else zeichnungsschutz.fuer_benutzer(p.zeichnung)
	if not url:
		frappe.throw(_("Die Zeichnung ist noch nicht geschwärzt und freigegeben; ohne Kundendaten gibt es sie noch nicht."))
	inhalt = zeichnung_markiert(url, [merkmal_ui(r) for r in p.merkmale], _stil(p.stil))
	teil = "".join(c if c.isalnum() or c in "-_." else "_" for c in (p.teilenummer or "Teil"))
	return {"name": f"Pruefplan_{teil}_{p.name}.pdf", "typ": "application/pdf", "inhalt": base64.b64encode(inhalt).decode()}


# ----------------------------------------------------------------- Mail
MAIL_VORLAGE = (
	"{anrede},\n\nanbei erhalten Sie den Prüfbericht {lauf} zu {teil}{bestellung}.\n\n"
	"Mit freundlichen Grüßen\n{absender}"
)


@frappe.whitelist(methods=["POST"])
def mail_vorschlag(id):
	from cnc_one.api.einstellung import absender_fuer
	from cnc_one.api.firma import firma_ui
	from cnc_one.api.mail import _Platzhalter, _ab_empfaenger, _anrede
	from cnc_one.logic import mail

	d = _lauf(id)
	s = mail.einstellungen()
	a = frappe.get_doc("Auftrag", d.auftrag) if d.auftrag else None
	an = _ab_empfaenger(a) if a else ""
	firma = firma_ui().get("firmenname", "")
	bestellung = f" (Ihre Bestellung {a.kundenbestellnr})" if a and a.kundenbestellnr else (f" (Auftrag {d.auftrag})" if d.auftrag else "")
	werte = _Platzhalter(anrede=_anrede(d.kunde, (an or "").lower()), lauf=d.name, teil=d.teilenummer or "", bestellung=bestellung, absender=absender_fuer(firma, s.absender_name)[0], firma=firma)
	return {
		"an": an, "cc": "", "betreff": f"Prüfbericht {d.teilenummer or ''} – {d.name}".strip(), "text": MAIL_VORLAGE.format_map(werte),
		"bereit": bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False)),
		"anhaenge": [{"art": "pdf", "text": "Prüfbericht (PDF)", "an": True}, {"art": "zeichnung", "text": "Markierte Zeichnung (PDF)", "an": True}, {"art": "xlsx", "text": "Messwerte (Excel)", "an": False}, {"art": "csv", "text": "Messwerte (CSV)", "an": False}],
	}


@frappe.whitelist(methods=["POST"])
def mail_senden(id, an, cc="", betreff="", text="", anhaenge=None):
	"""Schickt den Prüfbericht (und auf Wunsch Zeichnung, Excel, CSV) über das Postfach; Kopie in „Gesendet“."""
	zeichnungsschutz.pruefbericht_pruefen()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import validate_email_address

	from cnc_one.api.einstellung import absender_fuer
	from cnc_one.api.firma import firma_ui
	from cnc_one.api.mail import _adressliste, antwort_html
	from cnc_one.logic import mail

	d = _lauf(id, "write")
	if d.status == "Offen":
		frappe.throw(_("Bitte den Prüflauf zuerst abschließen."))
	anhaenge = json.loads(anhaenge) if isinstance(anhaenge, str) else (anhaenge or ["pdf"])
	anhaenge = [a for a in anhaenge if a in ("pdf", "zeichnung", "xlsx", "csv")] or ["pdf"]
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))
	s = mail.einstellungen()
	msg = EmailMessage()
	msg["From"] = formataddr((absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1], s.benutzer or ""))
	msg["To"] = ", ".join(an_liste)
	if cc_liste:
		msg["Cc"] = ", ".join(cc_liste)
	msg["Subject"] = betreff.strip()
	msg["Date"] = formatdate(localtime=True)
	msg["Message-ID"] = make_msgid(domain=(s.benutzer or "cnc-one.local").rsplit("@", 1)[-1])
	msg.set_content(text or "")
	msg.add_alternative(antwort_html(text), subtype="html")
	for art in anhaenge:
		name, inhalt = erzeugen(d, art)
		haupt, unter = ARTEN[art][0].split("/", 1)
		msg.add_attachment(inhalt, maintype=haupt, subtype=unter, filename=name)
	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Prueflauf", d.name))
	hinweis = mail.gesendet_ablegen(s, msg)
	d.add_comment("Info", _("Prüfbericht per Mail an {0} geschickt.").format(msg["To"]))
	return {"ok": True, "hinweis": hinweis}
