"""Lieferantenanfragen. Eine Anfrage geht an einen Lieferanten und enthält mehrere Positionen.

Aus der Workbench für Fremdvergaben eines Angebots, oder frei (ohne Angebot) z. B. für Material: dann trägt man
Bezeichnung, Werkstoff, Abmessung, Einheit und Mengen selbst ein."""

ARTEN = ("Fremdvergabe", "Material", "Sonstiges")
EINHEITEN = ("Stk", "m", "kg", "Stangen", "Platten", "Zuschnitte")

import json
import mimetypes
import re

import frappe
from frappe import _

from cnc_one.api import bauteil as bauteil_api
from cnc_one.api.einstellung import absender_fuer
from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import versand
from cnc_one.logic.daten import als_json, datum, iso


def anfrage_ui(d):
	"""Die Anfrage in der Form, die die Oberfläche erwartet."""
	antwort = None
	if d.preise or d.lieferantenangebot_nr:
		antwort = {
			"angebotsnr": d.lieferantenangebot_nr or "",
			"gueltigBis": datum(d.gueltig_bis),
			"lieferzeit": d.lieferzeit or "",
			"preise": [{"posKey": z.position_key, "menge": z.menge, "proStk": z.pro_stk or 0, "einmalig": z.einmalig or 0} for z in d.preise],
			"nebenkosten": d.nebenkosten or 0,
			"nebenkostenText": d.nebenkosten_text or "",
			"pdf": d.angebot_pdf or "",
			"daten": als_json(d.angebot_daten) if d.angebot_daten else None,
		}
	return {
		"id": d.name,
		"vorgang": d.vorgang or d.name,
		"lieferantId": d.lieferant,
		"lieferantName": d.lieferant,
		"lieferantEmail": frappe.db.get_value("Lieferant", d.lieferant, "email") or "",
		"versendetAm": iso(d.versendet_am) if d.versendet_am else "",
		"neueAntwort": bool(d.neue_antwort),
		"zuschlag": bool(d.zuschlag),
		**_zuschlag_fuer(d),
		"nachrichten": [
			{
				"id": n.name, "hinweis": n.hinweis or "",
				"richtung": n.richtung, "datum": iso(n.datum) if n.datum else "", "vonEmail": n.von_email or "", "vonName": n.von_name or "",
				"an": n.an or "", "betreff": n.betreff or "", "text": n.text or "", "html": n.html or "",
				"anhaenge": als_json(n.anhaenge) if n.anhaenge else [],
				"versand": vs.get(n.message_id) if n.richtung == "Ausgang" else None,
			}
			for vs in [versand.zu_ids([x.message_id for x in d.nachrichten if x.richtung == "Ausgang"])]
			for n in d.nachrichten
		],
		"erstellt": iso(d.creation),
		"status": d.status,
		"fassung": d.fassung or 0,
		"ursprung": d.ursprung or "",
		"vorgaenger": d.vorgaenger or "",
		"ersetztDurch": d.ersetzt_durch or "",
		"aenderungsgrund": d.aenderungsgrund or "",
		"notiz": d.notiz or "",
		"angebotId": d.angebot or "",
		"art": d.art or "Fremdvergabe",
		"kundeName": d.kunde_name or "",
		"positionen": [
			{
				"key": p.position_key,
				"teilId": p.teil_id or "",
				"teil": {
					"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "zeichnungsnr": p.zeichnungsnr or "",
					"material": p.material or "", "vorschaubild": bauteil_api.vorschau(p.bauteil) or bauteil_api.bild_aus_angebot(d.angebot, p.teil_id),
				},
				"agId": p.ag_id or "",
				"agName": p.ag_name or "",
				"abmessung": p.abmessung or "",
				"roh": als_json(p.roh) if p.roh else None,
				"anforderungen": p.anforderungen or "",
				"bemerkung": p.get("bemerkung") or "",
				"liefertermin": datum(p.liefertermin) if p.liefertermin else "",
				"einheit": p.einheit or "Stk",
				"mengen": als_json(p.mengen) if p.mengen else [],
			}
			for p in d.positionen
		],
		"antwort": antwort,
	}


def alle_ui():
	namen = frappe.get_list("Lieferantenanfrage", pluck="name", order_by="creation desc", limit_page_length=0)
	return [anfrage_ui(frappe.get_doc("Lieferantenanfrage", n)) for n in namen]


@frappe.whitelist(methods=["POST"])
def liste():
	nur_cnc()
	return alle_ui()


def _mengen(werte):
	return sorted({int(m) for m in (werte or []) if int(m or 0) > 0})


@frappe.whitelist(methods=["POST"])
def anlegen(angebot="", lieferanten=None, positionen=None, notiz="", art="", frei=0):
	"""Eine Anfrage (eine Nummer, der Vorgang) an alle gewählten Lieferanten. Intern bekommt jeder Lieferant einen eigenen
	Datensatz (für seine Antwort und Preise): der erste trägt die Nummer, die weiteren dieselbe mit .2, .3 … Liefert die
	neuen Anfragen.

	Mit `angebot` (aus der Workbench): `positionen` = [{ teilId, teil: {name, teilenummer, zeichnungsnr, material}, agId, agName, mengen }].
	Ohne `angebot` (freie Anfrage, z. B. Material): [{ teil: {name, material}, agName, abmessung, anforderungen, einheit, mengen }].
	Material zu einem Angebot (art = Material, aus der Workbench): wie die freie Anfrage, aber mit Bezug zum Angebot.
	Freie Anfrage aus der Workbench (`frei`, mit `angebot`): Positionen wie die freie Anfrage (Freitext, Menge, Einheit,
	Termin), ohne Fremd-Arbeitsgang oder Rohmaterial aus dem Baum; mit `teilId` + Teilenummer optional Bezug zu einem
	Bauteil des Angebots (dann kann die geschwärzte Zeichnung mit).
	"""
	nur_cnc()
	lieferanten, positionen = _eingabe(lieferanten, positionen)
	ang = frappe.get_doc("Angebot", angebot) if angebot else None
	art = art if art in ARTEN else ("Fremdvergabe" if ang else "Material")
	zeilen = _zeilen(ang, art, positionen, frei=bool(frappe.utils.cint(frei)))

	neu = []
	vorgang = None  # alle Anfragen dieses Aufrufs gehören zusammen: Nummer der ersten
	for i, l in enumerate(lieferanten, 1):
		doc = frappe.new_doc("Lieferantenanfrage")
		doc.lieferant = l
		doc.angebot = ang.name if ang else None
		doc.art = art
		doc.status = "Gesendet"
		doc.notiz = (notiz or "").strip()
		for z in zeilen:
			doc.append("positionen", dict(z))
		doc.vorgang = vorgang
		_einfuegen(doc, vorgang, i)
		if not vorgang:
			vorgang = doc.name
			doc.db_set("vorgang", vorgang, update_modified=False)
		neu.append(anfrage_ui(doc))
	return neu


