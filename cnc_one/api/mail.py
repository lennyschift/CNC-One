"""Mail-Anbindung: Anfragen aus dem gemeinsamen Postfach, Kunde und Kontakt zuordnen, Einstellungen."""

import json
import mimetypes
import os
import re
from email.utils import getaddresses

import frappe
from cnc_one.logic import zeichnungsschutz
from frappe import _

from cnc_one.api.einstellung import absender_fuer
from cnc_one.api.stamm import kunde_ui, nur_cnc
from cnc_one.logic import anhang_holen, mail, versand

MAIL_PFLEGE = ("CNC Admin", "System Manager")
OFFEN = ("Neu", "In Bearbeitung")


def _iso(d):
	return d.isoformat() if hasattr(d, "isoformat") else (str(d) if d else "")


def _art(name):
	n = (name or "").lower()
	return "Zeichnung" if n.endswith(".pdf") else "STEP" if n.endswith((".stp", ".step")) else "TIF" if n.endswith((".tif", ".tiff")) else "Tabelle" if n.endswith((".xlsx", ".xls", ".csv")) else "ZIP" if n.endswith((".zip", ".7z")) else "Datei"


def kontakt_vorschlag(name):
	"""Anrede, Vor- und Nachname aus dem Absendernamen ("Max Mustermann" oder "Mustermann, Max")."""
	name = " ".join((name or "").replace('"', "").split())
	if "," in name:
		nach, _k, vor = name.partition(",")
		return {"anrede": "", "vorname": vor.strip(), "nachname": nach.strip()}
	teile = name.split(" ")
	return {"anrede": "", "vorname": " ".join(teile[:-1]), "nachname": teile[-1] if teile else ""}


def _anhaenge(n):
	a = n.anhaenge
	return (json.loads(a) if isinstance(a, str) and a else a) or []


def stufe(status, angebot_status=None):
	"""Bearbeitungsstand einer Anfrage: neu (noch kein Angebot), inArbeit (Angebot angelegt, noch nicht verschickt),
	verschickt (Angebot gesendet oder per Mail beantwortet), erledigt."""
	if status in ("Erledigt", "Keine Anfrage"):
		return "erledigt"
	if status == "Beantwortet" or (angebot_status and angebot_status != "Entwurf"):
		return "verschickt"
	if status == "In Bearbeitung" or angebot_status == "Entwurf":
		return "inArbeit"
	return "neu"


def anfrage_kurz(d):
	"""Kurzform für die Liste im Posteingang: mit Textanfang und Anhängen je Art (für Suche und Filter)."""
	eingang = [n for n in sorted(d.nachrichten, key=lambda x: (x.datum or d.datum, x.idx)) if n.richtung == "Eingang"]
	arten = {}
	for n in eingang:
		for a in _anhaenge(n):
			art = _art(a.get("name"))
			arten[art] = arten.get(art, 0) + 1
	# Textanfang; kommt die Mail nur als HTML, der Text daraus
	letzte = eingang[-1] if eingang else None
	text = " ".join((letzte.text or frappe.utils.strip_html(letzte.html or "")).split()) if letzte else ""
	ang = frappe.db.get_value("Angebot", d.angebot, ["status", "angebotsfrist"], as_dict=True) if d.angebot else None
	return {
		"stufe": stufe(d.status, ang.status if ang else None), "angebotStatus": ang.status if ang else "",
		"angebotsfrist": str(ang.angebotsfrist) if ang and ang.angebotsfrist else "",
		"id": d.name, "status": d.status, "betreff": d.betreff or "", "vonEmail": d.von_email or "", "vonName": d.von_name or "",
		"datum": _iso(d.datum), "letzteNachricht": _iso(d.letzte_nachricht or d.datum), "neueAntwort": bool(d.neue_antwort),
		"kundeId": d.kunde or "", "kundeName": d.kunde_name or "", "angebotId": d.angebot or "",
		"vorschau": text[:160], "anhangArten": arten, "anzahlNachrichten": len(d.nachrichten),
		"kategorie": d.kategorie or "Anfrage", "lieferantId": d.lieferant or "", "auftragId": d.auftrag or "", "wichtig": bool(d.wichtig),
		"absenderWarnung": bool(d.absender_warnung), "absenderPruefung": d.absender_pruefung or "",
		"eingangsrechnungen": frappe.get_all("Eingangsrechnung", filters={"mail": d.name}, pluck="name") if d.name else [],
	}


def anfrage_ui(d):
	vorschlag = d.kunde_vorschlag
	return {
		**anfrage_kurz(d),
		"kundeVorschlag": {"id": vorschlag, "name": frappe.db.get_value("Kunde", vorschlag, "kundenname") or ""} if vorschlag else None,
		"kontaktVorschlag": kontakt_vorschlag(d.von_name),
		"tabellen": [t for n in d.nachrichten if n.richtung == "Eingang" for t in mail.tabellen(n.html)],
		"tabellenVorlage": tabellenvorlage(d.kunde, d.von_email),
		"nachgereicht": nachgereicht_liste(d),
		"nachrichten": [
			{
				"id": n.name, "richtung": n.richtung, "datum": _iso(n.datum), "vonEmail": n.von_email or "", "vonName": n.von_name or "",
				"an": n.an or "", "cc": n.cc or "", "betreff": n.betreff or "", "text": n.text or "", "html": n.html or "", "hinweis": n.hinweis or "",
				"anhaenge": [{**a, "art": _art(a.get("name"))} for a in _anhaenge(n)],
				"versand": vs.get(n.message_id) if n.richtung == "Ausgang" else None,
			}
			for vs in [versand.zu_ids([x.message_id for x in d.nachrichten if x.richtung == "Ausgang"])]
			for n in sorted(d.nachrichten, key=lambda x: (x.datum or d.datum, x.idx))
		],
	}


def liste_ui(alle=False):
	filters = {} if alle else {"status": ["!=", "Keine Anfrage"]}
	namen = frappe.get_list("Mail Anfrage", filters=filters, pluck="name", order_by="letzte_nachricht desc", limit_page_length=500)
	return [anfrage_kurz(frappe.get_doc("Mail Anfrage", n)) for n in namen]


@frappe.whitelist(methods=["POST"])
def liste():
	nur_cnc()
	return liste_ui()


@frappe.whitelist(methods=["POST"])
def anzahl():
	"""Offene Mails für das Abzeichen in der Navigation: neu, mit neuer Antwort des Kunden oder neue Antwort eines
	Lieferanten auf unsere Anfrage (Angebot)."""
	nur_cnc()
	return (
		frappe.db.count("Mail Anfrage", {"status": "Neu"})
		+ frappe.db.count("Mail Anfrage", {"status": ["!=", "Neu"], "neue_antwort": 1})
		+ frappe.db.count("Lieferantenanfrage", {"neue_antwort": 1})
	)


def offene_anfragen(limit=None):
	"""Anfragen (Art Anfrage), deren Angebot noch nicht verschickt ist: neu oder in Arbeit, älteste zuerst."""
	zeilen = frappe.db.sql(
		"""select m.name, m.status, m.betreff, m.von_name, m.von_email, m.kunde, m.datum, m.angebot, m.wichtig,
			a.status as angebot_status, a.angebotsfrist
		from `tabMail Anfrage` m left join `tabAngebot` a on a.name = m.angebot
		where ifnull(m.kategorie, 'Anfrage') = 'Anfrage' and m.status in ('Neu', 'In Bearbeitung')
			and ifnull(a.status, 'Entwurf') = 'Entwurf'
		order by m.datum asc""" + (f" limit {int(limit)}" if limit else ""),
		as_dict=True,
	)
	kunden = {k.name: k.kundenname for k in frappe.get_all("Kunde", filters={"name": ["in", list({z.kunde for z in zeilen if z.kunde})]}, fields=["name", "kundenname"])} if zeilen else {}
	return [
		{
			"id": z.name, "stufe": stufe(z.status, z.angebot_status), "betreff": z.betreff or "", "vonName": z.von_name or "",
			"vonEmail": z.von_email or "", "kundeId": z.kunde or "", "kundeName": kunden.get(z.kunde, ""), "datum": _iso(z.datum),
			"angebotId": z.angebot or "", "angebotsfrist": str(z.angebotsfrist or ""), "wichtig": bool(z.wichtig),
		}
		for z in zeilen
	]


@frappe.whitelist(methods=["POST"])
def stand():
	"""Für Navigation und Startseite: neue Anfragen (noch kein Angebot), Angebote in Arbeit (noch nicht verschickt) und
	alles andere, was gelesen werden will (andere neue Mails, neue Antworten, Antworten der Lieferanten)."""
	nur_cnc()
	offen = offene_anfragen()
	neu = sum(1 for x in offen if x["stufe"] == "neu")
	gesamt = anzahl()
	return {"neu": neu, "inArbeit": len(offen) - neu, "gesamt": gesamt, "andere": max(0, gesamt - neu), "neueste": [x for x in offen if x["stufe"] == "neu"][-3:]}


@frappe.whitelist(methods=["POST"])
def detail(id):
	nur_cnc()
	d = frappe.get_doc("Mail Anfrage", id)
	d.check_permission("read")
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def abrufen():
	"""Jetzt abholen (auch wenn das automatische Abholen aus ist)."""
	nur_cnc()
	neu = mail.abholen()
	return {"neu": neu, "liste": liste_ui()}


def _geladen(id):
	d = frappe.get_doc("Mail Anfrage", id)
	d.check_permission("write")
	return d


