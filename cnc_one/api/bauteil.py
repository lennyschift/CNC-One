"""Bauteile (Stammdaten) und ihr Arbeitsplan."""

import json
import re

import frappe
from frappe import _
from frappe.utils import now_datetime

from cnc_one.api.stamm import arbeitsgang_ui, arbeitsgang_zeile, nur_cnc
from cnc_one.logic.daten import als_json


def bauteil_ui(d):
	return {
		"id": d.name,
		"erstellt": str(d.creation or "")[:19],  # seit wann das Bauteil im System ist
		"kundeId": d.kunde,
		"teilenummer": d.teilenummer,
		"name": d.bezeichnung or "",
		"zeichnungsnr": d.zeichnungsnr or "",
		"revision": d.revision or "",
		"material": d.material or "",
		"spezifikation": d.get("spezifikation") or "",
		"notizIntern": d.notiz_intern or "",
		"frueherGefertigt": bool(d.frueher_gefertigt),
		"frueherNotiz": d.frueher_notiz or "",
		"arbeitsgaenge": [arbeitsgang_ui(r) for r in d.arbeitsplan],
		"seriennummern": bool(d.seriennummern),
		"serienStellen": d.serien_stellen or 4,
		"letzteSeriennummer": d.letzte_seriennummer or 0,
		"vorschaubild": d.vorschaubild or "",
		"stepDatei": d.step_datei or "",
		"zeichnung": d.zeichnung or "",
		"revisionen": revisionen_ui(d),
		"teilefamilie": d.get("teilefamilie") or "",
		"variante": d.get("variante") or "",
		"hatGeometrie": bool(d.get("fingerabdruck")),
		"fertigungshinweis": d.get("fertigungshinweis") or "",
		"rohVerbrauch": als_json(d.get("roh_verbrauch")) if d.get("roh_verbrauch") else None,
	}


def revisionen_ui(d):
	"""Revisionen mit ihren Dateien, neueste zuerst. Ältere Fassungen derselben Revision sind gekennzeichnet."""
	gesehen = set()
	out = []
	for z in reversed(d.get("revisionen") or []):
		schluessel = _rev(z.revision)
		out.append({
			"revision": z.revision or "", "zeichnung": z.zeichnung or "", "stepDatei": z.step_datei or "",
			"vorschaubild": z.vorschaubild or "", "angebot": z.angebot or "", "datum": str(z.datum or ""),
			"aktuell": schluessel == _rev(d.revision) and schluessel not in gesehen, "aeltereFassung": schluessel in gesehen,
			"id": z.name or "", "vonHand": bool(z.von_hand), "gefertigt": bool(z.gefertigt), "notiz": z.notiz or "",
		})
		gesehen.add(schluessel)
	return out


def vorschau(name):
	"""Vorschaubild eines Bauteils (url) oder leer."""
	return (frappe.db.get_value("Bauteil", name, "vorschaubild") or "") if name else ""


def bild_aus_angebot(angebot, position_key):
	"""Vorschaubild, das die Workbench an einer Angebotsposition abgelegt hat. Rückfall für Positionen ohne Bauteil
	(ohne Teilenummer entsteht kein Bauteil, das Bild aus dem 3D-Modell gibt es trotzdem)."""
	if not (angebot and position_key):
		return ""
	k = frappe.db.get_value("Angebotsposition", {"parent": angebot, "position_key": position_key}, "kalkulation")
	try:
		return (json.loads(k or "{}") or {}).get("vorschaubild") or ""
	except (TypeError, ValueError):
		return ""


def bild(bauteil, revision="", angebot=None, angebot_position_key=None):
	"""Bild einer Beleg-Position: das Bauteil in dieser Revision, sonst das Bild aus der Angebotsposition."""
	url = dateien_fuer(bauteil, revision)["vorschaubild"] if bauteil else ""
	return url or bild_aus_angebot(angebot, angebot_position_key)