def _name_im_vorgang(vorgang, i):
	"""Name des i-ten Lieferanten-Datensatzes eines Vorgangs: LA-2026-0025, LA-2026-0025.2, LA-2026-0025.3 …"""
	return vorgang if i == 1 else f"{vorgang}.{i}"


def _einfuegen(doc, vorgang, i):
	"""Datensatz eines Lieferanten einfügen: der erste bekommt die nächste Nummer, die weiteren die Nummer des Vorgangs mit .i."""
	if not vorgang:
		doc.insert()
		return
	n = i
	while frappe.db.exists("Lieferantenanfrage", _name_im_vorgang(vorgang, n)):
		n += 1
	doc.insert(set_name=_name_im_vorgang(vorgang, n))


def _eingabe(lieferanten, positionen):
	if isinstance(lieferanten, str):
		lieferanten = frappe.parse_json(lieferanten)
	if isinstance(positionen, str):
		positionen = frappe.parse_json(positionen)
	if not lieferanten:
		frappe.throw(_("Bitte mindestens einen Lieferanten wählen."))
	if not positionen:
		frappe.throw(_("Bitte mindestens eine Position wählen."))
	for l in lieferanten:
		if not frappe.db.exists("Lieferant", l):
			frappe.throw(_("Den Lieferanten {0} gibt es nicht.").format(l))
	return list(dict.fromkeys(lieferanten)), positionen


def _roh(r):
	"""Rohmaterial-Auswahl einer Materialposition (zum späteren Ändern), nur bekannte Felder."""
	if not isinstance(r, dict):
		return None
	felder = ("werkstoff", "zustand", "form", "ausfuehrung", "abmessungId", "abmessung", "artikel")
	out = {f: str(r.get(f) or "")[:140] for f in felder}
	out["anforderungen"] = r.get("anforderungen") if isinstance(r.get("anforderungen"), dict) else {}
	for f in ("laenge", "breite"):
		out[f] = max(float(r.get(f) or 0), 0)
	return json.dumps(out, ensure_ascii=False)


def _termin(wert):
	"""Gewünschter Liefertermin: ISO-Datum oder leer."""
	w = str(wert or "").strip()[:10]
	return w if re.match(r"^\d{4}-\d{2}-\d{2}$", w) else None


@frappe.whitelist(methods=["POST"])
def liefertermine(vorgang, termine=None, alle=""):
	"""Gewünschte Liefertermine der Positionen setzen (für alle Lieferanten des Vorgangs gleich): `termine` =
	{ positionKey: "JJJJ-MM-TT" | "" }, `alle` setzt jede Position auf dieses Datum."""
	nur_cnc()
	if isinstance(termine, str):
		termine = frappe.parse_json(termine) or {}
	termine = termine or {}
	docs = vorgang_docs(vorgang)
	for d in docs:
		d.check_permission("write")
		for p in d.positionen:
			if alle or p.position_key in termine:
				p.liefertermin = _termin(alle or termine.get(p.position_key))
		d.save()
	return [anfrage_ui(d) for d in docs]


def ist_frei(doc):
	"""Freie Anfrage (aus der Workbench oder dem Modul Anfragen): Positionen mit Schlüssel frei:1, frei:2 …"""
	return bool(doc.positionen) and all((p.position_key or "").startswith("frei:") for p in doc.positionen)


def _zeilen(ang, art, positionen, frei=False):
	zeilen = []
	for i, p in enumerate(positionen, 1):
		teil = p.get("teil") or {}
		mengen = _mengen(p.get("mengen"))
		if not mengen:
			frappe.throw(_("Jede Position braucht mindestens eine Menge."))
		material = art == "Material" and not frei
		if (not ang or material or frei) and not (teil.get("name") or "").strip():
			frappe.throw(_("Position {0} braucht eine Bezeichnung.").format(i))
		einheit = (p.get("einheit") or "Stk").strip()[:20] or "Stk"
		# Bezug zum Bauteil: Fremdvergabe immer, freie Position nur, wenn ein Bauteil des Angebots gewählt ist
		mit_bauteil = ang and (not material if not frei else bool(p.get("teilId")))
		zeilen.append({
			"position_key": f"frei:{i}" if frei or not ang else f"mat:{i}" if material else f"{p.get('teilId') or ''}:{p.get('agId') or ''}",
			"teil_id": p.get("teilId") or "",
			"bauteil": bauteil_api.finden(ang.kunde, teil.get("teilenummer")) if mit_bauteil else None,
			"teilenummer": (teil.get("teilenummer") or "").strip(),
			"bezeichnung": (teil.get("name") or "").strip(),
			"zeichnungsnr": (teil.get("zeichnungsnr") or "").strip(),
			"material": (teil.get("material") or "").strip(),
			"ag_id": p.get("agId") or "",
			"ag_name": (p.get("agName") or "").strip(),
			"abmessung": (p.get("abmessung") or "").strip()[:140],
			"roh": _roh(p.get("roh")),
			"anforderungen": (p.get("anforderungen") or "").strip()[:140],
			"bemerkung": (p.get("bemerkung") or "").strip()[:500],
			"liefertermin": _termin(p.get("liefertermin")),
			"einheit": einheit,
			"mengen": json.dumps(mengen),
		})
	return zeilen