@frappe.whitelist(methods=["POST"])
def gelesen(id):
	"""Die neue Antwort des Kunden ist gesehen."""
	nur_cnc()
	d = _geladen(id)
	if d.neue_antwort:
		d.db_set("neue_antwort", 0, update_modified=False)
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def wichtig_setzen(id, wichtig=1):
	"""Rotes Ausrufezeichen zur Priorisierung setzen oder entfernen (für alle sichtbar)."""
	nur_cnc()
	d = _geladen(id)
	d.db_set("wichtig", 1 if int(wichtig) else 0, update_modified=False)
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def kategorie_setzen(id, kategorie):
	"""Mail umsortieren (Anfrage, Bestellung, Rechnung, Lieferant, Sonstiges)."""
	nur_cnc()
	if kategorie not in mail.KATEGORIEN:
		frappe.throw(_("Die Art {0} gibt es nicht.").format(kategorie))
	d = _geladen(id)
	d.db_set("kategorie", kategorie)
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def erledigt(id, erledigt=1, auftrag=""):
	"""Bestellung, Rechnung oder sonstige Mail als erledigt markieren (oder wieder öffnen). Der Inhalt bleibt erhalten.
	`auftrag`: der Auftrag, der aus der Bestellung dieser Mail entstanden ist."""
	nur_cnc()
	d = _geladen(id)
	if auftrag and frappe.db.exists("Auftrag", auftrag):
		d.db_set("auftrag", auftrag)
	if int(erledigt):
		d.db_set({"status": "Erledigt", "neue_antwort": 0})
	elif d.status == "Erledigt":
		d.db_set("status", "Neu")
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def lieferant_zuordnen(id, lieferant):
	"""Mail einem Lieferanten zuordnen. Die Absenderadresse kommt zu dessen weiteren Adressen, damit seine nächsten Mails
	(auch Rechnungen) von selbst im Posteingang landen."""
	nur_cnc()
	d = _geladen(id)
	if not frappe.db.exists("Lieferant", lieferant):
		frappe.throw(_("Den Lieferanten {0} gibt es nicht.").format(lieferant))
	l = frappe.get_doc("Lieferant", lieferant)
	adresse = (d.von_email or "").lower()
	bekannt = {(l.email or "").lower(), *(z.strip().lower() for z in (l.weitere_emails or "").splitlines())}
	if adresse and adresse not in bekannt:
		l.weitere_emails = "\n".join(x for x in [(l.weitere_emails or "").strip(), adresse] if x)
		l.save()
	d.lieferant = l.name
	if d.kategorie in ("Anfrage", "Sonstiges"):
		d.kategorie = "Lieferant"
	d.save()
	return anfrage_ui(d)


@frappe.whitelist(methods=["POST"])
def kunde_zuordnen(id, kunde="", neuer_kunde="", kontakt=None):
	"""Ordnet die Anfrage einem Kunden zu. Ist die Absenderadresse dort noch kein Kontakt, wird sie als Kontakt angelegt.
	`neuer_kunde`: Name eines neu anzulegenden Kunden. `kontakt`: { anrede, vorname, nachname } für den neuen Kontakt."""
	nur_cnc()
	d = _geladen(id)
	if isinstance(kontakt, str):
		kontakt = frappe.parse_json(kontakt)
	kontakt = kontakt or {}
	if (neuer_kunde or "").strip():
		k = frappe.get_doc({"doctype": "Kunde", "kundenname": neuer_kunde.strip()})
	elif kunde and frappe.db.exists("Kunde", kunde):
		k = frappe.get_doc("Kunde", kunde)
	else:
		frappe.throw(_("Bitte einen Kunden wählen oder neu anlegen."))
	adresse = (d.von_email or "").lower()
	if adresse and not any((x.email or "").lower() == adresse for x in k.kontakte):
		nachname = (kontakt.get("nachname") or "").strip() or adresse.split("@")[0]
		k.append("kontakte", {
			"anrede": kontakt.get("anrede") if kontakt.get("anrede") in ("Herr", "Frau") else "",
			"vorname": (kontakt.get("vorname") or "").strip(), "nachname": nachname, "email": adresse, "bereich": "Einkauf",
		})
	k.save() if not k.is_new() else k.insert()
	d.kunde = k.name
	d.save()
	return anfrage_ui(d)


def projekt_aus_betreff(betreff):
	"""Projektname aus dem Betreff einer Anfrage: ohne Antwort-/Weiterleitungs-Vorsätze (AW:, RE:, WG:, FW:, Fwd:), höchstens 140 Zeichen."""
	t = (betreff or "").strip()
	while True:
		neu = re.sub(r"^\s*(aw|re|antw|wg|fw|fwd|wtr)\s*:\s*", "", t, flags=re.I)
		if neu == t:
			break
		t = neu
	return t.strip()[:140]


def anfrage_nummer(betreff):
	"""Anfrage-Nr. des Kunden aus dem Betreff, z. B. "Anfrage Nr. 4711-B" oder "RFQ 2026-118" (muss eine Ziffer enthalten)."""
	t = re.search(r"(?:anfrage|rfq|inquiry|request)\s*(?:-?nr\.?|-?nummer|no\.?|#)?\s*[:#]?\s*([A-Z0-9][\w\-/.]*\d[\w\-/.]*)", betreff or "", re.I)
	return t.group(1).rstrip(".") if t else ""


