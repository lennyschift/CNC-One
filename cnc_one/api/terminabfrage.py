"""Liefertermin-Abfrage eines Kunden aus dem Posteingang beantworten.

Je Zeile der Kundentabelle: unser Auftrag (Bestellnummer + Position, sonst Teilenummer), Bauteil mit Bild, Lieferstand,
Fertigungsstand mit Arbeitsgängen, Liefertermin beim Kunden und „Fertig bis“. Vorschlag für Liefermenge und Avisiertes
Lieferdatum aus unseren Daten, änderbar, mit Teillieferungen. Die Antwort geht als Antwort auf dieselbe Mail zurück,
mit der Tabelle des Kunden, in der nur die gelben Felder ausgefüllt sind (Teillieferung = kopierte Zeile).
"""

import json
import mimetypes
import re

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from cnc_one.api import bauteil as bauteil_api
from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import fertigung as regel
from cnc_one.logic import lieferung, mail
from cnc_one.logic import terminabfrage as ta
from cnc_one.logic.daten import datum, iso

OFFEN = ("Offen", "In Fertigung", "Fertig")


# ----------------------------------------------------------------- Tabelle finden
def tabellen_roh(html):
	"""Alle Tabellen (ohne verschachtelte) als Raster mit genau einer Zeile je <tr> (Indizes passen zur Antwort)."""
	from bs4 import BeautifulSoup

	return [mail._raster(t) for t in BeautifulSoup(html or "", "html.parser").find_all("table") if not t.find("table")]


def erkennen_html(html):
	return ta.erkennen(tabellen_roh(html)) if html and "<table" in html.lower() else None


def quelle(d):
	"""(Nachricht, Raster der Tabelle, Erkennung) der neuesten eingegangenen Mail mit einer Liefertermin-Tabelle, sonst None."""
	for n in sorted((n for n in d.nachrichten if n.richtung == "Eingang" and n.html), key=lambda x: (x.datum or d.datum, x.idx), reverse=True):
		tabellen = tabellen_roh(n.html)
		erkannt = ta.erkennen(tabellen)
		if erkannt:
			return n, tabellen[erkannt["tabelle"]], erkannt
	return None


# ----------------------------------------------------------------- Abgleich mit den Aufträgen
def _auftraege(kunde):
	filters = {"status": ["!=", "Storniert"]}
	if kunde:
		filters["kunde"] = kunde
	namen = frappe.get_all("Auftrag", filters=filters, pluck="name", order_by="creation desc", limit_page_length=2000)
	return [frappe.get_doc("Auftrag", n) for n in namen]


def _passt_teil(a, b):
	a, b = ta.teilenummer(a), ta.teilenummer(b)
	if not a or not b:
		return 0
	if a == b:
		return 2
	# Index angehängt (F31103141AB ↔ F31103141)
	kurz, lang = sorted((a, b), key=len)
	return 1 if len(kurz) >= 6 and lang.startswith(kurz) else 0


def _passt_position(p, material):
	"""Wie _passt_teil, aber für eine Auftragsposition: hat sie keine Teilenummer (ältere Positionen, Nummer nur im Namen
	wie „BMW-00011-90-3-001“ oder „P28 939 215 AA THREAD PLATE“), zählt die Nummer, wenn sie im Namen steht."""
	if p.teilenummer:
		return _passt_teil(p.teilenummer, material)
	m, name = ta.teilenummer(material), ta.teilenummer(p.bezeichnung)
	if len(m) < 6 or not name:
		return 0
	if name.startswith(m):
		rest = name[len(m):]
		return 2 if not rest or not rest[:1].isdigit() else 0
	return 1 if m in name else 0