@frappe.whitelist(methods=["POST"])
def aendern(vorgang, lieferanten=None, positionen=None, notiz="", grund=""):
	"""Neue Fassung einer Anfrage (eines Vorgangs): je Lieferant dieselbe Nummer mit -1, -2 … Die bisherigen Anfragen
	bleiben unverändert (mit Mails und Antworten) und gelten als ersetzt. Ein Lieferant, der neu dazukommt, bekommt eine
	neue Nummer. Positionen wie beim Anlegen; Art und Angebot bleiben."""
	nur_cnc()
	alte = vorgang_docs(vorgang)
	for d in alte:
		d.check_permission("write")
	ersetzt = next((d for d in alte if d.ersetzt_durch), None)
	if ersetzt:
		frappe.throw(_("Diese Anfrage ist schon durch {0} ersetzt. Bitte die neue Fassung ändern.").format(ersetzt.ersetzt_durch))
	lieferanten, positionen = _eingabe(lieferanten, positionen)
	erste = alte[0]
	ang = frappe.get_doc("Angebot", erste.angebot) if erste.angebot else None
	zeilen = _zeilen(ang, erste.art, positionen, frei=ist_frei(erste))
	wurzel = erste.ursprung or vorgang_stamm(erste.vorgang or erste.name)
	nr = int(frappe.db.sql("select coalesce(max(fassung), 0) from `tabLieferantenanfrage` where ursprung = %s", (wurzel,))[0][0] or 0) + 1
	neuer_vorgang = f"{wurzel}-{nr}"
	je = {d.lieferant: d for d in alte}
	neu = []
	for i, l in enumerate(lieferanten, 1):
		vorher = je.get(l)
		doc = frappe.new_doc("Lieferantenanfrage")
		doc.update({
			"lieferant": l, "angebot": erste.angebot, "art": erste.art, "status": "Gesendet", "notiz": (notiz or "").strip(),
			"vorgang": neuer_vorgang, "ursprung": wurzel, "fassung": nr, "vorgaenger": vorher.name if vorher else "",
			"aenderungsgrund": (grund or "").strip()[:140],
		})
		for z in zeilen:
			doc.append("positionen", dict(z))
		_einfuegen(doc, neuer_vorgang, i)
		neu.append(doc)
	for d in alte:
		nachfolger = next((n for n in neu if n.vorgaenger == d.name), None)
		d.db_set({"status": "Ersetzt", "ersetzt_durch": nachfolger.name if nachfolger else neuer_vorgang})
	return {"neu": [anfrage_ui(d) for d in neu], "ersetzt": [anfrage_ui(frappe.get_doc("Lieferantenanfrage", d.name)) for d in alte]}


@frappe.whitelist(methods=["POST"])
def lieferant_dazu(vorgang, lieferant):
	"""Ein Angebot kommt später (oder ohne Anfrage aus CNC One) dazu: der Lieferant bekommt im selben Vorgang eine
	Anfrage mit denselben Positionen, damit sein Angebot im Vergleich neben den anderen steht. Es wird nichts verschickt.
	Steht der Lieferant schon im Vorgang, kommt seine Anfrage zurück."""
	nur_cnc()
	docs = vorgang_docs(vorgang)
	erste = docs[0]
	erste.check_permission("write")
	if erste.ersetzt_durch:
		frappe.throw(_("Diese Anfrage ist durch {0} ersetzt. Bitte das Angebot dort hinzufügen.").format(erste.ersetzt_durch))
	if not frappe.db.exists("Lieferant", lieferant):
		frappe.throw(_("Den Lieferanten {0} gibt es nicht.").format(lieferant))
	vorhanden = next((d for d in docs if d.lieferant == lieferant), None)
	if vorhanden:
		return anfrage_ui(vorhanden)
	doc = frappe.new_doc("Lieferantenanfrage")
	doc.update({
		"lieferant": lieferant, "angebot": erste.angebot, "art": erste.art, "status": "Gesendet",
		"notiz": "Angebot nachträglich zum Vergleich hinzugefügt (ohne Anfrage-Mail)",
		"vorgang": erste.vorgang or erste.name, "ursprung": erste.ursprung, "fassung": erste.fassung,
	})
	weg = {"name", "parent", "parenttype", "parentfield", "idx", "doctype", "owner", "creation", "modified", "modified_by", "docstatus"}
	for p in erste.positionen:
		doc.append("positionen", {k: v for k, v in p.as_dict().items() if k not in weg})
	_einfuegen(doc, erste.vorgang or erste.name, len(docs) + 1)
	return anfrage_ui(doc)


def vorgang_stamm(nummer):
	"""Nummer ohne Fassung: LA-2026-0001-2 → LA-2026-0001."""
	return re.sub(r"^(LA-\d{4}-\d+)-\d{1,2}$", r"\1", nummer or "")


def _geladen(id):
	doc = frappe.get_doc("Lieferantenanfrage", id)
	doc.check_permission("write")
	return doc


@frappe.whitelist(methods=["POST"])
def antwort_erfassen(id, antwort):
	"""Erfasst das Angebot des Lieferanten: Nummer, Gültigkeit und Preise je Position und Menge."""
	nur_cnc()
	if isinstance(antwort, str):
		antwort = frappe.parse_json(antwort)
	preise = [z for z in (antwort.get("preise") or [])]
	if not any((z.get("proStk") or 0) > 0 or (z.get("einmalig") or 0) > 0 for z in preise):
		frappe.throw(_("Bitte mindestens einen Preis eintragen."))
	doc = _geladen(id)
	doc.lieferantenangebot_nr = (antwort.get("angebotsnr") or "").strip()
	doc.gueltig_bis = antwort.get("gueltigBis") or None
	doc.lieferzeit = (antwort.get("lieferzeit") or "").strip()[:140]
	doc.nebenkosten = max(float(antwort.get("nebenkosten") or 0), 0)
	doc.nebenkosten_text = (antwort.get("nebenkostenText") or "").strip()[:1000]
	# eingelesen aus einem PDF: Datei und erkannte Positionen (mit Zuordnung) bleiben zum Nachvollziehen
	if "pdf" in antwort:
		doc.angebot_pdf = (antwort.get("pdf") or "").strip()[:500]
	if "daten" in antwort:
		doc.angebot_daten = json.dumps(antwort["daten"], ensure_ascii=False) if antwort.get("daten") else None
	doc.neue_antwort = 0
	doc.set("preise", [])
	for z in preise:
		doc.append("preise", {
			"position_key": z.get("posKey"), "menge": int(z.get("menge") or 0),
			"pro_stk": z.get("proStk") or 0, "einmalig": z.get("einmalig") or 0,
		})
	if doc.status != "Ersetzt":
		doc.status = "Angebot erhalten"
	doc.save()
	return anfrage_ui(doc)