def _tif_nachholen(d):
	"""Ältere Anfragen: gescannte TIF-Zeichnungen ohne PDF jetzt umwandeln (neue Mails bekommen es schon beim Abholen)."""
	for n in d.nachrichten:
		if n.richtung != "Eingang":
			continue
		liste = _anhaenge(n)
		pdfs = {(a.get("ordner") or "", a["name"].rsplit(".", 1)[0].lower()) for a in liste if (a.get("name") or "").lower().endswith(".pdf")}
		neu, hinweise = [], []
		for a in liste:
			if not mail.ist_tif(a.get("name")) or ((a.get("ordner") or "", a["name"].rsplit(".", 1)[0].lower()) in pdfs):
				continue
			quelle = frappe.db.get_value("File", {"file_url": a.get("url"), "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, "name")
			if not quelle:
				continue
			try:
				with open(frappe.get_doc("File", quelle).get_full_path(), "rb") as f:
					daten = f.read()
				herkunft = {k: a[k] for k in ("aus", "ordner") if a.get(k)}
				neu.append(mail.tif_als_pdf_ablegen(d, a["name"], daten, herkunft))
			except Exception as e:
				frappe.clear_messages()
				hinweise.append(_("{0}: als PDF nicht lesbar ({1})").format(a["name"], frappe.utils.strip_html(str(e))[:150]))
		if neu or hinweise:
			n.db_set({"anhaenge": json.dumps(liste + neu, ensure_ascii=False), "hinweis": "\n".join(x for x in [n.hinweis or "", *hinweise] if x)}, update_modified=False)
			n.anhaenge = json.dumps(liste + neu, ensure_ascii=False)


def _uebernommene_urls(d):
	"""Dateien der Anfrage, die schon am Angebot (auch an späteren Fassungen) oder an dessen Bauteilen hängen. Die Kopien
	zeigen auf dieselbe Datei auf der Platte, deshalb genügt der Vergleich der Adresse."""
	if not d.angebot:
		return set()
	angebote = [d.angebot, *frappe.get_all("Angebot", filters={"ursprung": d.angebot}, pluck="name")]
	bauteile = [b for b in frappe.get_all("Angebotsposition", filters={"parent": ["in", angebote], "parenttype": "Angebot"}, pluck="bauteil") if b]
	urls = set(frappe.get_all("File", filters={"attached_to_doctype": "Angebot", "attached_to_name": ["in", angebote]}, pluck="file_url"))
	if bauteile:
		urls |= set(frappe.get_all("File", filters={"attached_to_doctype": "Bauteil", "attached_to_name": ["in", bauteile]}, pluck="file_url"))
	return urls


def nachgereicht_liste(d):
	"""Zeichnungen und Modelle, die im Verlauf einer Anfrage nach dem Anlegen des Angebots kamen (z. B. das Modell zur
	schon geschickten Zeichnung) und noch nicht am Angebot hängen; ohne die, die jemand bewusst nicht übernommen hat."""
	if not d.angebot or not frappe.db.exists("Angebot", d.angebot):
		return []
	schon = _uebernommene_urls(d)
	out, urls = [], set()
	for n in sorted(d.nachrichten, key=lambda x: (x.datum or d.datum, x.idx)):
		if n.richtung != "Eingang":
			continue
		for a in _anhaenge(n):
			if _art(a.get("name")) not in ("Zeichnung", "STEP") or a.get("ignoriert") or a.get("url") in schon or a.get("url") in urls:
				continue
			urls.add(a.get("url"))
			out.append({"name": a["name"], "art": _art(a["name"]), "url": a["url"], "groesse": a.get("groesse") or 0, "ordner": a.get("ordner") or "",
				"aus": a.get("aus") or "", "tif": a.get("tif") or "", "nachricht": n.name, "datum": _iso(n.datum), "von": n.von_name or n.von_email or ""})
	return out


@frappe.whitelist(methods=["POST"])
def nachgereicht(id):
	"""Nachgeschickte Dateien einer Anfrage mit dem Angebot, zu dem sie gehören."""
	nur_cnc()
	d = _geladen(id)
	_tif_nachholen(d)
	return {"liste": nachgereicht_liste(d), "angebot": d.angebot or "", "angebotStatus": frappe.db.get_value("Angebot", d.angebot, "status") if d.angebot else ""}


@frappe.whitelist(methods=["POST"])
def nachgereicht_uebernehmen(id, urls):
	"""Die gewählten nachgeschickten Dateien ans Angebot (Entwurf) hängen; die Workbench ordnet sie den Bauteilen zu."""
	nur_cnc()
	d = _geladen(id)
	if not d.angebot:
		frappe.throw(_("Zu dieser Anfrage gibt es noch kein Angebot."))
	if frappe.db.get_value("Angebot", d.angebot, "status") != "Entwurf":
		frappe.throw(_("Das Angebot {0} ist kein Entwurf mehr. Bitte zuerst eine neue Fassung anlegen.").format(d.angebot))
	frappe.get_doc("Angebot", d.angebot).check_permission("write")
	urls = set(frappe.parse_json(urls) if isinstance(urls, str) else urls or [])
	return _dateien_ans_angebot(d, d.angebot, nur=urls)


@frappe.whitelist(methods=["POST"])
def nachgereicht_ignorieren(id, urls):
	"""Nachgeschickte Dateien bewusst nicht übernehmen (Hinweis verschwindet; die Dateien bleiben an der Mail)."""
	nur_cnc()
	d = _geladen(id)
	urls = set(frappe.parse_json(urls) if isinstance(urls, str) else urls or [])
	for n in d.nachrichten:
		liste = _anhaenge(n)
		if any(a.get("url") in urls for a in liste):
			for a in liste:
				if a.get("url") in urls:
					a["ignoriert"] = 1
			n.db_set("anhaenge", json.dumps(liste, ensure_ascii=False), update_modified=False)
	return {"liste": nachgereicht_liste(_geladen(id))}


@frappe.whitelist(methods=["POST"])
def tif_als_pdf(file_url, doctype, docname):
	"""Eine in die Workbench gezogene TIF-Zeichnung als PDF ablegen (am selben Beleg); die TIF-Datei entfällt."""
	nur_cnc()
	frappe.get_doc(doctype, docname).check_permission("write")
	quelle = frappe.db.get_value("File", {"file_url": file_url, "attached_to_doctype": doctype, "attached_to_name": docname}, "name")
	if not quelle or not mail.ist_tif(file_url):
		frappe.throw(_("Die TIF-Datei wurde nicht gefunden."))
	f = frappe.get_doc("File", quelle)
	with open(f.get_full_path(), "rb") as x:
		daten = x.read()
	try:
		eintrag = mail.tif_als_pdf_ablegen(frappe.get_doc(doctype, docname), f.file_name, daten)
	except Exception as e:
		frappe.clear_messages()
		frappe.throw(_("{0} lässt sich nicht als Zeichnung lesen ({1}).").format(f.file_name, frappe.utils.strip_html(str(e))[:150]))
	f.delete(ignore_permissions=True)
	eintrag["id"] = frappe.db.get_value("File", {"file_url": eintrag["url"], "attached_to_doctype": doctype, "attached_to_name": docname}, "name")
	return eintrag


def _dateien_ans_angebot(d, angebot, nur=None):
	"""Zeichnungen und Modelle der Anfrage ans Angebot hängen: je Datei ein eigener Dateieintrag, der auf dieselbe Datei
	auf der Platte zeigt (gleicher Prüfwert, so löscht keiner der beiden Einträge die Datei des anderen). Die Einträge
	wandern später ans Bauteil, die Mail behält ihre."""
	out, urls = [], set()
	for n in d.nachrichten:
		if n.richtung != "Eingang":
			continue
		for a in json.loads(n.anhaenge) if isinstance(n.anhaenge, str) and n.anhaenge else n.anhaenge or []:
			# gleiche Datei zweimal (Frappe legt gleichen Inhalt nur einmal ab, z. B. aus zwei ZIPs): nur einmal ans Angebot
			if _art(a.get("name")) not in ("Zeichnung", "STEP") or a.get("url") in urls or (nur is not None and a.get("url") not in nur):
				continue
			urls.add(a.get("url"))
			quelle = frappe.db.get_value("File", {"file_url": a["url"], "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, "name")
			if not quelle:
				continue
			f = frappe.get_doc("File", quelle).create_attachment_copy("Angebot", angebot, ignore_permissions=True)
			out.append({"id": f.name, "name": a["name"], "art": _art(a["name"]), "groesse": a.get("groesse") or 0, "url": f.file_url, "ordner": a.get("ordner") or "", "aus": a.get("aus") or ""})
	return out


@frappe.whitelist(methods=["POST"])
def angebot_anlegen(id):
	"""Angebotsentwurf aus der Anfrage: Kunde, Anfrage-Nr. aus dem Betreff, Zeichnungen und Modelle am Angebot.
	Die Bauteile legt die Workbench daraus an (Erkennung der Zeichnung, Mengen aus dem Mailtext).
	Gibt es schon ein Angebot zu dieser Anfrage, wird es geliefert (`neu` = False)."""
	nur_cnc()
	from cnc_one.api.angebot import angebot_ui

	d = _geladen(id)
	_tif_nachholen(d)
	if d.angebot and frappe.db.exists("Angebot", d.angebot):
		return {"angebot": angebot_ui(frappe.get_doc("Angebot", d.angebot)), "dateien": [], "text": "", "neu": False, "nachgereicht": nachgereicht_liste(d)}
	if not d.kunde:
		frappe.throw(_("Bitte zuerst den Kunden zuordnen."))
	# Ansprechpartner = Absender der Anfrage (Name wie beim Kunden hinterlegt, sonst aus der Mail)
	von = (d.von_email or "").lower()
	k = next((x for x in frappe.get_doc("Kunde", d.kunde).kontakte if (x.email or "").lower() == von), None)
	kontakt_name = " ".join(x for x in (k.anrede, k.vorname, k.nachname) if x) if k else (d.von_name or "")
	a = frappe.get_doc({
		"doctype": "Angebot", "kunde": d.kunde, "anfrage_nr": anfrage_nummer(d.betreff), "kontakt_name": kontakt_name, "kontakt_email": von,
		"projekt": projekt_aus_betreff(d.betreff), "angebotsfrist": _frist_der_anfrage(d),
	})
	a.insert()
	dateien = _dateien_ans_angebot(d, a.name)
	d.angebot = a.name
	d.status = "In Bearbeitung"
	d.save()
	text = "\n\n".join(n.text or "" for n in d.nachrichten if n.richtung == "Eingang")
	tabellen = [t for n in d.nachrichten if n.richtung == "Eingang" for t in mail.tabellen(n.html)]
	return {"angebot": angebot_ui(a), "dateien": dateien, "text": text, "tabellen": tabellen, "neu": True}


def _frist_der_anfrage(d):
	"""Angebotsfrist aus Betreff und Text der eingegangenen Nachrichten (früheste), sonst None."""
	from cnc_one.logic import angebotsfrist

	funde = [
		angebotsfrist.erkennen(f"{n.betreff or ''}\n{n.text or ''}", n.datum or d.datum)
		for n in d.nachrichten if n.richtung == "Eingang"
	]
	funde = [x for x in funde if x]
	return min(funde) if funde else None


@frappe.whitelist(methods=["POST"])
def angebotsfrist_erkennen(angebot):
	"""Angebotsfrist aus der Anfrage-Mail zum Angebot neu erkennen: { frist: 'YYYY-MM-DD' oder '' }."""
	nur_cnc()
	frappe.get_doc("Angebot", angebot).check_permission("read")
	name = frappe.db.get_value("Mail Anfrage", {"angebot": angebot}, "name")
	if not name:
		return {"frist": ""}
	f = _frist_der_anfrage(_geladen(name))
	return {"frist": f.isoformat() if f else ""}


def zu_angebot(angebot):
	"""Die Anfrage, aus der ein Angebot entstanden ist: { id, betreff, vonName, vonEmail } oder None."""
	r = frappe.get_all("Mail Anfrage", filters={"angebot": angebot}, fields=["name", "betreff", "von_name", "von_email"], limit=1) if angebot else []
	if not r:
		return None
	try:
		neu = len(nachgereicht_liste(frappe.get_doc("Mail Anfrage", r[0].name)))
	except Exception:
		neu = 0
	return {"id": r[0].name, "betreff": r[0].betreff or "", "vonName": r[0].von_name or "", "vonEmail": r[0].von_email or "", "nachgereicht": neu}


@frappe.whitelist(methods=["POST"])
def keine_anfrage(id, sperren=0):
	"""Keine Anfrage: Text und Anhänge werden aus Frappe gelöscht, im Postfach bleibt die Mail. Gemerkt wird nur ihre
	Kennung, damit sie nicht wieder geholt wird. Mit `sperren` kommt der Absender auf die Liste „Absender nie abholen“."""
	nur_cnc()
	d = _geladen(id)
	if d.angebot:
		frappe.throw(_("Zu dieser Anfrage gibt es schon das Angebot {0}.").format(d.angebot))
	er = frappe.get_all("Eingangsrechnung", filters={"mail": d.name}, pluck="name")
	if er:
		frappe.throw(_("Aus dieser Mail gibt es schon die Eingangsrechnung {0}; bitte als erledigt markieren.").format(", ".join(er)))
	for f in frappe.get_all("File", filters={"attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, pluck="name"):
		frappe.delete_doc("File", f, ignore_permissions=True)
	for n in d.nachrichten:
		n.text = ""
		n.html = ""
		n.anhaenge = None
		n.hinweis = ""
	d.status = "Keine Anfrage"
	d.neue_antwort = 0
	d.save()
	if frappe.utils.cint(sperren) and d.von_email:
		absender_sperren(d.von_email)
	return {"id": d.name, "status": d.status}


def absender_sperren(adresse):
	"""Adresse auf die Liste „Absender nie abholen“ in den Mail-Einstellungen setzen (falls noch nicht gesperrt)."""
	adresse = (adresse or "").strip().lower()
	if not adresse or mail.absender_gesperrt(adresse, mail.gesperrte_absender()):
		return
	alt = (frappe.db.get_single_value("Mail Einstellungen", "ignorierte_absender") or "").rstrip()
	frappe.db.set_single_value("Mail Einstellungen", "ignorierte_absender", f"{alt}\n{adresse}" if alt else adresse)


# ----------------------------------------------------------------- Einstellungen
FELDER = {
	"aktiv": "aktiv", "benutzer": "benutzer", "absenderName": "absender_name", "verschluesselung": "verschluesselung",
	"imapServer": "imap_server", "imapPort": "imap_port", "smtpServer": "smtp_server", "smtpPort": "smtp_port",
	"stichwoerter": "stichwoerter", "abholenAb": "abholen_ab", "postfachOrdner": "postfach_ordner", "gesendetOrdner": "gesendet_ordner",
	"antwortVorlage": "antwort_vorlage", "bekannteAbsender": "bekannte_absender", "freemailDomains": "freemail_domains",
	"woerterBestellung": "woerter_bestellung", "woerterRechnung": "woerter_rechnung", "gesperrteEndungen": "gesperrte_endungen",
	"ignorierteAbsender": "ignorierte_absender", "rechnungVorlage": "rechnung_vorlage", "erlaubteEndungen": "erlaubte_endungen",
	"nachfassVorlage": "nachfass_vorlage", "nachfassTage": "nachfass_tage",
}


def einstellungen_ui(s=None):
	s = s or mail.einstellungen()
	out = {ui: s.get(feld) for ui, feld in FELDER.items()}
	out.update(
		aktiv=bool(s.aktiv), abholenAb=str(s.abholen_ab or ""), passwortGesetzt=bool(s.get_password("passwort", raise_exception=False)),
		letzterAbruf=_iso(s.letzter_abruf), letzterFehler=s.letzter_fehler or "", antwortVorlage=s.antwort_vorlage or STANDARD_VORLAGE,
		rechnungVorlage=s.get("rechnung_vorlage") or RECHNUNG_VORLAGE,
		nachfassVorlage=s.get("nachfass_vorlage") or NACHFASS_VORLAGE, nachfassTage=frappe.utils.cint(s.get("nachfass_tage")) or NACHFASS_TAGE,
		bekannteAbsender=bool(s.bekannte_absender),
		standardFreemail="\n".join(sorted(mail.FREEMAIL)), standardGesperrt=" ".join(mail.GESPERRT), standardErlaubt=" ".join(mail.ERLAUBT),
	)
	return out


@frappe.whitelist(methods=["POST"])
def einstellungen():
	frappe.only_for(MAIL_PFLEGE)
	return einstellungen_ui()


@frappe.whitelist(methods=["POST"])
def einstellungen_speichern(daten):
	"""Speichert die Einstellungen. Das Passwort nur, wenn eines eingegeben wurde; es wird nie zurückgegeben."""
	frappe.only_for(MAIL_PFLEGE)
	if isinstance(daten, str):
		daten = frappe.parse_json(daten)
	s = mail.einstellungen()
	for ui, feld in FELDER.items():
		if ui not in daten:
			continue
		wert = daten[ui]
		if feld in ("imap_port", "smtp_port", "nachfass_tage"):
			wert = int(wert or 0) or None
		elif feld in ("aktiv", "bekannte_absender"):
			wert = 1 if wert else 0
		elif feld == "stichwoerter":
			wert = "\n".join(z.strip() for z in (wert or "").splitlines() if z.strip())
		elif isinstance(wert, str):
			wert = wert.strip() or None
		s.set(feld, wert)
	if daten.get("passwort"):
		s.passwort = daten["passwort"]
	if s.aktiv and not mail.stichwoerter(s) and not s.bekannte_absender:
		frappe.throw(_("Bitte mindestens ein Stichwort für den Betreff eintragen oder Mails bekannter Absender abholen."))
	s.save()
	return einstellungen_ui(s)


@frappe.whitelist(methods=["POST"])
def verbindung_testen():
	"""Meldet sich am Postfach an und öffnet den Ordner (nur lesend). Liefert die Zahl der passenden Mails."""
	frappe.only_for(MAIL_PFLEGE)
	s = mail.einstellungen()
	m = mail.imap_verbinden(s)
	try:
		typ, _a = m.select(mail.ordnername(s.postfach_ordner or "INBOX"), readonly=True)
		if typ != "OK":
			frappe.throw(_("Den Ordner {0} gibt es im Postfach nicht.").format(s.postfach_ordner or "INBOX"))
		passend = len(mail.suchen(m, mail.stichwoerter(s), s.abholen_ab)) if mail.stichwoerter(s) else 0
	finally:
		try:
			m.logout()
		except Exception:
			pass
	return {"ok": True, "passend": passend}


@frappe.whitelist(methods=["POST"])
def ordner_abrufen():
	"""Ordner des Postfachs (für die Auswahl in den Einstellungen) und der Ordner, den der Server als „Gesendet“ meldet."""
	frappe.only_for(MAIL_PFLEGE)
	s = mail.einstellungen()
	m = mail.imap_verbinden(s)
	try:
		liste = mail.ordner_liste(m)
		# Anzahl Mails je Ordner: so sieht man, welcher Ordner der ist, den Outlook als „Gesendete Elemente“ zeigt
		anzahl = {o["name"]: mail.ordner_anzahl(m, o["name"]) for o in liste[:200]}
	finally:
		try:
			m.logout()
		except Exception:
			pass
	gesendet = mail.gesendet_erkennen(liste)
	return {
		"ordner": [{"name": o["name"], "gesendet": o["name"] == gesendet, "anzahl": anzahl.get(o["name"])} for o in sorted(liste, key=lambda o: o["name"].lower())],
		"gesendet": gesendet,
	}


# ----------------------------------------------------------------- Rechnungspostfach
RP_PFLEGE = (*MAIL_PFLEGE, "CNC Buchhaltung")
RP_FELDER = {"benutzer": "benutzer", "verschluesselung": "verschluesselung", "imapServer": "imap_server", "imapPort": "imap_port", "postfachOrdner": "postfach_ordner"}


def rechnungspostfach_ui(s=None):
	s = s or mail.rechnungspostfach()
	out = {ui: s.get(feld) for ui, feld in RP_FELDER.items()}
	out.update(
		aktiv=bool(s.aktiv), abholenAb=str(s.abholen_ab or ""), passwortGesetzt=bool(s.get_password("passwort", raise_exception=False)),
		letzterAbruf=_iso(s.letzter_abruf), letzterFehler=s.letzter_fehler or "",
	)
	return out


@frappe.whitelist(methods=["POST"])
def rechnungspostfach():
	frappe.only_for(RP_PFLEGE)
	return rechnungspostfach_ui()


@frappe.whitelist(methods=["POST"])
def rechnungspostfach_speichern(daten):
	"""Zugang zum Rechnungspostfach. Das Passwort nur, wenn eines eingegeben wurde; es wird nie zurückgegeben."""
	frappe.only_for(RP_PFLEGE)
	if isinstance(daten, str):
		daten = frappe.parse_json(daten)
	s = mail.rechnungspostfach()
	for ui, feld in RP_FELDER.items():
		if ui in daten:
			wert = daten[ui]
			s.set(feld, (int(wert or 0) or None) if feld == "imap_port" else ((wert or "").strip() or None if isinstance(wert, str) else wert))
	if "aktiv" in daten:
		s.aktiv = 1 if daten["aktiv"] else 0
	if "abholenAb" in daten:
		s.abholen_ab = daten["abholenAb"] or None
	if daten.get("passwort"):
		s.passwort = daten["passwort"]
	haupt = (mail.einstellungen().benutzer or "").strip().lower()
	if s.benutzer and haupt and s.benutzer.strip().lower() == haupt:
		frappe.throw(_("Das Rechnungspostfach muss ein anderes Postfach sein als das für Anfragen."))
	s.save()
	return rechnungspostfach_ui(s)


@frappe.whitelist(methods=["POST"])
def rechnungspostfach_testen():
	"""Meldet sich am Rechnungspostfach an und öffnet den Ordner (nur lesend). Liefert die Zahl der Mails seit „Mails ab“."""
	frappe.only_for(RP_PFLEGE)
	s = mail.rechnungspostfach()
	m = mail.imap_verbinden(s)
	try:
		typ, _a = m.select(mail.ordnername(s.postfach_ordner or "INBOX"), readonly=True)
		if typ != "OK":
			frappe.throw(_("Den Ordner {0} gibt es im Postfach nicht.").format(s.postfach_ordner or "INBOX"))
		_t, daten = m.uid("SEARCH", "SINCE", mail._imap_datum(s.abholen_ab or frappe.utils.add_days(frappe.utils.today(), -60)))
		anzahl = len((daten[0] or b"").split())
	finally:
		try:
			m.logout()
		except Exception:
			pass
	return {"ok": True, "mails": anzahl}


@frappe.whitelist(methods=["POST"])
def rechnungspostfach_abrufen():
	"""Jetzt abholen (auch wenn das automatische Abholen aus ist)."""
	frappe.only_for(RP_PFLEGE)
	neu = mail.rechnungen_abholen()
	return {"neu": neu, "postfach": rechnungspostfach_ui()}


# ----------------------------------------------------------------- Angebot per Mail
STANDARD_VORLAGE = (
	"{anrede},\n\nvielen Dank für Ihre Anfrage{anfrage}. Anbei erhalten Sie unser Angebot {angebot}.\n\n"
	"Für Rückfragen stehen wir Ihnen gerne zur Verfügung.\n\nMit freundlichen Grüßen\n{absender}"
)


class _Platzhalter(dict):
	def __missing__(self, key):
		return "{" + key + "}"


def _adressliste(*werte):
	return [a.lower() for w in werte if w for _n, a in getaddresses([w]) if "@" in a]


def antwort_betreff(betreff):
	"""AW: vor den Betreff, außer er beginnt schon mit AW:/RE:."""
	betreff = (betreff or "").strip()
	return betreff if re.match(r"^\s*(aw|re|antw)\s*:", betreff, re.I) else f"AW: {betreff}"


def _anrede(kunde, adresse):
	k = next((x for x in frappe.get_doc("Kunde", kunde).kontakte if (x.email or "").lower() == adresse), None) if kunde and adresse else None
	if k and k.anrede in ("Herr", "Frau") and k.nachname:
		return f"Sehr geehrte{'r' if k.anrede == 'Herr' else ''} {k.anrede} {k.nachname}"
	return "Sehr geehrte Damen und Herren"


def _letzte_eingang(d):
	eingang = [n for n in d.nachrichten if n.richtung == "Eingang" and n.message_id]
	return max(eingang, key=lambda n: (n.datum or d.datum, n.idx)) if eingang else None


def _zitat_kopf(n):
	from frappe.utils import format_datetime

	return f"Am {format_datetime(n.datum, 'dd.MM.yyyy HH:mm')} schrieb {n.von_name or n.von_email} <{n.von_email}>:"


def _zitat(n):
	text = (n.text or "").strip()[:20000]
	return "\n\n\n" + _zitat_kopf(n) + "\n" + "\n".join("> " + z for z in text.splitlines())


def antwort_html(text, zitat=None, ganz=True):
	"""Die Antwort als HTML: unser Text in Absätzen, darunter die Anfrage so, wie sie kam (mit Tabellen und Bildern)."""
	from frappe.utils import escape_html

	absaetze = "".join(
		'<p style="margin:0 0 12px">' + escape_html(a.strip("\n")).replace("\n", "<br>") + "</p>"
		for a in re.split(r"\n\s*\n", (text or "").strip()) if a.strip()
	)
	teile = [f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;color:#1c1c1c">{absaetze}']
	if zitat:
		inhalt = zitat.html or f'<div style="white-space:pre-wrap">{escape_html(zitat.text or "")}</div>'
		teile.append(f'<div style="margin-top:24px;color:#555">{escape_html(_zitat_kopf(zitat))}</div>')
		teile.append(f'<blockquote style="margin:6px 0 0;padding:0 0 0 12px;border-left:2px solid #ccc;color:#333">{inhalt}</blockquote>')
	teile.append("</div>")
	koerper = "".join(teile)
	return f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>{koerper}</body></html>' if ganz else koerper


def _empfaenger_aus_angebot(a, s):
	"""(Mail-Anfrage oder None, letzte Mail des Kunden oder None, an, cc) für ein Angebot."""
	m = frappe.get_all("Mail Anfrage", filters={"angebot": a.name}, pluck="name", limit=1)
	d = frappe.get_doc("Mail Anfrage", m[0]) if m else None
	letzte = _letzte_eingang(d) if d else None
	if letzte:
		eigene = (s.benutzer or "").lower()
		an = letzte.von_email
		cc = [x for x in dict.fromkeys(_adressliste(letzte.an, letzte.cc)) if x not in (eigene, an)]
		return d, letzte, an, ", ".join(cc)
	if a.kontakt_email:
		return d, None, a.kontakt_email, ""
	kontakt = (kunde_ui(frappe.get_doc("Kunde", a.kunde)).get("kontakt") or {}) if a.kunde else {}
	return d, None, kontakt.get("email", ""), ""


@frappe.whitelist(methods=["POST"])
def antwort_vorschlag(angebot):
	"""Vorschlag für die Mail mit dem Angebot: an den Absender der Anfrage (als Antwort im Verlauf), sonst an den Kontakt
	des Kunden. Text aus der Vorlage; die Anfrage wird beim Senden darunter zitiert (`zitat` zur Vorschau)."""
	nur_cnc()
	a = frappe.get_doc("Angebot", angebot)
	a.check_permission("read")
	s = mail.einstellungen()
	d, letzte, an, cc = _empfaenger_aus_angebot(a, s)
	from cnc_one.api.firma import firma_ui

	firma = firma_ui().get("firmenname", "")
	werte = _Platzhalter(
		anrede=_anrede(a.kunde, an), angebot=a.name, anfrage=f" {a.anfrage_nr}" if a.anfrage_nr else "",
		absender=absender_fuer(firma, s.absender_name)[0], firma=firma,
	)
	text = (s.antwort_vorlage or STANDARD_VORLAGE).format_map(werte)
	if letzte:
		betreff = antwort_betreff(letzte.betreff or d.betreff)
	else:
		betreff = f"Angebot {a.name}" + (f" zu Ihrer Anfrage {a.anfrage_nr}" if a.anfrage_nr else "")
	bereit = bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False))
	return {
		"an": an, "cc": cc, "betreff": betreff, "text": text, "anhang": f"Angebot {a.name}.pdf", "mailAnfrage": d.name if d else "",
		"antwortAuf": {"vonName": letzte.von_name or letzte.von_email, "datum": _iso(letzte.datum)} if letzte else None,
		"zitat": {"kopf": _zitat_kopf(letzte), "text": letzte.text or "", "html": letzte.html or ""} if letzte else None,
		"bereit": bereit, "absender": s.benutzer or "",
	}


@frappe.whitelist(methods=["POST"])
def angebot_senden(angebot, an, cc="", betreff="", text="", zitieren=1):
	"""Schickt das Angebot als PDF per Mail, bei einer Mail-Anfrage als Antwort im selben Verlauf (In-Reply-To/References),
	als Text und HTML; mit `zitieren` steht die Anfrage darunter (HTML mit Tabellen und eingebetteten Bildern).
	Danach: Kopie in „Gesendet“, Nachricht im Verlauf der Anfrage, Anfrage beantwortet, Angebot gesendet."""
	nur_cnc()
	zeichnungsschutz.nur_buero()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api import angebot as angebot_api
	from cnc_one.api.firma import firma_ui

	a = frappe.get_doc("Angebot", angebot)
	a.check_permission("write")
	if a.status == "Abgelehnt":
		frappe.throw(_("Ein abgelehntes Angebot wird nicht verschickt."))
	if angebot_api.beauftragt(a.name):
		frappe.throw(_("Zu diesem Angebot gibt es schon einen Auftrag, es wird nicht noch einmal verschickt."))
	if not a.kunde or not a.positionen:
		frappe.throw(_("Das Angebot braucht einen Kunden und mindestens ein Bauteil."))
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))

	s = mail.einstellungen()
	d, letzte, _an, _cc = _empfaenger_aus_angebot(a, s)
	datei = angebot_api.pdf_ablegen(a)
	with open(datei.get_full_path(), "rb") as fh:
		inhalt = fh.read()

	msg = EmailMessage()
	msg["From"] = formataddr((absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1], s.benutzer or ""))
	msg["To"] = ", ".join(an_liste)
	if cc_liste:
		msg["Cc"] = ", ".join(cc_liste)
	msg["Subject"] = betreff.strip()
	msg["Date"] = formatdate(localtime=True)
	msg["Message-ID"] = make_msgid(domain=(s.benutzer or "cnc-one.local").rsplit("@", 1)[-1])
	referenzen = ""
	if letzte:
		msg["In-Reply-To"] = letzte.message_id
		referenzen = " ".join(x for x in ((letzte.referenzen or "").strip(), letzte.message_id) if x)
		msg["References"] = referenzen
	zitat = letzte if (letzte and frappe.utils.cint(zitieren)) else None
	klartext = (text or "") + (_zitat(zitat) if zitat else "")
	html = antwort_html(text, zitat)
	msg.set_content(klartext)
	# Bilder im Zitat (gespeicherte Dateien dieser Anfrage) wandern als eingebettete Teile mit
	bilder = []
	for url in dict.fromkeys(re.findall(r'src="(/private/files/[^"]+)"', html)):
		f = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name if d else ""}, "name")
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
	msg.add_attachment(inhalt, maintype="application", subtype="pdf", filename=datei.file_name)

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Angebot", a.name))
	hinweis = mail.gesendet_ablegen(s, msg)

	if d:
		d.append("nachrichten", {
			"richtung": "Ausgang", "datum": now_datetime(), "von_email": (s.benutzer or "").lower(), "von_name": absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1],
			"an": msg["To"], "cc": msg["Cc"] or "", "betreff": msg["Subject"], "message_id": msg["Message-ID"],
			"in_reply_to": letzte.message_id if letzte else "", "referenzen": referenzen, "text": klartext,
			"html": antwort_html(text, zitat, ganz=False),
			"anhaenge": json.dumps([{"name": datei.file_name, "url": datei.file_url, "groesse": len(inhalt)}], ensure_ascii=False),
		})
		d.status = "Beantwortet"
		d.neue_antwort = 0
		d.save()
	if a.status == "Entwurf":
		angebot_api.senden(a.name)
	return {"angebot": angebot_api.angebot_ui(frappe.get_doc("Angebot", a.name)), "hinweis": hinweis, "mailAnfrage": d.name if d else ""}