def bild_zur_auftragsposition(auftrag, position_key, bauteil=None):
	"""Bild über die Auftragsposition (Lieferschein, Rechnung, Fertigung): bestellte Revision, sonst das Angebot."""
	pos = None
	if auftrag and position_key:
		pos = frappe.db.get_value("Auftragsposition", {"parent": auftrag, "position_key": position_key}, ["bauteil", "revision", "angebot", "angebot_position_key"], as_dict=True)
	if not pos:
		return vorschau(bauteil)
	return bild(pos.bauteil or bauteil, pos.revision, pos.angebot or frappe.db.get_value("Auftrag", auftrag, "angebot"), pos.angebot_position_key)


def dateien_fuer(name, revision=""):
	"""Zeichnung, Modell und Bild eines Bauteils in einer bestimmten Revision (z. B. der bestellten), sonst der aktuellen.
	Liefert { revision, zeichnung, stepDatei, vorschaubild, aktuelleRevision }."""
	if not name:
		return {"revision": revision or "", "zeichnung": "", "stepDatei": "", "vorschaubild": "", "aktuelleRevision": ""}
	b = frappe.db.get_value("Bauteil", name, ["revision", "zeichnung", "step_datei", "vorschaubild"], as_dict=True) or frappe._dict()
	quelle = b
	if revision and _rev(revision) != _rev(b.revision):
		zeilen = frappe.get_all("Bauteil Revision", filters={"parent": name, "parenttype": "Bauteil"}, fields=["revision", "zeichnung", "step_datei", "vorschaubild"], order_by="idx desc")
		quelle = next((z for z in zeilen if _rev(z.revision) == _rev(revision)), b)
	return {
		"revision": revision or b.revision or "", "zeichnung": quelle.zeichnung or "", "stepDatei": quelle.step_datei or "",
		"vorschaubild": quelle.vorschaubild or b.vorschaubild or "", "aktuelleRevision": b.revision or "",
		"vorher": vorherige_revision(name, revision),
	}


def vorherige_revision(name, revision=""):
	"""Die Revision vor `revision` (sonst vor der aktuellen) mit anderer Zeichnung oder anderem Modell, für den
	Revisionsvergleich: { revision, zeichnung, stepDatei } oder None."""
	if not name:
		return None
	b = frappe.db.get_value("Bauteil", name, ["revision", "zeichnung", "step_datei"], as_dict=True)
	if not b:
		return None
	ziel = _rev(revision or b.revision)
	zeilen = frappe.get_all("Bauteil Revision", filters={"parent": name, "parenttype": "Bauteil"}, fields=["revision", "zeichnung", "step_datei", "von_hand"], order_by="idx desc")
	jetzt = next((z for z in zeilen if _rev(z.revision) == ziel), None) or b
	gefunden = not any(_rev(z.revision) == ziel for z in zeilen)
	for z in zeilen:
		if _rev(z.revision) == ziel:
			gefunden = True
			# gleiche Revision nur, wenn der alte Stand von Hand eingefügt ist (Zeichnung ohne neuen Index geändert)
			if z is jetzt or not z.von_hand:
				continue
		if gefunden and ((z.zeichnung and z.zeichnung != jetzt.zeichnung) or (z.step_datei and z.step_datei != jetzt.step_datei)):
			return {"revision": z.revision or "", "zeichnung": z.zeichnung or "", "stepDatei": z.step_datei or ""}
	return None


def alle_ui():
	namen = frappe.get_list("Bauteil", pluck="name", order_by="creation asc", limit_page_length=0)
	return [bauteil_ui(frappe.get_doc("Bauteil", n)) for n in namen]


def finden(kunde, teilenummer):
	"""Name des Bauteils eines Kunden zu einer Teilenummer, ohne Rücksicht auf Groß- und Kleinschreibung."""
	t = (teilenummer or "").strip().lower()
	if not kunde or not t:
		return None
	r = frappe.db.sql("select name from `tabBauteil` where kunde = %s and lower(teilenummer) = %s", (kunde, t))
	return r[0][0] if r else None