@frappe.whitelist(methods=["POST"])
def angebotsvorlage(lieferant):
	"""Angelernte Vorlage des Lieferanten für seine Angebots-PDFs: { spalten: { kopftext: rolle }, preisJe }."""
	nur_cnc()
	return als_json(frappe.db.get_value("Lieferant", lieferant, "angebot_vorlage")) or {}


@frappe.whitelist(methods=["POST"])
def angebotsvorlage_lernen(lieferant, vorlage):
	"""Merkt sich Spalten und Preiseinheit für die nächsten Angebote dieses Lieferanten (leer = vergessen)."""
	nur_cnc()
	if isinstance(vorlage, str):
		vorlage = frappe.parse_json(vorlage)
	doc = frappe.get_doc("Lieferant", lieferant)
	doc.check_permission("write")
	v = {"spalten": {str(k)[:80]: str(r or "")[:20] for k, r in ((vorlage or {}).get("spalten") or {}).items()}, "preisJe": str((vorlage or {}).get("preisJe") or "")[:5]}
	doc.db_set("angebot_vorlage", json.dumps(v, ensure_ascii=False) if v["spalten"] or v["preisJe"] else None, update_modified=False)
	return v


@frappe.whitelist(methods=["POST"])
def mail_uebernehmen(mail, id):
	"""Eine Mail aus dem Posteingang (Antwort des Lieferanten ohne Anfragenummer) gehört zu dieser Lieferantenanfrage:
	Nachrichten und Anhänge wandern dorthin, die Mail verschwindet aus dem Posteingang."""
	nur_cnc()
	doc = _geladen(id)
	m = frappe.get_doc("Mail Anfrage", mail)
	m.check_permission("write")
	if m.angebot or frappe.get_all("Eingangsrechnung", filters={"mail": m.name}, limit=1):
		frappe.throw(_("Diese Mail ist schon weiterverarbeitet."))
	for n in sorted(m.nachrichten, key=lambda x: x.idx):
		zeile = {f: n.get(f) for f in ("richtung", "datum", "von_email", "von_name", "an", "cc", "betreff", "message_id", "in_reply_to", "referenzen", "text", "html", "anhaenge", "hinweis")}
		n.message_id = None  # die Kennung gehört jetzt zur Lieferantenanfrage (Mail wird nicht erneut geholt)
		n.db_update()
		doc.append("nachrichten", zeile)
	for f in frappe.get_all("File", filters={"attached_to_doctype": "Mail Anfrage", "attached_to_name": m.name}, pluck="name"):
		frappe.db.set_value("File", f, {"attached_to_doctype": "Lieferantenanfrage", "attached_to_name": doc.name}, update_modified=False)
	doc.neue_antwort = 1
	doc.save()
	frappe.delete_doc("Mail Anfrage", m.name, ignore_permissions=True)
	return anfrage_ui(doc)


@frappe.whitelist(methods=["POST"])
def absagen(id):
	nur_cnc()
	doc = _geladen(id)
	if doc.status != "Gesendet":
		frappe.throw(_("Nur eine gesendete Anfrage lässt sich als abgesagt markieren."))
	doc.status = "Abgesagt"
	doc.save()
	return anfrage_ui(doc)


@frappe.whitelist(methods=["POST"])
def gelesen(id):
	"""Neue Antwort gesehen."""
	nur_cnc()
	doc = _geladen(id)
	if doc.neue_antwort:
		doc.db_set("neue_antwort", 0, update_modified=False)
	return anfrage_ui(doc)


def _mit_preis(d):
	"""Positionen, für die der Lieferant einen Preis genannt hat."""
	return [k for k in dict.fromkeys(z.position_key for z in d.preise if (z.pro_stk or 0) > 0 or (z.einmalig or 0) > 0)]


def _zuschlag_fuer(d):
	"""Wofür der Zuschlag gilt: Positionen (posKey) und gewählte Alternativen (Index im eingelesenen Angebot).
	Ohne Auswahl (ältere Zuschläge) gelten alle Positionen mit Preis."""
	if not d.zuschlag:
		return {"zuschlagPositionen": [], "zuschlagAlternativen": []}
	w = als_json(d.zuschlag_positionen) if d.zuschlag_positionen else None
	if not isinstance(w, dict):
		return {"zuschlagPositionen": _mit_preis(d), "zuschlagAlternativen": []}
	return {"zuschlagPositionen": list(w.get("positionen") or []), "zuschlagAlternativen": list(w.get("alternativen") or [])}