# ----------------------------------------------------------------- Angebot nachfassen (Angebotsverfolgung)
NACHFASS_VORLAGE = (
	"{anrede},\n\nam {datum} haben wir Ihnen unser Angebot {angebot}{anfrage} geschickt. Konnten Sie es schon prüfen?\n\n"
	"Wenn noch etwas offen ist oder wir am Angebot etwas anpassen sollen (Menge, Termin, Ausführung), melden Sie sich gern.\n\n"
	"Mit freundlichen Grüßen\n{absender}"
)
NACHFASS_TAGE = 14


def nachfass_tage():
	"""Nach wie vielen Tagen ohne Auftrag die Klingel ans Nachfassen erinnert (Mail-Einstellungen, Standard 14)."""
	return frappe.utils.cint(frappe.db.get_single_value("Mail Einstellungen", "nachfass_tage")) or NACHFASS_TAGE


def _letzter_versand(a):
	"""Unsere letzte zugestellte Mail zu diesem Angebot (Versandprotokoll): das Angebot selbst oder ein früheres
	Nachfassen. Darauf antwortet die neue Mail, damit sie beim Kunden im selben Verlauf steht."""
	r = frappe.get_all(
		versand.DOCTYPE, filters={"bezug_doctype": "Angebot", "bezug_name": a.name, "status": ["!=", "Nicht zugestellt"]},
		fields=["message_id", "betreff", "datum", "empfaenger"], order_by="datum desc", limit=1,
	)
	return r[0] if r else None