def zuordnen(gruppe, auftraege):
	"""(Auftrag, Position, sicher, grund) zu einer Gruppe von Kundenzeilen oder (None, None, False, grund)."""
	z = gruppe["zeilen"][0]
	bnr, pos, mat = ta.nummer(z["bestellung"]), ta.nummer(z["position"]), z["material"]
	mit_bnr = [a for a in auftraege if a.kundenbestellnr and ta.nummer(a.kundenbestellnr) == bnr]
	for a in mit_bnr:
		for p in a.positionen:
			if not p.entfallen and p.bestellposition and ta.nummer(p.bestellposition) == pos:
				return a, p, True, ""
	for a in mit_bnr:
		treffer = sorted(((_passt_position(p, mat), p) for p in a.positionen if not p.entfallen), key=lambda x: -x[0])
		if treffer and treffer[0][0] and (len(treffer) == 1 or treffer[1][0] < treffer[0][0]):
			return a, treffer[0][1], True, _("Position über die Teilenummer gefunden")
	if mit_bnr:
		return None, None, False, _("Bestellung {0} gefunden, aber keine passende Position").format(z["bestellung"])
	# ohne passende Bestellnummer: offene Position desselben Teils (unsicher, bitte prüfen)
	kandidaten = [(a, p) for a in auftraege if a.status in OFFEN for p in a.positionen if not p.entfallen and _passt_position(p, mat) == 2]
	if len(kandidaten) == 1:
		return kandidaten[0][0], kandidaten[0][1], False, _("Bestellnummer passt nicht, nur über die Teilenummer zugeordnet")
	return None, None, False, _("Keine Bestellung {0} bei uns gefunden").format(z["bestellung"])


def _fertigung(auftrag, key):
	name = frappe.db.get_value("Fertigungsbauteil", {"auftrag": auftrag, "auftragsposition_key": key}, "name")
	if not name:
		return None
	fb = frappe.get_doc("Fertigungsbauteil", name)
	return {
		"id": fb.name, "status": fb.status, "menge": fb.menge or 0, "produziert": fb.produziert or 0,
		"fertigBis": datum(fb.fertig_bis), "fertigBisFest": bool(fb.fertig_bis_fest), "prioritaet": fb.prioritaet,
		"arbeitsgaenge": [
			{"name": a.bezeichnung or "", "typ": a.typ, "status": a.status, "gebucht": a.gebucht or 0, "maschine": a.maschine or "", "lieferant": a.lieferant or ""}
			for a in fb.arbeitsgaenge
		],
	}


def _lieferscheine(eintrag):
	out = []
	for ls in (eintrag or {}).get("lieferscheine") or []:
		v = frappe.db.get_value("Lieferschein", ls["id"], ["lieferdatum", "geliefert_am", "creation"], as_dict=True) or {}
		out.append({**ls, "datum": datum(v.get("geliefert_am") or v.get("lieferdatum") or v.get("creation"))})
	return out


def vorschlag(bestellt, geliefert, kunde_menge, termin, fb, vorlauf, heute=None, zuletzt=""):
	"""Vorschlag für die Antwort: [{menge, datum}] und ein Hinweis. Menge = offene Menge (bei uns; ist sie beim Kunden
	kleiner, seine), Datum = Liefertermin beim Kunden. Ist der Termin vorbei und noch etwas offen: nächster möglicher Tag
	(heute bzw. Fertig bis plus Versandvorlauf). Schon alles geliefert: gelieferte Menge mit dem Tag der letzten Lieferung
	(`zuletzt`), damit der Kunde sieht, dass die Ware unterwegs bzw. da ist."""
	heute = getdate(heute or today())
	offen = max(0, (bestellt or 0) - (geliefert or 0))
	if offen <= 0:
		menge = min(geliefert or 0, kunde_menge) if kunde_menge else (geliefert or 0)
		return [{"menge": menge, "datum": zuletzt or ""}], _("Vollständig geliefert")
	menge = min(offen, kunde_menge) if kunde_menge else offen
	if not termin:
		return [{"menge": menge, "datum": ""}], _("Kein Liefertermin im Auftrag")
	t = getdate(termin)
	if t < heute:
		basis = max(heute, getdate(fb["fertigBis"])) if fb and fb.get("fertigBis") and fb.get("status") != "Fertig" else heute
		neu = regel.arbeitstage_vor(basis, vorlauf if not (fb and fb.get("status") == "Fertig") else 1)
		return [{"menge": menge, "datum": str(neu)}], _("Liefertermin {0} ist überschritten").format(ta.datum_de(str(t)))
	return [{"menge": menge, "datum": str(t)}], ""