@frappe.whitelist(methods=["POST"])
def zuschlag(id, an=1, positionen=None, alternativen=None):
	"""Zuschlag erteilen (für alle oder ausgewählte Positionen, auch Alternativen) oder zurücknehmen; Grundlage für die
	Bestellung. Eine Position geht nur an einen Lieferanten: bei den anderen Anfragen des Vorgangs fällt sie heraus,
	bleibt dort nichts übrig, ist deren Zuschlag weg. Liefert die Anfrage, unter „geaenderte“ die anderen geänderten."""
	nur_cnc()
	doc = _geladen(id)
	geaenderte = []
	if not frappe.utils.cint(an):
		doc.zuschlag = 0
		doc.zuschlag_positionen = None
		doc.save()
	else:
		pos = als_json(positionen) if isinstance(positionen, str) else positionen
		alt = als_json(alternativen) if isinstance(alternativen, str) else alternativen
		pos = list(dict.fromkeys(pos)) if pos is not None else _mit_preis(doc)
		alt = [int(i) for i in (alt or [])]
		if not pos and not alt:
			frappe.throw(_("Bitte mindestens eine Position für den Zuschlag wählen."))
		gueltig = {p.position_key for p in doc.positionen}
		if any(k not in gueltig for k in pos):
			frappe.throw(_("Die Position gibt es in dieser Anfrage nicht."))
		doc.zuschlag = 1
		doc.zuschlag_positionen = frappe.as_json({"positionen": pos, "alternativen": alt})
		doc.save()
		for andere in vorgang_docs(doc.vorgang or doc.name):
			if andere.name == doc.name or not andere.zuschlag:
				continue
			bisher = _zuschlag_fuer(andere)
			rest = [k for k in bisher["zuschlagPositionen"] if k not in pos]
			if rest == bisher["zuschlagPositionen"]:
				continue
			if rest or bisher["zuschlagAlternativen"]:
				andere.zuschlag_positionen = frappe.as_json({"positionen": rest, "alternativen": bisher["zuschlagAlternativen"]})
			else:
				andere.zuschlag = 0
				andere.zuschlag_positionen = None
			andere.save()
			geaenderte.append(anfrage_ui(andere))
	return {**anfrage_ui(doc), "geaenderte": geaenderte}


# ----------------------------------------------------------------- per Mail: eine Mail je Vorgang, Lieferanten in BCC
def vorgang_docs(vorgang):
	namen = frappe.get_all("Lieferantenanfrage", filters={"vorgang": vorgang}, pluck="name", order_by="name asc")
	if not namen and frappe.db.exists("Lieferantenanfrage", vorgang):
		namen = [vorgang]
	if not namen:
		frappe.throw(_("Die Anfrage {0} gibt es nicht.").format(vorgang))
	return [frappe.get_doc("Lieferantenanfrage", n) for n in namen]


def _mengen_text(p):
	einheit = p.einheit or "Stk"
	return " / ".join(f"{m} {einheit}" for m in (als_json(p.mengen) if p.mengen else []))


def _flach(s):
	return re.sub(r"[\s·×*]+", "", (s or "").lower())


def _doppelt(bezeichnung, werkstoff, abmessung):
	"""Steht in der Bezeichnung nichts, was Werkstoff und Abmessung nicht schon sagen? (z. B. die aus dem Rohmaterial
	erzeugte „EN AW-6082 · Flach 20 × 10 · gezogen h11“) Dann bleibt die Spalte Bezeichnung für diese Zeile leer."""
	rest = _flach(werkstoff) + "|" + _flach(abmessung)
	teile = [x for x in (_flach(t) for t in re.split(r"\s+·\s+", bezeichnung or "")) if x]
	return bool(teile) and bool(werkstoff or abmessung) and all(t in rest for t in teile)


# Alle möglichen Spalten der Tabelle: (Schlüssel, Standard-Überschrift, Erklärung). Welche davon in welcher Reihenfolge
# und mit welcher Überschrift erscheinen, stellt der Benutzer je Anfrage-Art ein (Mail Einstellungen, Feld anfrage_tabelle).
SPALTEN = (
	("pos", "Pos", "laufende Nummer"),
	("leistung", "Leistung", "Arbeitsgang bei Fremdvergabe, z. B. Hartcoatieren: schwarz"),
	("was", "Bezeichnung", "Bezeichnung des Bauteils oder Materials (entfällt, wenn sie nur Werkstoff und Abmessung wiederholt)"),
	("teilenummer", "Teilenummer", "Teilenummer des Kunden"),
	("zeichnung", "Zeichnung", "Zeichnungsnummer mit Revision"),
	("werkstoff", "Werkstoff", "nur der Werkstoff, z. B. EN AW-7075"),
	("rohmaterial", "Rohmaterial", "Werkstoff mit Rohteil-Form und -Maß, z. B. EN AW-7075 · Platte 50 mm"),
	("masse", "Abmessung", "Abmessung bei Material-Anfragen"),
	("anforderungen", "Anforderungen", "Zeugnis, Prüfungen"),
	("bemerkung", "Bemerkung", "Bemerkung zur Position"),
	("menge", "Menge", "Mengen mit Einheit"),
	("termin", "Liefertermin", "gewünschter Liefertermin"),
)
SPALTEN_AUS = ("rohmaterial",)  # stehen anfangs nicht in der Tabelle


def layout_standard():
	return {"spalten": [{"k": k, "t": t, "an": k not in SPALTEN_AUS} for k, t, _e in SPALTEN], "leereAusblenden": True}


def _layout_bereinigt(l):
	"""Eingabe prüfen: nur bekannte Spalten, jede einmal; fehlende (z. B. später neu dazugekommene) hinten an, aus."""
	bekannt = {k: t for k, t, _e in SPALTEN}
	spalten, gesehen = [], set()
	for s in (l or {}).get("spalten") or []:
		k = str((s or {}).get("k") or "")
		if k in bekannt and k not in gesehen:
			gesehen.add(k)
			spalten.append({"k": k, "t": str(s.get("t") or "").strip()[:40] or bekannt[k], "an": bool(s.get("an"))})
	spalten += [{"k": k, "t": t, "an": False} for k, t, _e in SPALTEN if k not in gesehen]
	return {"spalten": spalten, "leereAusblenden": bool((l or {}).get("leereAusblenden", True))}


def layouts():
	"""Eingestellte Tabellen je Anfrage-Art; nicht eingestellte Arten bekommen den Standard."""
	try:
		roh = frappe.db.get_single_value("Mail Einstellungen", "anfrage_tabelle")
		gespeichert = json.loads(roh) if roh else {}
	except Exception:
		gespeichert = {}
	return {a: _layout_bereinigt(gespeichert[a]) if isinstance(gespeichert.get(a), dict) else layout_standard() for a in ARTEN}


@frappe.whitelist(methods=["POST"])
def tabelle_layout():
	"""Spalten-Katalog und die eingestellten Tabellen je Art, für „Tabelle anpassen“."""
	nur_cnc()
	return {"katalog": [{"k": k, "t": t, "erklaerung": e} for k, t, e in SPALTEN], "arten": list(ARTEN), "layouts": layouts()}