def _nachfassen_pruefen(a):
	from cnc_one.api import angebot as angebot_api

	if a.status != "Gesendet":
		frappe.throw(_("Nachfassen geht nur bei einem gesendeten Angebot."))
	if a.ersetzt_durch:
		frappe.throw(_("Das Angebot ist durch {0} ersetzt; bitte dort nachfassen.").format(a.ersetzt_durch))
	if angebot_api.beauftragt(a.name):
		frappe.throw(_("Zu diesem Angebot gibt es schon einen Auftrag."))


@frappe.whitelist(methods=["POST"])
def nachfassen_vorschlag(angebot):
	"""Vorschlag für die Nachfass-Mail zu einem gesendeten Angebot: an dieselben Empfänger wie das Angebot, als Antwort
	auf unsere letzte Mail dazu (Betreff „AW: …“), Text aus der Vorlage in den Mail-Einstellungen."""
	nur_cnc()
	from frappe.utils import format_date

	from cnc_one.api.firma import firma_ui

	a = frappe.get_doc("Angebot", angebot)
	a.check_permission("read")
	_nachfassen_pruefen(a)
	s = mail.einstellungen()
	d, letzte, an, cc = _empfaenger_aus_angebot(a, s)
	v = _letzter_versand(a)
	if v and not d and v.empfaenger:
		alle = _adressliste(v.empfaenger)
		an, cc = alle[0], ", ".join(alle[1:])
	firma = firma_ui().get("firmenname", "")
	werte = _Platzhalter(
		anrede=_anrede(a.kunde, an), angebot=a.name, anfrage=f" zu Ihrer Anfrage {a.anfrage_nr}" if a.anfrage_nr else "",
		datum=format_date(a.versandt_am or a.creation, "dd.MM.yyyy"), projekt=a.projekt or "",
		absender=absender_fuer(firma, s.absender_name)[0], firma=firma,
	)
	text = (s.get("nachfass_vorlage") or NACHFASS_VORLAGE).format_map(werte)
	if v and v.betreff:
		betreff = antwort_betreff(v.betreff)
	elif letzte:
		betreff = antwort_betreff(letzte.betreff or d.betreff)
	else:
		betreff = f"Unser Angebot {a.name}" + (f" zu Ihrer Anfrage {a.anfrage_nr}" if a.anfrage_nr else "")
	return {
		"an": an, "cc": cc, "betreff": betreff, "text": text, "anhang": f"Angebot {a.name}.pdf",
		"bezug": {"betreff": v.betreff or "", "datum": _iso(v.datum)} if v else None,
		"versandt": _iso(a.versandt_am), "nachgefasst": _iso(a.get("nachgefasst_am")), "anzahl": a.get("nachfass_anzahl") or 0,
		"bereit": bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False)), "absender": s.benutzer or "",
	}