def sicherstellen(kunde, teilenummer, name="", zeichnungsnr="", material=""):
	"""Legt das Bauteil an, wenn es fehlt, und füllt leere Angaben auf. Liefert das Dokument oder None."""
	n = finden(kunde, teilenummer)
	if not kunde or not (teilenummer or "").strip():
		return None
	if n:
		doc = frappe.get_doc("Bauteil", n)
		geaendert = False
		for feld, wert in (("bezeichnung", name), ("zeichnungsnr", zeichnungsnr)):
			if wert and not doc.get(feld):
				doc.set(feld, wert)
				geaendert = True
		if material and not doc.material and frappe.db.exists("Material", material):
			doc.material = material
			geaendert = True
		if geaendert:
			doc.save()
		return doc
	doc = frappe.new_doc("Bauteil")
	doc.kunde = kunde
	doc.teilenummer = teilenummer.strip()
	doc.bezeichnung = name or ""
	doc.zeichnungsnr = zeichnungsnr or ""
	doc.material = material if material and frappe.db.exists("Material", material) else None
	doc.insert()
	return doc


def teil_nachtragen(kunde, teilenummer, angebot=None, angebot_key=None, auftrag=None, position_key=None, name="", zeichnungsnr="", material=""):
	"""Teilenummer nachträglich (früher wurde sie nicht erkannt): Bauteil des Kunden suchen oder anlegen und überall
	eintragen, wo es noch fehlt – Angebotsposition (mit Kalkulation), daraus entstandene Auftragspositionen und deren
	Fertigungsbauteile. Liefert das Bauteil."""
	nr = str(teilenummer or "").strip()[:140]
	if not nr:
		frappe.throw(_("Bitte die Teilenummer angeben."))
	if not kunde:
		frappe.throw(_("Ohne Kunde gibt es kein Bauteil."))
	b = sicherstellen(kunde, nr, name, zeichnungsnr, material)
	positionen = []
	if angebot and angebot_key:
		for z in frappe.get_all("Angebotsposition", filters={"parent": angebot, "parenttype": "Angebot", "position_key": angebot_key}, fields=["name", "bauteil", "teilenummer", "kalkulation"]):
			werte = {} if z.bauteil else {"bauteil": b.name}
			if not (z.teilenummer or "").strip():
				werte["teilenummer"] = nr
				kalk = json.loads(z.kalkulation or "{}")
				if not str(kalk.get("teilenummer") or "").strip():
					werte["kalkulation"] = json.dumps({**kalk, "teilenummer": nr, "nummerQuelle": "Hand"}, ensure_ascii=False)
			if werte:
				frappe.db.set_value("Angebotsposition", z.name, werte, update_modified=False)
		positionen += frappe.get_all("Auftragsposition", filters={"angebot": angebot, "angebot_position_key": angebot_key, "parenttype": "Auftrag"}, fields=["name", "parent", "position_key", "bauteil", "teilenummer"])
	if auftrag and position_key:
		positionen += frappe.get_all("Auftragsposition", filters={"parent": auftrag, "parenttype": "Auftrag", "position_key": position_key}, fields=["name", "parent", "position_key", "bauteil", "teilenummer"])
	for p in {p.name: p for p in positionen}.values():
		if not p.bauteil:
			frappe.db.set_value("Auftragsposition", p.name, {"bauteil": b.name, **({} if (p.teilenummer or "").strip() else {"teilenummer": nr})})
		for f in frappe.get_all("Fertigungsbauteil", filters={"auftrag": p.parent, "auftragsposition_key": p.position_key}, fields=["name", "bauteil", "teilenummer"]):
			if not f.bauteil:
				frappe.db.set_value("Fertigungsbauteil", f.name, {"bauteil": b.name, **({} if (f.teilenummer or "").strip() else {"teilenummer": nr})})
	return b