@frappe.whitelist(methods=["POST"])
def tabelle_layout_speichern(art, layout=None):
	"""Tabelle einer Anfrage-Art speichern; layout leer = zurück zum Standard."""
	nur_cnc()
	if art not in ARTEN:
		frappe.throw(_("Unbekannte Art {0}.").format(art))
	if isinstance(layout, str):
		layout = frappe.parse_json(layout)
	alle = {a: l for a, l in layouts().items()}
	alle[art] = _layout_bereinigt(layout) if layout else layout_standard()
	if not any(s["an"] for s in alle[art]["spalten"]):
		frappe.throw(_("Mindestens eine Spalte muss in der Tabelle stehen."))
	frappe.db.set_single_value("Mail Einstellungen", "anfrage_tabelle", json.dumps(alle, ensure_ascii=False))
	return tabelle_layout()


def tabelle(doc, art=None):
	"""Die Positionen der Anfrage als Tabelle {kopf, zeilen}, so wie für die Art eingestellt (Spalten, Reihenfolge,
	Überschriften); leere Spalten fallen auf Wunsch weg, die Bezeichnung entfällt, wenn sie nur Werkstoff und Abmessung wiederholt."""
	from frappe.utils import formatdate

	reihen = []
	for i, p in enumerate(doc.positionen, 1):
		werkstoff, abmessung = p.material or "", p.abmessung or ""
		was = "" if _doppelt(p.bezeichnung, werkstoff, abmessung) else (p.bezeichnung or "")
		rev = getattr(p, "revision", "") or ""
		termin = getattr(p, "liefertermin", None)
		reihen.append({
			"pos": str(i), "leistung": p.ag_name or "", "was": was.strip(), "teilenummer": p.teilenummer or "",
			"zeichnung": (p.zeichnungsnr or "") + (f" Rev. {rev}" if p.zeichnungsnr and rev else ""),
			"werkstoff": re.split(r"\s+·\s+", werkstoff, maxsplit=1)[0].strip(), "rohmaterial": werkstoff, "masse": abmessung,
			"anforderungen": getattr(p, "anforderungen", "") or "", "bemerkung": getattr(p, "bemerkung", "") or "",
			"menge": _mengen_text(p), "termin": formatdate(termin, "dd.MM.yyyy") if termin else "",
		})
	art = art or doc.get("art") or ""
	l = layouts().get(art) or layout_standard()
	spalten = [(s["k"], s["t"]) for s in l["spalten"] if s["an"] and (not l["leereAusblenden"] or s["k"] in ("pos", "menge") or any(r[s["k"]] for r in reihen))]
	return {"kopf": [t for _k, t in spalten], "zeilen": [[r[k] for k, _t in spalten] for r in reihen]}


def tabelle_text(tab):
	kopf, zeilen = tab["kopf"], tab["zeilen"]
	breiten = [max(len(kopf[i]), *(len(z[i]) for z in zeilen)) for i in range(len(kopf))]
	fmt = lambda z: "  ".join(str(w).ljust(breiten[i]) for i, w in enumerate(z)).rstrip()
	return "\n".join([fmt(kopf), "  ".join("-" * b for b in breiten), *(fmt(z) for z in zeilen)])


def tabelle_html(tab):
	from frappe.utils import escape_html

	zeilen = tab["zeilen"]
	th = "".join(f'<th style="text-align:left;padding:6px 10px;border-bottom:2px solid #333;font-size:13px">{escape_html(k)}</th>' for k in tab["kopf"])
	tr = "".join(
		"<tr>" + "".join(f'<td style="padding:6px 10px;border-bottom:1px solid #ddd;font-size:13px;vertical-align:top">{escape_html(w)}</td>' for w in z) + "</tr>"
		for z in zeilen
	)
	return f'<table style="border-collapse:collapse;margin:4px 0 14px;font-family:Arial,Helvetica,sans-serif;color:#1c1c1c"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


ANFRAGE_VORLAGE = (
	"Sehr geehrte Damen und Herren,\n\n{aenderung}bitte senden Sie uns ein Angebot für {was}:\n\n{{tabelle}}\n\n{hinweis}"
	"Bitte nennen Sie in Ihrem Angebot unsere Anfragenummer {nummer} und Ihre Lieferzeit.{anhang}\n\nMit freundlichen Grüßen\n{absender}"
)


def _was(art):
	return "folgendes Material" if art == "Material" else "folgende Leistungen" if art == "Fremdvergabe" else "folgende Positionen"


def vorschlag_text(art, notiz, nummer, mit_bauteil=False, vorige=""):
	"""Text der Anfrage-Mail mit dem Platzhalter {tabelle}; bei einer geänderten Fassung mit Hinweis auf die vorige."""
	from cnc_one.api.firma import firma_ui
	from cnc_one.logic import mail

	s = mail.einstellungen()
	return ANFRAGE_VORLAGE.format(
		was=_was(art), nummer=nummer, absender=absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[0],
		hinweis=f"Hinweis: {notiz}\n\n" if notiz else "",
		anhang=" Zeichnungen finden Sie im Anhang." if mit_bauteil else "",
		aenderung=f"unsere Anfrage {vorige} hat sich geändert. Diese Anfrage ersetzt sie; " if vorige else "",
	)


def empfaenger(lieferant):
	"""Adressen für Anfragen an einen Lieferanten: die Ansprechpartner mit „Bekommt Anfragen“, sonst seine E-Mail."""
	kontakte = frappe.get_all("Lieferant Kontakt", filters={"parenttype": "Lieferant", "parent": lieferant, "anfragen": 1, "email": ["is", "set"]}, pluck="email", order_by="idx asc")
	return [a for a in kontakte if "@" in a] or [a for a in [frappe.db.get_value("Lieferant", lieferant, "email") or ""] if "@" in a]