@frappe.whitelist(methods=["POST"])
def nachfassen_senden(angebot, an, cc="", betreff="", text="", pdf=1):
	"""Schickt die Nachfass-Mail (Text und HTML, auf Wunsch mit dem Angebot noch einmal als PDF) als Antwort auf unsere
	letzte Mail zum Angebot. Danach: Kopie in „Gesendet“, Eintrag im Versandprotokoll und im Verlauf der Anfrage,
	am Angebot „nachgefasst am“ und die Anzahl."""
	nur_cnc()
	zeichnungsschutz.nur_buero()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api import angebot as angebot_api
	from cnc_one.api.firma import firma_ui

	a = frappe.get_doc("Angebot", angebot)
	a.check_permission("write")
	_nachfassen_pruefen(a)
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip() or not (text or "").strip():
		frappe.throw(_("Bitte Betreff und Text eintragen."))

	s = mail.einstellungen()
	d, letzte, _an, _cc = _empfaenger_aus_angebot(a, s)
	v = _letzter_versand(a)
	bezug_id = (v.message_id if v else "") or (letzte.message_id if letzte else "")
	referenzen = ""
	if bezug_id:
		frueher = next((n for n in (d.nachrichten if d else []) if n.message_id == bezug_id), None)
		vorher = (frueher.referenzen if frueher else "") or ""
		referenzen = " ".join(x for x in (vorher.strip(), bezug_id) if x)

	firmenname = firma_ui().get("firmenname", "")
	msg = EmailMessage()
	msg["From"] = formataddr((absender_fuer(firmenname, s.absender_name)[1], s.benutzer or ""))
	msg["To"] = ", ".join(an_liste)
	if cc_liste:
		msg["Cc"] = ", ".join(cc_liste)
	msg["Subject"] = betreff.strip()
	msg["Date"] = formatdate(localtime=True)
	msg["Message-ID"] = make_msgid(domain=(s.benutzer or "cnc-one.local").rsplit("@", 1)[-1])
	if bezug_id:
		msg["In-Reply-To"] = bezug_id
		msg["References"] = referenzen
	msg.set_content(text)
	msg.add_alternative(antwort_html(text), subtype="html")
	anhaenge = []
	if frappe.utils.cint(pdf):
		datei = angebot_api.pdf_ablegen(a)
		with open(datei.get_full_path(), "rb") as fh:
			inhalt = fh.read()
		msg.add_attachment(inhalt, maintype="application", subtype="pdf", filename=datei.file_name)
		anhaenge.append({"name": datei.file_name, "url": datei.file_url, "groesse": len(inhalt)})

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Angebot", a.name))
	hinweis = mail.gesendet_ablegen(s, msg)

	if d:
		d.append("nachrichten", {
			"richtung": "Ausgang", "datum": now_datetime(), "von_email": (s.benutzer or "").lower(),
			"von_name": absender_fuer(firmenname, s.absender_name)[1], "an": msg["To"], "cc": msg["Cc"] or "", "betreff": msg["Subject"],
			"message_id": msg["Message-ID"], "in_reply_to": bezug_id, "referenzen": referenzen, "text": text,
			"html": antwort_html(text, ganz=False), "anhaenge": json.dumps(anhaenge, ensure_ascii=False),
		})
		d.save(ignore_permissions=True)
	a.db_set({"nachgefasst_am": now_datetime(), "nachfass_anzahl": (a.get("nachfass_anzahl") or 0) + 1}, update_modified=False)
	return {"angebot": angebot_api.angebot_ui(frappe.get_doc("Angebot", a.name)), "hinweis": hinweis}


# ----------------------------------------------------------------- Freie Antwort (wie in Outlook)
FREI_VORLAGE = "{anrede},\n\n\n\nMit freundlichen Grüßen\n{absender}"
MAX_ANHAENGE = 10
MAX_ANHANG_BYTES = 20 * 1024 * 1024


def _bezug(d, nachricht=None):
	"""Die Nachricht, auf die geantwortet wird: die gewählte, sonst die letzte vom Absender."""
	if nachricht:
		n = next((x for x in d.nachrichten if x.name == nachricht), None)
		if not n:
			frappe.throw(_("Diese Nachricht gehört nicht zu der Mail."))
		return n
	return _letzte_eingang(d) or (max(d.nachrichten, key=lambda x: (x.datum or d.datum, x.idx)) if d.nachrichten else None)


def _frei_empfaenger(d, n, s, allen):
	eigene = (s.benutzer or "").lower()
	if n is None:
		return d.von_email or "", ""
	if n.richtung == "Ausgang":  # auf eigene Mail „antworten“ = noch einmal an dieselben
		return n.an or "", n.cc or ""
	an = n.von_email or d.von_email or ""
	cc = [x for x in dict.fromkeys(_adressliste(n.an, n.cc)) if x not in (eigene, an.lower())] if allen else []
	return an, ", ".join(cc)


@frappe.whitelist(methods=["POST"])
def antwort_frei_vorschlag(id, nachricht=None, allen=0, weiterleiten=0):
	"""Vorschlag für eine normale Antwort (Rückfrage o. Ä.): an den Absender (mit `allen` auch an alle in An/Cc),
	Betreff mit AW:/WG:, Anrede und Signatur des Benutzers; die Nachricht wird beim Senden darunter zitiert."""
	nur_cnc()
	from cnc_one.api.firma import firma_ui

	d = frappe.get_doc("Mail Anfrage", id)
	d.check_permission("read")
	s = mail.einstellungen()
	n = _bezug(d, nachricht)
	wg = frappe.utils.cint(weiterleiten)
	an, cc = ("", "") if wg else _frei_empfaenger(d, n, s, frappe.utils.cint(allen))
	firma = firma_ui().get("firmenname", "")
	text = FREI_VORLAGE.format_map(_Platzhalter(
		anrede="Guten Tag" if wg else _anrede(d.kunde, (an or "").lower()), absender=absender_fuer(firma, s.absender_name)[0], firma=firma,
	))
	alt = (n.betreff if n else "") or d.betreff or ""
	betreff = (alt if re.match(r"^\s*(wg|fw|fwd)\s*:", alt, re.I) else f"WG: {alt}") if wg else antwort_betreff(alt)
	return {
		"an": an, "cc": cc, "betreff": betreff, "text": text, "nachricht": n.name if n else "", "weiterleiten": bool(wg),
		"anhaengeBezug": [a for a in _anhaenge(n)] if (n and wg) else [],
		"antwortAuf": {"vonName": n.von_name or n.von_email, "datum": _iso(n.datum)} if n else None,
		"zitat": {"kopf": _zitat_kopf(n), "text": n.text or "", "html": n.html or ""} if n else None,
		"bereit": bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False)), "absender": s.benutzer or "",
	}


def _anhaenge_lesen(anhaenge):
	"""[{name, inhalt (base64)}] → [(name, bytes)] mit Grenzen für Anzahl und Größe."""
	import base64

	if isinstance(anhaenge, str):
		anhaenge = json.loads(anhaenge or "[]")
	out, summe = [], 0
	for a in (anhaenge or [])[: MAX_ANHAENGE + 1]:
		if len(out) >= MAX_ANHAENGE:
			frappe.throw(_("Höchstens {0} Anhänge.").format(MAX_ANHAENGE))
		name = os.path.basename(str(a.get("name") or "").replace("\\", "/")).strip()[:180] or "Anhang"
		inhalt = base64.b64decode(a.get("inhalt") or "", validate=False)
		summe += len(inhalt)
		if summe > MAX_ANHANG_BYTES:
			frappe.throw(_("Die Anhänge sind zusammen zu groß (höchstens 20 MB)."))
		out.append((name, inhalt))
	return out


# ----------------------------------------------------------------- Nicht übernommene Anhänge von Hand holen
def _zur_nachricht(nachricht):
	"""(Beleg, Nachricht) zu einer eingegangenen Mail: Mail Anfrage oder Lieferantenanfrage, mit Schreibrecht."""
	r = frappe.db.get_value("Mail Nachricht", nachricht, ["parent", "parenttype", "richtung"], as_dict=True)
	if not r or r.richtung != "Eingang" or r.parenttype not in ("Mail Anfrage", "Lieferantenanfrage"):
		frappe.throw(_("Diese Mail gibt es nicht."))
	d = frappe.get_doc(r.parenttype, r.parent)
	d.check_permission("write")
	return d, next(n for n in d.nachrichten if n.name == nachricht)


def _warnung(d):
	return _("Der Absender dieser Mail ist nicht bestätigt und könnte gefälscht sein.") if d.get("absender_warnung") else ""


def _mail_aus_postfach(z):
	import email

	roh, rechnung = anhang_holen.aus_postfach(z.message_id)
	if not roh:
		return None, None, False
	msg = email.message_from_bytes(roh, policy=mail.POLICY)
	return msg, mail._anhaenge(msg), rechnung


@frappe.whitelist(methods=["POST"])
def anhaenge_pruefen(nachricht):
	"""Alle Anhänge der Mail, wie sie im Postfach liegt, mit Stand: { gefunden, warnung, dateien: [{ nr, name, groesse, stufe, grund, aus }] }"""
	nur_cnc()
	d, z = _zur_nachricht(nachricht)
	msg, dateien, _r = _mail_aus_postfach(z)
	return {"gefunden": msg is not None, "warnung": _warnung(d), "dateien": anhang_holen.ui(anhang_holen.kandidaten(d, z, dateien)) if msg is not None else []}


@frappe.whitelist(methods=["POST"])
def anhaenge_nachholen(nachricht, nummern, bestaetigt=None):
	"""Die gewählten Anhänge aus dem Postfach übernehmen; `bestaetigt`: Nummern, die trotz Hinweis übernommen werden sollen.
	{ uebernommen, hinweise }"""
	nur_cnc()
	nummern, bestaetigt = (set(map(str, frappe.parse_json(x) or [])) for x in (nummern, bestaetigt or "[]"))
	d, z = _zur_nachricht(nachricht)
	msg, dateien, rechnung = _mail_aus_postfach(z)
	if msg is None:
		frappe.throw(_("Die Mail liegt nicht mehr im Postfach. Die Datei lässt sich vom Computer hinzufügen."))
	liste = [x for x in anhang_holen.kandidaten(d, z, dateien) if x["nr"] in nummern]
	neu, hinweise = anhang_holen.uebernehmen(d, z, liste, bestaetigt)
	if neu and d.doctype == "Mail Anfrage":
		mail._eingangsrechnungen(msg, d, neu, alle_pdf=rechnung)
	return {"uebernommen": len(neu), "hinweise": hinweise}