def _material(name):
	return name if name and frappe.db.exists("Material", name) else None


def spezifikation_von(teil, material):
	"""Werkstoffspezifikation eines Workbench-Teils (steht bei den Anforderungen ans Rohteil), nur wenn sie zum Werkstoff passt."""
	anf = ((teil.get("roh") or {}).get("anforderungen") or {}) if isinstance(teil.get("roh"), dict) else {}
	name = str(anf.get("spezifikation") or "").strip()
	if not name or not material:
		return None
	return name if frappe.db.get_value("Werkstoffspezifikation", name, "material") == material else None


def _angaben_setzen(doc, teil):
	"""Bezeichnung, Zeichnung, Werkstoff und Seriennummern-Kennzeichen aus der Workbench ins Bauteil übernehmen.
	Revision und Dateien kommen über `revision_uebernehmen`, nachdem das Angebot gespeichert ist."""
	doc.bezeichnung = (teil.get("name") or "").strip()
	doc.zeichnungsnr = (teil.get("zeichnungsnr") or "").strip()
	doc.material = _material(teil.get("material"))
	doc.spezifikation = spezifikation_von(teil, doc.material)
	doc.seriennummern = 1 if teil.get("seriennummern") else 0
	notiz_setzen(doc, teil)


def notiz_setzen(doc, teil):
	"""Interne Notiz aus der Workbench am Bauteil ablegen, auch bei Bestandsbauteilen. Eine leere Notiz im Angebot
	löscht die am Bauteil nicht (sie ist dann meist nur nicht geladen); leeren geht in den Stammdaten."""
	geaendert = False
	notiz = (teil.get("notizIntern") or "").strip()
	if notiz and notiz != (doc.notiz_intern or "").strip():
		doc.notiz_intern = notiz
		geaendert = True
	# „schon gefertigt (vor CNC One)“: nur wenn in der Workbench gesetzt oder geändert (sonst steht es nicht im Teil)
	f = teil.get("frueher")
	if isinstance(f, dict):
		gefertigt, text = 1 if f.get("gefertigt") else 0, (f.get("notiz") or "").strip()[:140]
		if (doc.frueher_gefertigt or 0) != gefertigt or (doc.frueher_notiz or "") != text:
			doc.frueher_gefertigt, doc.frueher_notiz = gefertigt, text
			geaendert = True
	return geaendert


GESCHWAERZT = re.compile(r"_M01[0-9a-f]{0,6}\.pdf$", re.I)
DATEIFELDER = ("zeichnung", "step_datei", "vorschaubild")


def dateien_aus_teil(teil):
	"""STEP-Modell, Zeichnung und Vorschaubild eines Workbench-Bauteils (hochgeladene Dateien): { feld: url }.
	Liegen mehrere Zeichnungen oder Modelle vor, gilt die zuletzt hinzugefügte; eine geschwärzte Fassung (…_M01.pdf) nur,
	wenn es kein Original gibt."""
	neueste = {}
	original = False
	for d in teil.get("dateien") or []:
		url = d.get("url") or ""
		if url and d.get("art") in ("STEP", "Zeichnung"):
			if d["art"] == "Zeichnung":
				geschwaerzt = bool(GESCHWAERZT.search(d.get("name") or url))
				if geschwaerzt and original:
					continue
				original = original or not geschwaerzt
			neueste["step_datei" if d["art"] == "STEP" else "zeichnung"] = url
	if teil.get("vorschaubild"):
		neueste["vorschaubild"] = teil["vorschaubild"]
	return neueste


def _rev(wert):
	return (wert or "").strip().lower()