def _gespeichert(d):
	try:
		return json.loads(d.terminabfrage) if isinstance(d.terminabfrage, str) and d.terminabfrage else (d.terminabfrage or {})
	except ValueError:
		return {}


def auswerten(d):
	q = quelle(d)
	if not q:
		return None
	n, tabelle, erkannt = q
	gespeichert = _gespeichert(d)
	antworten = (gespeichert.get("zeilen") or {}) if gespeichert.get("nachricht") == n.message_id else {}
	auftraege = _auftraege(d.kunde)
	vorlauf = regel.versand_vorlauf()
	geliefert_cache = {}
	benutzt = set()
	gruppen = []
	for g in ta.gruppieren(ta.zeilen(tabelle, erkannt)):
		erste = g["zeilen"][0]
		a, p, sicher, grund = zuordnen(g, auftraege)
		eintrag = {
			"schluessel": g["schluessel"], "indizes": [z["index"] for z in g["zeilen"]],
			"kunde": {k: erste[k] for k in ("bestellung", "position", "material", "bezeichnung", "bestellmenge", "einheit", "bedarf")},
			"bisher": [{"menge": z["liefermenge"], "datum": z["avisiert"]} for z in g["zeilen"] if z["liefermenge"] is not None or z["avisiert"]],
			"sicher": sicher, "grund": grund, "auftrag": None,
		}
		if a:
			benutzt.add((a.name, p.position_key))
			if a.name not in geliefert_cache:
				geliefert_cache[a.name] = lieferung.geliefert_je_position(a.name)
			lief = geliefert_cache[a.name].get(p.position_key) or {}
			geliefert = lief.get("menge", 0)
			fb = _fertigung(a.name, p.position_key)
			scheine = _lieferscheine(lief)
			zuletzt = max((x["datum"] for x in scheine if x.get("datum")), default="")
			vor, hinweis = vorschlag(p.menge, geliefert, erste["bestellmenge"], p.liefertermin, fb, vorlauf, zuletzt=zuletzt)
			eintrag["auftrag"] = {
				"id": a.name, "posKey": p.position_key, "bestellnr": a.kundenbestellnr or "", "bestellposition": p.bestellposition or "",
				"teil": {
					"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "bauteilId": p.bauteil or "", "revision": p.revision or "",
					"bild": bauteil_api.bild_zur_auftragsposition(a.name, p.position_key, p.bauteil) or "",
				},
				"bestellt": p.menge or 0, "geliefert": geliefert, "lieferstatus": lieferung.lieferstatus(p.menge or 0, geliefert),
				"lieferscheine": scheine, "termin": datum(p.liefertermin), "fertigung": fb,
			}
			eintrag["vorschlag"], eintrag["hinweis"] = vor, hinweis
		else:
			eintrag["vorschlag"], eintrag["hinweis"] = [], ""
		eintrag["antwort"] = antworten.get(g["schluessel"])
		gruppen.append(eintrag)

	# Bei uns offen, aber nicht in der Liste des Kunden
	fehlend = []
	if d.kunde:
		for a in auftraege:
			if a.status not in ("Offen", "In Fertigung", "Fertig"):
				continue
			gel = geliefert_cache.get(a.name)
			for p in a.positionen:
				if p.entfallen or (a.name, p.position_key) in benutzt:
					continue
				if gel is None:
					gel = geliefert_cache[a.name] = lieferung.geliefert_je_position(a.name)
				menge = (gel.get(p.position_key) or {}).get("menge", 0)
				if menge >= (p.menge or 0):
					continue
				fehlend.append({
					"auftragId": a.name, "posKey": p.position_key, "bestellnr": a.kundenbestellnr or "", "bestellposition": p.bestellposition or "",
					"teil": {"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "bild": bauteil_api.bild_zur_auftragsposition(a.name, p.position_key, p.bauteil) or ""},
					"bestellt": p.menge or 0, "geliefert": menge, "termin": datum(p.liefertermin),
				})
	return {
		"nachricht": {"messageId": n.message_id, "datum": iso(n.datum), "vonName": n.von_name or n.von_email, "vonEmail": n.von_email, "betreff": n.betreff or d.betreff},
		"spalten": erkannt["spalten"], "kopf": tabelle[erkannt["kopf"]], "antwortSpalten": [r for r in ta.ANTWORT if r in erkannt["spalten"]],
		"gruppen": gruppen, "fehlend": fehlend, "versandVorlauf": vorlauf,
		"gespeichertAm": gespeichert.get("gespeichertAm") or "", "gesendetAm": gespeichert.get("gesendetAm") or "",
		"gesendetAn": gespeichert.get("gesendetAn") or "",
	}


# ----------------------------------------------------------------- API
def _mail(id):
	nur_cnc()
	d = frappe.get_doc("Mail Anfrage", id)
	d.check_permission("read")
	return d


@frappe.whitelist(methods=["POST"])
def laden(id):
	d = _mail(id)
	ergebnis = auswerten(d)
	if not ergebnis:
		frappe.throw(_("In dieser Mail wurde keine Liefertermin-Tabelle erkannt (Spalten Bestellung, Position, Liefermenge/Lieferdatum)."))
	return {"id": d.name, "kundeId": d.kunde or "", "kundeName": d.kunde_name or "", "status": d.status, **ergebnis}


def _bereinigt(zeilen):
	"""{ schluessel: [{menge, datum}] } aus der Oberfläche prüfen: Menge ganze Zahl ≥ 0, Datum ISO oder leer."""
	if isinstance(zeilen, str):
		zeilen = json.loads(zeilen or "{}")
	out = {}
	for k, eintraege in (zeilen or {}).items():
		liste = []
		for e in eintraege or []:
			menge = max(0, cint(e.get("menge")))
			d = str(e.get("datum") or "")[:10]
			if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
				frappe.throw(_("Ungültiges Datum {0}.").format(d))
			liste.append({"menge": menge, "datum": d})
		out[str(k)[:200]] = liste
	return out


def _speichern(d, n, zeilen, **mehr):
	alt = _gespeichert(d)
	neu = {**(alt if alt.get("nachricht") == n.message_id else {}), "nachricht": n.message_id, "zeilen": zeilen, "gespeichertAm": iso(frappe.utils.now_datetime()), **mehr}
	d.db_set("terminabfrage", json.dumps(neu, ensure_ascii=False), update_modified=False)
	if d.status == "Neu":
		d.db_set("status", "In Bearbeitung", update_modified=False)
	return neu


@frappe.whitelist(methods=["POST"])
def speichern(id, zeilen=None):
	"""Unsere Antworten zwischenspeichern (noch nicht senden)."""
	d = _mail(id)
	d.check_permission("write")
	q = quelle(d)
	if not q:
		frappe.throw(_("Keine Liefertermin-Tabelle in dieser Mail."))
	_speichern(d, q[0], _bereinigt(zeilen))
	return laden(id)


def _antworten_je_zeile(ergebnis, zeilen):
	"""Antworten je Gruppe → je Tabellenzeile (erste Zeile der Gruppe; weitere Kundenzeilen derselben Position fallen weg,
	unsere Aufteilung gilt). Gruppen ohne Antwort bleiben, wie der Kunde sie geschickt hat."""
	out = {}
	for g in ergebnis["gruppen"]:
		# ohne Antwort (oder leer) bleibt die Zeile, wie der Kunde sie geschickt hat
		if not zeilen.get(g["schluessel"]):
			continue
		eintraege = zeilen[g["schluessel"]]
		out[g["indizes"][0]] = eintraege
		for i in g["indizes"][1:]:
			out[i] = []
	return out


def antwort_tabelle(d, zeilen):
	"""(Nachricht, ausgefüllte Tabelle als HTML, Anzahl ausgefüllter Zeilen, Auswertung)."""
	q = quelle(d)
	if not q:
		frappe.throw(_("Keine Liefertermin-Tabelle in dieser Mail."))
	n, _tabelle, erkannt = q
	ergebnis = auswerten(d)
	html, anzahl = ta.tabelle_ausfuellen(n.html, erkannt, _antworten_je_zeile(ergebnis, zeilen))
	return n, ta.nur_tabelle(html, erkannt), anzahl, ergebnis


MARKE = "[Tabelle]"
VORLAGE = (
	"{anrede},\n\nanbei erhalten Sie die Übersicht Ihrer offenen Bestellungen mit unseren aktuellen Liefermengen und "
	"Lieferterminen (gelb markierte Felder):\n\n" + MARKE + "\n\nMit freundlichen Grüßen\n{absender}"
)


def _absaetze(text):
	from frappe.utils import escape_html

	return "".join(
		'<p style="margin:0 0 12px">' + escape_html(a.strip("\n")).replace("\n", "<br>") + "</p>"
		for a in re.split(r"\n\s*\n", (text or "").strip()) if a.strip()
	)


def antwort_html(text, tabelle, n, ganz=True):
	"""Unsere Antwort: Text, an der Stelle [Tabelle] die ausgefüllte Tabelle (fehlt die Marke: unter dem Text), darunter
	die Mail des Kunden so, wie sie kam."""
	from frappe.utils import escape_html

	from cnc_one.api import mail as mail_api

	text = text or ""
	vor, marke, nach = text.partition(MARKE)
	if not marke:
		vor, nach = text, ""
	teile = [
		'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;color:#1c1c1c">',
		_absaetze(vor), f'<div style="margin:0 0 12px">{tabelle}</div>', _absaetze(nach),
	]
	if n:
		teile.append(f'<div style="margin-top:24px;color:#555">{escape_html(mail_api._zitat_kopf(n))}</div>')
		teile.append(f'<blockquote style="margin:6px 0 0;padding:0 0 0 12px;border-left:2px solid #ccc;color:#333">{n.html or ""}</blockquote>')
	teile.append("</div>")
	koerper = "".join(teile)
	return f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>{koerper}</body></html>' if ganz else koerper


@frappe.whitelist(methods=["POST"])
def vorschau(id, zeilen=None, text=None):
	"""Die Antwort-Mail zur Ansicht: an, cc, Betreff, Text und das HTML mit der ausgefüllten Tabelle. Mit `text`
	(im Dialog geändert) nur das HTML dazu neu."""
	from cnc_one.api import mail as mail_api
	from cnc_one.api.einstellung import absender_fuer
	from cnc_one.api.firma import firma_ui

	d = _mail(id)
	zeilen = _bereinigt(zeilen)
	n, html, anzahl, _e = antwort_tabelle(d, zeilen)
	s = mail.einstellungen()
	eigene = (s.benutzer or "").lower()
	an = n.von_email
	cc = [x for x in dict.fromkeys(mail_api._adressliste(n.an, n.cc)) if x not in (eigene, an)]
	firma = firma_ui().get("firmenname", "")
	if text is None:
		text = VORLAGE.format_map(mail_api._Platzhalter(anrede=mail_api._anrede(d.kunde, (an or "").lower()), absender=absender_fuer(firma, s.absender_name)[0], firma=firma))
	bereit = bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False))
	return {
		"an": an, "cc": ", ".join(cc), "betreff": mail_api.antwort_betreff(n.betreff or d.betreff), "text": text,
		"html": antwort_html(text, html, n, ganz=False), "zeilen": anzahl,
		"bereit": bereit, "absender": s.benutzer or "",
	}