@frappe.whitelist(methods=["POST"])
def anhaenge_hochladen(nachricht, anhaenge, bestaetigt=0):
	"""Dateien vom Computer an die Mail hängen ([{ name, inhalt (base64) }]), geprüft wie beim Abruf. Ist etwas zu bestätigen
	oder gesperrt, wird nichts gespeichert und die Liste kommt zurück: { uebernommen, hinweise, offen: [...] }"""
	nur_cnc()
	d, z = _zur_nachricht(nachricht)
	liste = [x for x in anhang_holen.kandidaten(d, z, _anhaenge_lesen(anhaenge)) if not x["aus"]]
	if any(x["stufe"] == "gesperrt" or (x["stufe"] in ("frage", "inhalt") and not frappe.utils.cint(bestaetigt)) for x in liste):
		return {"uebernommen": 0, "hinweise": [], "offen": anhang_holen.ui(liste)}
	neu, hinweise = anhang_holen.uebernehmen(d, z, liste, {x["nr"] for x in liste})
	return {"uebernommen": len(neu), "hinweise": hinweise, "offen": []}


@frappe.whitelist(methods=["POST"])
def antwort_frei_senden(id, an, cc="", betreff="", text="", nachricht=None, zitieren=1, anhaenge=None, bezug_anhaenge=None, weiterleiten=0):
	"""Normale Mail im Verlauf: als Antwort (In-Reply-To/References) oder Weiterleitung, Text + HTML, Zitat darunter,
	eigene Anhänge und bei Weiterleitung die Anhänge der Nachricht. Kopie in „Gesendet“, Nachricht im Verlauf;
	eine neue Anfrage gilt danach als „In Bearbeitung“ (Rückfrage), am Angebot ändert sich nichts."""
	nur_cnc()
	zeichnungsschutz.nur_buero()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api.firma import firma_ui

	d = frappe.get_doc("Mail Anfrage", id)
	d.check_permission("write")
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))
	if not (text or "").strip():
		frappe.throw(_("Bitte einen Text schreiben."))
	wg = frappe.utils.cint(weiterleiten)
	n = _bezug(d, nachricht)
	dateien = _anhaenge_lesen(anhaenge)
	# Weiterleiten: gewählte Anhänge der Nachricht mitschicken (nur Dateien, die an dieser Mail hängen)
	if isinstance(bezug_anhaenge, str):
		bezug_anhaenge = json.loads(bezug_anhaenge or "[]")
	if n and bezug_anhaenge:
		erlaubt = {a.get("url"): a for a in _anhaenge(n)}
		for url in bezug_anhaenge:
			f = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name}, "name") if url in erlaubt else None
			if f:
				fd = frappe.get_doc("File", f)
				with open(fd.get_full_path(), "rb") as fh:
					dateien.append((erlaubt[url].get("name") or fd.file_name, fh.read()))
		if sum(len(x[1]) for x in dateien) > MAX_ANHANG_BYTES:
			frappe.throw(_("Die Anhänge sind zusammen zu groß (höchstens 20 MB)."))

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
	referenzen = ""
	if n and n.message_id and not wg:
		msg["In-Reply-To"] = n.message_id
		referenzen = " ".join(x for x in ((n.referenzen or "").strip(), n.message_id) if x)
		msg["References"] = referenzen
	zitat = n if (n and frappe.utils.cint(zitieren)) else None
	klartext = (text or "") + (_zitat(zitat) if zitat else "")
	html = antwort_html(text, zitat)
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
	for name, inhalt in dateien:
		haupt, _s, unter = (mimetypes.guess_type(name)[0] or "application/octet-stream").partition("/")
		msg.add_attachment(inhalt, maintype=haupt, subtype=unter, filename=name)

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Mail Anfrage", d.name))
	hinweis = mail.gesendet_ablegen(s, msg)

	# eigene Anhänge an der Mail ablegen, damit sie im Verlauf stehen
	liste = []
	for name, inhalt in dateien:
		f = frappe.get_doc({"doctype": "File", "file_name": name, "content": inhalt, "is_private": 1, "attached_to_doctype": "Mail Anfrage", "attached_to_name": d.name})
		f.save(ignore_permissions=True)
		liste.append({"name": name, "url": f.file_url, "groesse": len(inhalt)})
	d.append("nachrichten", {
		"richtung": "Ausgang", "datum": now_datetime(), "von_email": (s.benutzer or "").lower(), "von_name": absender_name,
		"an": msg["To"], "cc": msg["Cc"] or "", "betreff": msg["Subject"], "message_id": msg["Message-ID"],
		"in_reply_to": msg["In-Reply-To"] or "", "referenzen": referenzen, "text": klartext, "html": antwort_html(text, zitat, ganz=False),
		"anhaenge": json.dumps(liste, ensure_ascii=False),
	})
	if d.status == "Neu":
		d.status = "In Bearbeitung"
	d.neue_antwort = 0
	d.save()
	return {"anfrage": anfrage_ui(d), "hinweis": hinweis}


# ----------------------------------------------------------------- Auftragsbestätigung per Mail
AB_VORLAGE = (
	"{anrede},\n\nvielen Dank für Ihren Auftrag{bestellung}. Anbei erhalten Sie unsere Auftragsbestätigung {auftrag}.\n\n"
	"Bitte prüfen Sie die Angaben und geben Sie uns Bescheid, falls etwas nicht stimmt.\n\nMit freundlichen Grüßen\n{absender}"
)


AB_AENDERUNG_VORLAGE = (
	"{anrede},\n\nwie besprochen haben wir Ihren Auftrag{bestellung} geändert. Anbei erhalten Sie die geänderte "
	"Auftragsbestätigung {auftrag}.\n\nBitte prüfen Sie die Angaben und geben Sie uns Bescheid, falls etwas nicht stimmt.\n\n"
	"Mit freundlichen Grüßen\n{absender}"
)


def _ab_empfaenger(d):
	if d.kontakt_email:
		return d.kontakt_email
	kontakt = (kunde_ui(frappe.get_doc("Kunde", d.kunde)).get("kontakt") or {}) if d.kunde else {}
	return kontakt.get("email", "")


@frappe.whitelist(methods=["POST"])
def ab_vorschlag(auftrag):
	"""Vorschlag für die Mail mit der Auftragsbestätigung: an den Ansprechpartner des Auftrags, sonst an den Kontakt des Kunden."""
	nur_cnc()
	from cnc_one.api import belegdruck
	from cnc_one.api.firma import firma_ui

	d = frappe.get_doc("Auftrag", auftrag)
	d.check_permission("read")
	s = mail.einstellungen()
	an = _ab_empfaenger(d)
	firma = firma_ui().get("firmenname", "")
	werte = _Platzhalter(
		anrede=_anrede(d.kunde, (an or "").lower()), auftrag=d.name, bestellung=f" {d.kundenbestellnr}" if d.kundenbestellnr else "",
		absender=absender_fuer(firma, s.absender_name)[0], firma=firma,
	)
	betreff = f"Auftragsbestätigung {d.name}" + (f" (Änderung {d.aenderung_nr})" if d.aenderung_nr else "") + (f" zu Ihrer Bestellung {d.kundenbestellnr}" if d.kundenbestellnr else "")
	bereit = bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False))
	return {
		"an": an, "cc": "", "betreff": betreff, "text": (AB_AENDERUNG_VORLAGE if d.aenderung_nr else AB_VORLAGE).format_map(werte), "anhang": belegdruck.ab_dateiname(d),
		"bereit": bereit, "absender": s.benutzer or "", "gesendetAm": _iso(d.ab_gesendet_am) if d.ab_gesendet_am else "",
	}


@frappe.whitelist(methods=["POST"])
def ab_senden(auftrag, an, cc="", betreff="", text=""):
	"""Schickt die Auftragsbestätigung als PDF per Mail (Text und HTML), legt eine Kopie in „Gesendet“ ab, das PDF am
	Auftrag und vermerkt, wann und an wen sie ging."""
	nur_cnc()
	zeichnungsschutz.nur_buero()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api import belegdruck
	from cnc_one.api.auftrag import auftrag_ui
	from cnc_one.api.firma import firma_ui

	d = frappe.get_doc("Auftrag", auftrag)
	d.check_permission("write")
	if d.status == "Storniert":
		frappe.throw(_("Ein stornierter Auftrag wird nicht bestätigt."))
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))

	s = mail.einstellungen()
	d.ab_gesendet_am = now_datetime()
	datei = belegdruck.ab_pdf_ablegen(d)
	d.ab_aenderung = d.aenderung_nr or 0
	with open(datei.get_full_path(), "rb") as fh:
		inhalt = fh.read()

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
	msg.add_attachment(inhalt, maintype="application", subtype="pdf", filename=datei.file_name)

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Auftrag", d.name))
	hinweis = mail.gesendet_ablegen(s, msg)
	d.ab_gesendet_an = msg["To"]
	d.save()
	return {"auftrag": auftrag_ui(d), "hinweis": hinweis}


# ----------------------------------------------------------------- Rechnung per Mail
RECHNUNG_VORLAGE = (
	"{anrede},\n\nanbei erhalten Sie unsere Rechnung {rechnung}{bestellung} über {betrag}.\n\n"
	"Bitte überweisen Sie den Betrag bis zum {faellig}. Die Bankverbindung steht auf der Rechnung.\n\n"
	"Mit freundlichen Grüßen\n{absender}"
)


def _rechnung_empfaenger(r):
	"""An die Rechnungs-E-Mail des Kunden, sonst an den Rechnungskontakt (wie in der E-Rechnung)."""
	eigene = frappe.db.get_value("Kunde", r.kunde, "rechnung_email") if r.kunde else ""
	return (eigene or r.kunde_email or "").strip()


def _rechnung_betreff(r):
	art = "Stornorechnung" if r.art == "Storno" else "Rechnung"
	return f"{art} {r.rechnungsnummer}" + (f" zu Bestellnummer {r.kundenbestellnr}" if r.kundenbestellnr else f" zu Auftrag {r.auftrag}")