def _an_bauteil_haengen(url, bauteil, feld):
	"""Die Datei gehört ab jetzt zum Bauteil (statt zum Angebot oder zu niemandem). So bleibt sie erhalten, wenn das Angebot
	gelöscht wird, alle mit Leserecht am Bauteil sehen sie, und Frappe legt beim Speichern keine Kopie an."""
	name = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Angebot"}, "name") or frappe.db.get_value(
		"File", {"file_url": url, "attached_to_doctype": ["is", "not set"]}, "name"
	)
	if name:
		frappe.db.set_value("File", name, {"attached_to_doctype": "Bauteil", "attached_to_name": bauteil, "attached_to_field": feld}, update_modified=False)
		return
	# Die Datei hängt schon an einem anderen Bauteil (in der Workbench zusammengeführt): eigener Eintrag auf dieselbe Datei,
	# so bleibt sie erhalten, wenn das andere Bauteil wieder entfällt
	if frappe.db.exists("File", {"file_url": url, "attached_to_doctype": "Bauteil", "attached_to_name": bauteil}):
		return
	andere = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Bauteil"}, "name")
	if andere:
		frappe.get_doc("File", andere).create_attachment_copy("Bauteil", bauteil, feld, ignore_permissions=True)


def revision_verwendet(bauteil, revision, ausser_angebot=None):
	"""Wird diese Revision des Bauteils in Aufträgen, der Fertigung oder (anderen) Angeboten gebraucht?"""
	r = _rev(revision)
	for dt in ("Auftragsposition", "Fertigungsbauteil"):
		if any(_rev(x) == r for x in frappe.get_all(dt, filters={"bauteil": bauteil}, pluck="revision")):
			return True
	return any(p.parent != ausser_angebot and _rev(p.revision) == r for p in frappe.get_all("Angebotsposition", filters={"bauteil": bauteil}, fields=["parent", "revision"]))


def revision_uebernehmen(bauteil, teil, angebot):
	"""Legt Revision und Dateien eines Workbench-Bauteils am Bauteil ab und liefert die Revision der Position.

	- Neue Revision: neue Zeile, sie ist ab jetzt die aktuelle. Ältere Revisionen bleiben mit ihren Dateien erhalten.
	- Bekannte Revision mit anderer Datei: neue Zeile darunter (die neuere Datei gilt, die ältere bleibt sichtbar).
	- Hat dieses Angebot die Zeile selbst angelegt und braucht sie sonst niemand, wird sie angepasst statt eine weitere
	  anzulegen (Tippen in der Workbench, Datei getauscht). Zeilen dieses Angebots, die niemand mehr braucht, fallen weg.
	"""
	doc = frappe.get_doc("Bauteil", bauteil)
	rev = (teil.get("revision") or "").strip() or (doc.revision or "")
	dateien = dateien_aus_teil(teil)
	vorher = [(z.revision, *(z.get(f) for f in DATEIFELDER), z.angebot) for z in doc.revisionen] + [doc.revision, *(doc.get(f) for f in DATEIFELDER)]

	# Zeilen dieses Angebots aus früherem Speichern, die keine Position mehr braucht (z. B. vertippte Revision)
	weg = [z for z in doc.revisionen if z.angebot == angebot and _rev(z.revision) != _rev(rev) and not revision_verwendet(bauteil, z.revision)]
	for z in weg:
		doc.remove(z)

	z = next((x for x in reversed(doc.revisionen) if _rev(x.revision) == _rev(rev)), None)
	gewuenscht = {f: (z.get(f) if z else "") or "" for f in DATEIFELDER}
	gewuenscht.update(dateien)
	if z is None:
		if rev or dateien:
			doc.append("revisionen", {"revision": rev, **gewuenscht, "angebot": angebot, "datum": now_datetime()})
			doc.revision = rev
	elif any((z.get(f) or "") != gewuenscht[f] for f in DATEIFELDER):
		if z.angebot == angebot and not revision_verwendet(bauteil, rev, ausser_angebot=angebot):
			z.update(gewuenscht)
		else:
			doc.append("revisionen", {"revision": rev, **gewuenscht, "angebot": angebot, "datum": now_datetime()})
	if weg and not any(_rev(x.revision) == _rev(doc.revision) for x in doc.revisionen):
		doc.revision = doc.revisionen[-1].revision if doc.revisionen else ""

	felder_aus_aktueller(doc)
	nachher = [(x.revision, *(x.get(f) for f in DATEIFELDER), x.angebot) for x in doc.revisionen] + [doc.revision, *(doc.get(f) for f in DATEIFELDER)]
	if nachher != vorher:
		for x in doc.revisionen:
			for f in DATEIFELDER:
				if x.get(f):
					_an_bauteil_haengen(x.get(f), bauteil, f)
		doc.save()
	return rev