def zeichnungen_der_anfrage(doc):
	"""Die Zeichnungen (PDF) der Bauteile einer Anfrage: [{ bauteil, teilenummer, name, revision, kunde, url, dateiname }]."""
	from cnc_one.api.bauteil import dateien_fuer

	out, gesehen = [], set()
	for p in doc.positionen:
		if not p.bauteil:
			continue
		d = dateien_fuer(p.bauteil, getattr(p, "revision", "") or "")
		url = d["zeichnung"]
		if not url or url in gesehen or not url.lower().endswith(".pdf"):
			continue
		gesehen.add(url)
		out.append({
			"bauteil": p.bauteil, "teilenummer": p.teilenummer or "", "name": p.bezeichnung or "", "revision": d["revision"] or "",
			"kunde": frappe.db.get_value("Bauteil", p.bauteil, "kunde") or "", "url": url,
			"dateiname": frappe.db.get_value("File", {"file_url": url}, "file_name") or url.rsplit("/", 1)[-1],
		})
	return out


def _anhaenge(docs, zeichnungen=True, modelle=False):
	"""Anhänge für Partner: [(Dateiname, Inhalt)], ohne doppelte. Zeichnungen gehen NIE im Original hinaus, nur als
	geschwärzte und von einem Menschen freigegebene Fassung (api/schwaerzen.py); fehlt sie, wird nicht gesendet."""
	from cnc_one.api import schwaerzen
	from cnc_one.api.bauteil import dateien_fuer

	out = []
	if zeichnungen:
		fehlen = []
		for z in zeichnungen_der_anfrage(docs[0]):
			datei = schwaerzen.freigegebene_datei(z["url"])
			if datei:
				out.append(datei)
			else:
				fehlen.append(z["teilenummer"] or z["dateiname"])
		if fehlen:
			frappe.throw(_("Diese Zeichnungen sind noch nicht geschwärzt und geprüft: {0}. Bitte im Sendedialog prüfen und freigeben (oder ohne Zeichnungen senden).").format(", ".join(fehlen)))
	if modelle:
		urls = []
		for p in docs[0].positionen:
			if p.bauteil:
				d = dateien_fuer(p.bauteil)
				if d["stepDatei"]:
					urls.append(d["stepDatei"])
		for url in dict.fromkeys(urls):
			name = frappe.db.get_value("File", {"file_url": url}, "name")
			if name:
				f = frappe.get_doc("File", name)
				# roh lesen: STEP ist Text, get_content() gäbe dann str statt bytes
				with open(f.get_full_path(), "rb") as fh:
					out.append((f.file_name, fh.read()))
	return out


@frappe.whitelist(methods=["POST"])
def mail_vorschlag(vorgang):
	"""Vorschlag für die Anfrage-Mail eines Vorgangs: an uns selbst, die Lieferanten in BCC (sie sehen sich nicht
	gegenseitig). Der Text ist frei änderbar; {tabelle} steht für die Tabelle der Positionen."""
	nur_cnc()
	from cnc_one.api.firma import firma_ui
	from cnc_one.logic import mail

	docs = vorgang_docs(vorgang)
	s = mail.einstellungen()
	erste = docs[0]
	mit_bauteil = any(p.bauteil for p in erste.positionen)
	vorige = ""
	if erste.fassung and erste.vorgaenger:
		vorige = frappe.db.get_value("Lieferantenanfrage", erste.vorgaenger, "vorgang") or erste.vorgaenger
	text = vorschlag_text(erste.art, erste.notiz, vorgang, mit_bauteil, vorige)
	titel = erste.positionen[0].bezeichnung if len(erste.positionen) == 1 else f"{len(erste.positionen)} Positionen"
	adressen = [(d.lieferant, empfaenger(d.lieferant)) for d in docs]
	bereit = bool(s.smtp_server and s.benutzer and s.get_password("passwort", raise_exception=False))
	return {
		"an": s.benutzer or "", "cc": "", "bcc": ", ".join(x for _l, a in adressen for x in a),
		"ohneAdresse": [l for l, a in adressen if not a],
		"betreff": f"Anfrage {vorgang}: {titel}", "text": text, "art": erste.art or "",
		"tabelle": tabelle(erste),
		"zeichnungen": mit_bauteil, "bereit": bereit, "absender": s.benutzer or "",
		"zeichnungenListe": zeichnungen_der_anfrage(erste),
		"positionen": [{"key": p.position_key, "text": " · ".join(x for x in (p.ag_name, p.bezeichnung, p.teilenummer) if x) or p.material or "", "liefertermin": datum(p.liefertermin) if p.liefertermin else ""} for p in erste.positionen],
		"versendetAm": iso(erste.versendet_am) if erste.versendet_am else "",
	}


def _absaetze(text):
	from frappe.utils import escape_html
	import re

	return "".join(
		'<p style="margin:0 0 12px">' + escape_html(a.strip("\n")).replace("\n", "<br>") + "</p>"
		for a in re.split(r"\n\s*\n", (text or "").strip()) if a.strip()
	)


def mail_inhalt(text, zeilen):
	"""Unser Text als HTML-Block; an der Stelle {tabelle} steht die Tabelle der Positionen."""
	teile = (text or "").split("{tabelle}")
	inhalt = tabelle_html(zeilen).join(_absaetze(t) for t in teile)
	return f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;color:#1c1c1c">{inhalt}</div>'


def mail_html(text, zeilen):
	return f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>{mail_inhalt(text, zeilen)}</body></html>'


@frappe.whitelist(methods=["POST"])
def mail_ansehen(vorgang, text=""):
	"""Die Mail genau so, wie sie verschickt wird (HTML mit Tabelle), für die Vorschau beim Schreiben."""
	nur_cnc()
	docs = vorgang_docs(vorgang)
	docs[0].check_permission("read")
	return {"html": mail_inhalt(text, tabelle(docs[0]))}