def _eur_text(betrag):
	return f"{betrag:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


@frappe.whitelist(methods=["POST"])
def rechnung_vorschlag(rechnung):
	"""Vorschlag für die Mail mit der Rechnung: an die Rechnungs-E-Mail des Kunden, Betreff und Text nennen die Bestellnummer."""
	nur_cnc()
	from cnc_one.api.firma import firma_ui

	r = frappe.get_doc("Rechnung", rechnung)
	r.check_permission("read")
	if r.status == "Entwurf" or not r.rechnungsnummer:
		frappe.throw(_("Bitte die Rechnung zuerst festschreiben."))
	s = mail.einstellungen()
	an = _rechnung_empfaenger(r)
	firma = firma_ui().get("firmenname", "")
	werte = _Platzhalter(
		anrede=_anrede(r.kunde, an.split(",")[0].strip().lower()), rechnung=r.rechnungsnummer,
		bestellung=f" zu Bestellnummer {r.kundenbestellnr}" if r.kundenbestellnr else f" zu Auftrag {r.auftrag}",
		auftrag=r.auftrag or "", betrag=_eur_text(r.brutto or 0),
		faellig=frappe.utils.getdate(r.faellig_am).strftime("%d.%m.%Y") if r.faellig_am else "",
		absender=absender_fuer(firma, s.absender_name)[0], firma=firma,
	)
	bereit = bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False))
	return {
		"an": an, "cc": "", "betreff": _rechnung_betreff(r), "text": (s.get("rechnung_vorlage") or RECHNUNG_VORLAGE).format_map(werte),
		"anhang": f"{r.rechnungsnummer}.pdf", "bereit": bereit, "absender": s.benutzer or "",
		"gesendetAm": _iso(r.gesendet_am) if r.get("gesendet_am") else "", "ohneAdresse": not an,
		"keineERechnung": "" if r.erechnung_status == "ZUGFeRD" else (r.erechnung_hinweis or _("Die E-Rechnung ist noch nicht erzeugt.")),
	}


@frappe.whitelist(methods=["POST"])
def rechnung_senden(rechnung, an, cc="", betreff="", text="", ohne_erechnung=0):
	"""Ein PDF ohne E-Rechnungsdaten geht nur raus, wenn der Benutzer das ausdrücklich bestätigt (`ohne_erechnung`).
	Schickt die festgeschriebene Rechnung (PDF mit ZUGFeRD) per Mail, legt eine Kopie in „Gesendet“ ab und vermerkt,
	wann und an wen sie ging."""
	nur_cnc()
	zeichnungsschutz.nur_buero()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api import erechnung as ablage
	from cnc_one.api.firma import firma_ui
	from cnc_one.api.rechnung import rechnung_ui

	r = frappe.get_doc("Rechnung", rechnung)
	r.check_permission("write")
	if r.status == "Entwurf" or not r.rechnungsnummer:
		frappe.throw(_("Bitte die Rechnung zuerst festschreiben."))
	an_liste, cc_liste = _adressliste(an), _adressliste(cc)
	if not an_liste:
		frappe.throw(_("Bitte einen Empfänger eintragen."))
	for x in an_liste + cc_liste:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))

	name = ablage._datei_suchen(r)
	if not name:
		ablage.erzeugen(r)
		name = ablage._datei_suchen(r)
	if not name:
		frappe.throw(_("Zu dieser Rechnung gibt es noch kein PDF."))
	status, grund = frappe.db.get_value("Rechnung", r.name, ["erechnung_status", "erechnung_hinweis"])
	if status != "ZUGFeRD" and not frappe.utils.cint(ohne_erechnung):
		frappe.throw(_("Diese Rechnung ist keine E-Rechnung, nur ein normales PDF. {0}").format(grund or ""), title=_("Keine E-Rechnung"))
	datei = frappe.get_doc("File", name)
	with open(datei.get_full_path(), "rb") as fh:
		inhalt = fh.read()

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
	msg.add_attachment(inhalt, maintype="application", subtype="pdf", filename=f"{r.rechnungsnummer}.pdf")

	mail.smtp_senden(s, msg, an_liste + cc_liste, ("Rechnung", r.name))
	hinweis = mail.gesendet_ablegen(s, msg)
	frappe.db.set_value("Rechnung", r.name, {"gesendet_am": now_datetime(), "gesendet_an": msg["To"]}, update_modified=False)
	return {"rechnung": rechnung_ui(frappe.get_doc("Rechnung", r.name)), "hinweis": hinweis}


# ----------------------------------------------------------------- Tabellen in Anfragen
TABELLEN_ROLLEN = ("teilenummer", "bezeichnung", "zeichnungsnr", "revision", "zeichnungsdatum", "menge", "liefertermin", "werkstoff", "hinweis")


def _kopf(text):
	"""Spaltenüberschrift zum Vergleichen: klein, ohne doppelte Leerzeichen."""
	return " ".join((text or "").lower().split())


def _tabellenvorlage_roh(kunde):
	roh = frappe.db.get_value("Kunde", kunde, "tabellenvorlage") if kunde else None
	v = json.loads(roh) if isinstance(roh, str) and roh else (roh or {})
	return {"kontakte": dict(v.get("kontakte") or {}), "kunde": dict(v.get("kunde") or {}), "dateiname": v.get("dateiname") or ""}


def tabellenvorlage(kunde, kontakt):
	"""Angelernte Spalten { rolle: überschrift } für Kunde und Kontakt: zuerst die des Kontakts, sonst die zuletzt beim
	Kunden angelernte. `quelle`: "Kontakt", "Kunde" oder "" (dann gilt die allgemeine Erkennung)."""
	v = _tabellenvorlage_roh(kunde)
	# `dateiname`: was der Dateiname der Zeichnung beim Kunden ist ("teilenummer" oder "zeichnungsnr")
	dateiname = v["dateiname"] or "teilenummer"
	eigene = v["kontakte"].get((kontakt or "").lower())
	if eigene:
		return {"spalten": eigene, "quelle": "Kontakt", "dateiname": dateiname}
	if v["kunde"]:
		return {"spalten": v["kunde"], "quelle": "Kunde", "dateiname": dateiname}
	return {"spalten": {}, "quelle": "", "dateiname": dateiname}


@frappe.whitelist(methods=["POST"])
def tabellenvorlage_lernen(id, spalten):
	"""Merkt sich die Spalten der Tabelle (`spalten`: { rolle: überschrift }) für den Kontakt (Absender) und als Standard
	des Kunden. Liefert die neue Vorlage."""
	nur_cnc()
	d = _geladen(id)
	if not d.kunde:
		frappe.throw(_("Bitte zuerst den Kunden zuordnen."))
	if isinstance(spalten, str):
		spalten = frappe.parse_json(spalten)
	sauber = {r: _kopf(spalten[r]) for r in TABELLEN_ROLLEN if (spalten or {}).get(r) and _kopf(spalten[r])}
	if "teilenummer" not in sauber and "zeichnungsnr" not in sauber:
		frappe.throw(_("Bitte die Spalte mit der Teilenummer oder der Zeichnungsnummer angeben."))
	v = _tabellenvorlage_roh(d.kunde)
	v["kontakte"][(d.von_email or "").lower()] = sauber
	v["kunde"] = sauber
	frappe.db.set_value("Kunde", d.kunde, "tabellenvorlage", json.dumps(v, ensure_ascii=False))
	return tabellenvorlage(d.kunde, d.von_email)


@frappe.whitelist(methods=["POST"])
def dateiname_setzen(id, wert):
	"""Merkt beim Kunden der Anfrage, was der Dateiname seiner Zeichnungen ist: "teilenummer" oder "zeichnungsnr"."""
	nur_cnc()
	if wert not in ("teilenummer", "zeichnungsnr"):
		frappe.throw(_("Unbekannte Angabe {0}.").format(wert))
	d = _geladen(id)
	if not d.kunde:
		frappe.throw(_("Bitte zuerst den Kunden zuordnen."))
	v = _tabellenvorlage_roh(d.kunde)
	v["dateiname"] = wert
	frappe.db.set_value("Kunde", d.kunde, "tabellenvorlage", json.dumps(v, ensure_ascii=False))
	return tabellenvorlage(d.kunde, d.von_email)


@frappe.whitelist(methods=["POST"])
def tabellenvorlage_vergessen(id):
	"""Vergisst die angelernten Spalten des Kontakts (und den Standard des Kunden, wenn er von dort stammt)."""
	nur_cnc()
	d = _geladen(id)
	if not d.kunde:
		return tabellenvorlage(None, None)
	v = _tabellenvorlage_roh(d.kunde)
	eigene = v["kontakte"].pop((d.von_email or "").lower(), None)
	if eigene is not None and v["kunde"] == eigene:
		v["kunde"] = {}
	frappe.db.set_value("Kunde", d.kunde, "tabellenvorlage", json.dumps(v, ensure_ascii=False))
	return tabellenvorlage(d.kunde, d.von_email)


@frappe.whitelist(methods=["POST"])
def angelernt(kunde):
	"""Alles, was für einen Kunden angelernt ist, zum Ansehen in den Stammdaten: Spalten der Tabellen in Anfrage-Mails
	(je Absender und der Standard des Kunden) und die Regeln der Zeichnungserkennung."""
	nur_cnc()
	from cnc_one.api import zeichnung

	if not kunde or not frappe.db.exists("Kunde", kunde):
		frappe.throw(_("Den Kunden {0} gibt es nicht.").format(kunde or ""))
	v = _tabellenvorlage_roh(kunde)
	return {
		"tabellen": {"kontakte": v["kontakte"], "kunde": v["kunde"]},
		"zeichnung": zeichnung._lesen(kunde),
	}


@frappe.whitelist(methods=["POST"])
def tabellenvorlage_entfernen(kunde, kontakt=""):
	"""Angelernte Tabellenspalten aus den Stammdaten löschen: eines Absenders (`kontakt`) oder den Standard des Kunden."""
	nur_cnc()
	frappe.get_doc("Kunde", kunde).check_permission("write")
	v = _tabellenvorlage_roh(kunde)
	if kontakt:
		v["kontakte"].pop(kontakt.lower(), None)
	else:
		v["kunde"] = {}
	frappe.db.set_value("Kunde", kunde, "tabellenvorlage", json.dumps(v, ensure_ascii=False))
	return angelernt(kunde)