def felder_aus_aktueller(doc):
	"""Die Felder am Bauteil zeigen immer die neueste Fassung der aktuellen Revision."""
	aktuell = next((x for x in reversed(doc.revisionen) if _rev(x.revision) == _rev(doc.revision)), None)
	if aktuell:
		for f in DATEIFELDER:
			doc.set(f, aktuell.get(f) or "")


def revision_setzen(doc, revision):
	"""Revision in den Stammdaten von Hand ändern: eine vorhandene Revision wird wieder die aktuelle, eine neue bekommt eine
	eigene Zeile (ohne Dateien, die kommen mit der nächsten Zeichnung)."""
	rev = (revision or "").strip()
	if _rev(rev) == _rev(doc.revision) or not rev:
		doc.revision = rev
		return
	z = next((x for x in reversed(doc.get("revisionen") or []) if _rev(x.revision) == _rev(rev)), None)
	if z is None and rev:
		z = doc.append("revisionen", {"revision": rev, "datum": now_datetime()})
	doc.revision = rev
	for f in DATEIFELDER:
		doc.set(f, (z.get(f) if z else "") or "")


def fuer_position(kunde, teil, alt=None):
	"""Das Bauteil zu einem Workbench-Bauteil: wiederfinden oder neu anlegen, nie doppelt.

	`alt` ist (Bauteil, neu) dieser Position aus dem letzten Speichern. Ein Bauteil, das dieses Angebot neu angelegt hat,
	folgt den Änderungen in der Workbench (auch einer geänderten Teilenummer). Bei einem Bestandsbauteil bleiben die Angaben
	unverändert, nur Revision und Dateien kommen hinzu (`revision_uebernehmen`). Liefert (Dokument oder None, neu).
	"""
	nr = (teil.get("teilenummer") or "").strip()
	if not kunde or not nr:
		return None, False
	alt_name, alt_neu = alt or (None, False)
	vorhanden = finden(kunde, nr)
	if vorhanden:
		doc = frappe.get_doc("Bauteil", vorhanden)
		neu = bool(alt_neu and vorhanden == alt_name)
		if neu:
			_angaben_setzen(doc, teil)
			doc.save()
		elif notiz_setzen(doc, teil):
			doc.save()
		return doc, neu
	if alt_neu and alt_name and frappe.db.get_value("Bauteil", alt_name, "kunde") == kunde and not _anderweitig_verwendet(alt_name):
		doc = frappe.get_doc("Bauteil", alt_name)
		doc.teilenummer = nr
		_angaben_setzen(doc, teil)
		doc.save()
		return doc, True
	doc = frappe.new_doc("Bauteil")
	doc.kunde = kunde
	doc.teilenummer = nr
	_angaben_setzen(doc, teil)
	doc.insert()
	return doc, True


def _anderweitig_verwendet(name):
	"""Wird das Bauteil außerhalb des eben bearbeiteten Angebots schon gebraucht (Aufträge, Fertigung, Anfragen, andere Angebote)?"""
	for dt in ("Auftragsposition", "Fertigungsbauteil", "Anfrageposition"):
		if frappe.db.exists(dt, {"bauteil": name}):
			return True
	return frappe.db.count("Angebotsposition", {"bauteil": name}) > 1