@frappe.whitelist(methods=["POST"])
def mail_muster(art="", notiz="", positionen=None, vorgang=""):
	"""Vorschau der Anfrage-Mail, bevor die Anfrage angelegt ist (oder beim Ändern): Betreff und HTML wie beim Senden."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = frappe.parse_json(positionen)
	art = art if art in ARTEN else "Material"
	nummer = f"{vorgang_stamm(vorgang)}-n" if vorgang else f"LA-{frappe.utils.nowdate()[:4]}-NNNN"
	doc = frappe._dict(art=art, positionen=[
		frappe._dict(
			bezeichnung=(p.get("teil") or {}).get("name") or "", teilenummer=(p.get("teil") or {}).get("teilenummer") or "",
			zeichnungsnr=(p.get("teil") or {}).get("zeichnungsnr") or "", material=(p.get("teil") or {}).get("material") or "",
			ag_name=p.get("agName") or "", abmessung=p.get("abmessung") or "", anforderungen=(p.get("anforderungen") or "").strip(), einheit=p.get("einheit") or "Stk",
			bemerkung=(p.get("bemerkung") or "").strip(),
			liefertermin=_termin(p.get("liefertermin")),
			mengen=json.dumps(_mengen(p.get("mengen"))),
		)
		for p in positionen or []
	])
	text = vorschlag_text(art, (notiz or "").strip(), nummer, vorige=vorgang)
	titel = doc.positionen[0].bezeichnung if len(doc.positionen) == 1 else f"{len(doc.positionen)} Positionen"
	return {"betreff": f"Anfrage {nummer}: {titel}", "html": mail_inhalt(text, tabelle(doc))}


@frappe.whitelist(methods=["POST"])
def mail_senden(vorgang, an="", cc="", bcc="", betreff="", text="", zeichnungen=1, modelle=0):
	"""Schickt die Anfrage als eine Mail: An/CC wie eingetragen, die Lieferanten in BCC. Text und HTML (mit Tabelle),
	auf Wunsch mit Zeichnungen und 3D-Modellen. Danach: Kopie in „Gesendet“ und die Mail im Verlauf jeder Anfrage."""
	nur_cnc()
	from email.message import EmailMessage
	from email.utils import formataddr, formatdate, getaddresses, make_msgid

	from frappe.utils import now_datetime, validate_email_address

	from cnc_one.api.firma import firma_ui
	from cnc_one.logic import mail

	docs = vorgang_docs(vorgang)
	for d in docs:
		d.check_permission("write")
	liste = lambda w: [a.lower() for _n, a in getaddresses([w or ""]) if "@" in a]
	an_l, cc_l, bcc_l = liste(an), liste(cc), liste(bcc)
	if not (an_l or cc_l or bcc_l):
		frappe.throw(_("Bitte mindestens einen Empfänger eintragen."))
	for x in an_l + cc_l + bcc_l:
		validate_email_address(x, throw=True)
	if not (betreff or "").strip():
		frappe.throw(_("Bitte einen Betreff eintragen."))

	s = mail.einstellungen()
	zeilen = tabelle(docs[0])
	msg = EmailMessage()
	msg["From"] = formataddr((absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1], s.benutzer or ""))
	if an_l:
		msg["To"] = ", ".join(an_l)
	if cc_l:
		msg["Cc"] = ", ".join(cc_l)
	msg["Subject"] = betreff.strip()
	msg["Date"] = formatdate(localtime=True)
	msg["Message-ID"] = make_msgid(domain=(s.benutzer or "cnc-one.local").rsplit("@", 1)[-1])
	klartext = (text or "").replace("{tabelle}", tabelle_text(zeilen))
	msg.set_content(klartext)
	msg.add_alternative(mail_html(text, zeilen), subtype="html")
	anhaenge = _anhaenge(docs, frappe.utils.cint(zeichnungen), frappe.utils.cint(modelle))
	for name, inhalt in anhaenge:
		haupt, _s, unter = (mimetypes.guess_type(name)[0] or "application/octet-stream").partition("/")
		if isinstance(inhalt, str):  # Text-Dateien (z. B. STEP) als Bytes anhängen, sonst lehnt EmailMessage maintype ab
			inhalt = inhalt.encode("utf-8")
		msg.add_attachment(inhalt, maintype=haupt, subtype=unter, filename=name)

	# BCC steht nicht in den Kopfzeilen, nur in der Empfängerliste des Servers
	mail.smtp_senden(s, msg, list(dict.fromkeys(an_l + cc_l + bcc_l)), ("Lieferantenanfrage", ", ".join(d.name for d in docs)))
	hinweis = mail.gesendet_ablegen(s, msg)
	jetzt = now_datetime()
	for d in docs:
		d.append("nachrichten", {
			"richtung": "Ausgang", "datum": jetzt, "von_email": (s.benutzer or "").lower(), "von_name": absender_fuer(firma_ui().get("firmenname", ""), s.absender_name)[1],
			"an": msg["To"] or "", "cc": ", ".join(x for x in [msg["Cc"] or "", ("BCC: " + ", ".join(bcc_l)) if bcc_l else ""] if x),
			"betreff": msg["Subject"], "message_id": msg["Message-ID"], "text": klartext, "html": mail_html(text, zeilen),
			"anhaenge": json.dumps([{"name": n, "groesse": len(x)} for n, x in anhaenge], ensure_ascii=False),
		})
		d.versendet_am = jetzt
		d.save()
	return {"anfragen": [anfrage_ui(d) for d in docs], "hinweis": hinweis}


# ----------------------------------------------------------------- Vorlagen: Lieferanten je Werkstoff/Leistung
def vorlage_ui(d):
	return {
		"id": d.name, "name": d.bezeichnung, "stichwoerter": d.stichwoerter or "", "isoGruppe": d.iso_gruppe or "", "art": d.art or "",
		"lieferanten": als_json(d.lieferanten) if d.lieferanten else [], "hinweis": d.hinweis or "", "aktiv": bool(d.aktiv),
	}


def vorlage_setzen(doc, d):
	if doc.is_new():
		doc.bezeichnung = (d.get("name") or "").strip()
	doc.stichwoerter = ", ".join(w.strip() for w in (d.get("stichwoerter") or "").replace("\n", ",").split(",") if w.strip())
	doc.iso_gruppe = d.get("isoGruppe") if d.get("isoGruppe") in ("P", "M", "K", "N", "S", "H", "O") else ""
	doc.art = d.get("art") if d.get("art") in ARTEN else ""
	lieferanten = [l for l in (d.get("lieferanten") or []) if frappe.db.exists("Lieferant", l)]
	doc.lieferanten = json.dumps(lieferanten, ensure_ascii=False)
	doc.hinweis = (d.get("hinweis") or "").strip()
	doc.aktiv = 1 if d.get("aktiv", True) else 0