def termine_uebernehmen(ergebnis, zeilen, mail_name):
	"""Geänderte Termine in die Aufträge: frühester Termin mit Menge (bei Teillieferungen muss die erste Lieferung fertig sein)."""
	from cnc_one.api import auftrag as auftrag_api

	je_auftrag = {}
	for g in ergebnis["gruppen"]:
		a = g.get("auftrag")
		eintraege = [e for e in zeilen.get(g["schluessel"]) or [] if e.get("menge") and e.get("datum")]
		if not a or not g.get("sicher") or not eintraege:
			continue
		frueh = min(e["datum"] for e in eintraege)
		if frueh != (a.get("termin") or ""):
			je_auftrag.setdefault(a["id"], []).append({"key": a["posKey"], "termin": frueh})
	for auftrag, positionen in je_auftrag.items():
		auftrag_api.aendern(auftrag, _("Liefertermin laut Antwort auf die Terminabfrage ({0})").format(mail_name), positionen)
	return sum(len(p) for p in je_auftrag.values())


@frappe.whitelist(methods=["POST"])
def senden(id, an, cc="", betreff="", text="", zeilen=None, uebernehmen=1):
	"""Antwort im selben Verlauf (In-Reply-To/References): unser Text, darunter die Mail des Kunden mit der ausgefüllten
	Tabelle. Danach Kopie in „Gesendet“, Nachricht im Verlauf, Mail beantwortet; mit `uebernehmen` gehen geänderte
	Termine als Auftragsänderung in die Aufträge (und damit in die Fertigung)."""
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api import mail as mail_api
	from cnc_one.api.einstellung import absender_fuer
	from cnc_one.api.firma import firma_ui

	d = _mail(id)
	d.check_permission("write")
	zeilen = _bereinigt(zeilen)
	if not zeilen:
		frappe.throw(_("Es ist noch keine Zeile beantwortet."))
	an_liste, cc_liste = mail_api._adressliste(an), mail_api._adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))
	n, tabelle_html, _anzahl, ergebnis = antwort_tabelle(d, zeilen)
	s = mail.einstellungen()
	absender_name = absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1]

	msg = EmailMessage()
	msg["From"] = formataddr((absender_name, s.benutzer or ""))
	msg["To"] = ", ".join(an_liste)
	if cc_liste:
		msg["Cc"] = ", ".join(cc_liste)
	msg["Subject"] = betreff.strip()
	msg["Date"] = formatdate(localtime=True)
	msg["Message-ID"] = make_msgid(domain=(s.benutzer or "cnc-one.local").rsplit("@", 1)[-1])
	msg["In-Reply-To"] = n.message_id
	referenzen = " ".join(x for x in ((n.referenzen or "").strip(), n.message_id) if x)
	msg["References"] = referenzen
	liste = _klartext(ergebnis, zeilen)
	klartext = (text or "").replace(MARKE, liste) if MARKE in (text or "") else (text or "") + "\n\n" + liste
	html = antwort_html(text, tabelle_html, n)
	msg.set_content(klartext)
	bilder = []
	for url in dict.fromkeys(re.findall(r'src="(/private/files/[^"]+)"', html)):
		f = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, "name")
		if f:
			cid = make_msgid(domain="cnc-one.local")
			bilder.append((cid, frappe.get_doc("File", f)))
			html = html.replace(f'src="{url}"', f'src="cid:{cid[1:-1]}"')
	msg.add_alternative(html, subtype="html")
	html_teil = msg.get_payload()[-1]
	for cid, f in bilder:
		haupt, _s, unter = (mimetypes.guess_type(f.file_name)[0] or "image/png").partition("/")
		with open(f.get_full_path(), "rb") as fh:
			html_teil.add_related(fh.read(), maintype=haupt, subtype=unter, cid=cid, filename=f.file_name)

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Mail Anfrage", d.name))
	hinweis = mail.gesendet_ablegen(s, msg)
	d.reload()
	d.append("nachrichten", {
		"richtung": "Ausgang", "datum": now_datetime(), "von_email": (s.benutzer or "").lower(), "von_name": absender_name,
		"an": msg["To"], "cc": msg["Cc"] or "", "betreff": msg["Subject"], "message_id": msg["Message-ID"],
		"in_reply_to": n.message_id, "referenzen": referenzen, "text": klartext, "html": antwort_html(text, tabelle_html, n, ganz=False),
	})
	d.status = "Beantwortet"
	d.neue_antwort = 0
	d.save()
	_speichern(d, n, zeilen, gesendetAm=iso(now_datetime()), gesendetAn=msg["To"])
	geaendert = termine_uebernehmen(ergebnis, zeilen, d.name) if cint(uebernehmen) else 0
	return {**laden(id), "hinweis": hinweis, "termineGeaendert": geaendert}


def _klartext(ergebnis, zeilen):
	"""Die Antwort als Textliste (für Mailprogramme ohne HTML)."""
	z = []
	for g in ergebnis["gruppen"]:
		for e in zeilen.get(g["schluessel"]) or []:
			k = g["kunde"]
			z.append(f"{k['bestellung']} / {k['position']}  {k['material']}  {k['bezeichnung']}:  {e['menge']} {k['einheit'] or 'ST'}  {ta.datum_de(e['datum']) if e['datum'] else ''}")
	return "\n".join(z)