def aufraeumen(name):
	"""Löscht ein von einem Angebot neu angelegtes Bauteil wieder, wenn es nirgends gebraucht wird. Mit von Hand eingefügten
	alten Ständen bleibt es."""
	if frappe.db.exists("Bauteil Revision", {"parent": name, "parenttype": "Bauteil", "von_hand": 1}):
		return
	try:
		frappe.delete_doc("Bauteil", name)
	except frappe.LinkExistsError:
		frappe.clear_messages()


def plan_setzen(kunde, teilenummer, arbeitsgaenge, name="", zeichnungsnr="", material=""):
	"""Setzt den Arbeitsplan am Bauteil des Kunden. Fehlt das Bauteil, wird es angelegt. Ohne Kunde oder Teilenummer: None."""
	doc = sicherstellen(kunde, teilenummer, name, zeichnungsnr, material)
	if not doc:
		return None
	# Hinweise der Fertigung je Arbeitsgang bleiben, wenn der neue Plan (z. B. aus der Workbench) keine mitbringt
	alte = {(r.ag_id or ""): r.get("hinweis") or "" for r in doc.arbeitsplan}
	alte_namen = {(r.bezeichnung or "").strip().lower(): r.get("hinweis") or "" for r in doc.arbeitsplan if r.get("hinweis")}
	doc.set("arbeitsplan", [])
	for a in arbeitsgaenge or []:
		if "hinweis" not in a:
			a = {**a, "hinweis": alte.get(a.get("id") or "") or alte_namen.get((a.get("name") or "").strip().lower(), "")}
		doc.append("arbeitsplan", arbeitsgang_zeile(a))
	doc.save()
	return doc


@frappe.whitelist(methods=["POST"])
def plan_speichern(kunde, teilenummer, arbeitsgaenge, name="", zeichnungsnr="", material=""):
	"""Speichert den Arbeitsplan am Bauteil. Fehlt das Bauteil, wird es angelegt."""
	nur_cnc()
	if isinstance(arbeitsgaenge, str):
		arbeitsgaenge = frappe.parse_json(arbeitsgaenge)
	doc = plan_setzen(kunde, teilenummer, arbeitsgaenge, name, zeichnungsnr, material)
	if not doc:
		frappe.throw(_("Für den Arbeitsplan braucht das Bauteil einen Kunden und eine Teilenummer."))
	return bauteil_ui(doc)


def _vergleich(wert):
	"""Nummern ohne Leer- und Trennzeichen vergleichen: "ZN 3003-01" = "zn3003.01"."""
	return re.sub(r"[\s\-_./]+", "", (wert or "").lower())


@frappe.whitelist(methods=["POST"])
def passende(teilenummer="", zeichnungsnr="", kunde=""):
	"""Vorhandene Bauteile zu einer aus der Zeichnung erkannten Teilenummer oder Zeichnungsnummer (höchstens 5).
	Treffer über die Teilenummer und Bauteile des gewählten Kunden kommen zuerst."""
	nur_cnc()
	t, z = _vergleich(teilenummer), _vergleich(zeichnungsnr)
	if not t and not z:
		return []
	treffer = []
	for b in frappe.get_all("Bauteil", fields=["name", "kunde", "teilenummer", "zeichnungsnr"], limit_page_length=0):
		grund = "teilenummer" if t and _vergleich(b.teilenummer) == t else "zeichnungsnr" if z and _vergleich(b.zeichnungsnr) == z else None
		if grund:
			treffer.append((grund != "teilenummer", b.kunde != kunde, b.name, grund))
	out = []
	for _a, _b, name, grund in sorted(treffer)[:5]:
		d = frappe.get_doc("Bauteil", name)
		out.append({**bauteil_ui(d), "grund": grund, "kundeName": frappe.db.get_value("Kunde", d.kunde, "kundenname") or "", "status": d.status})
	return out
