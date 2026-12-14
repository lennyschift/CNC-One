"""Prüfpläne (Balloons und Merkmale je Bauteil-Revision) und Prüfläufe (Messwerte je Fertigungsbauteil).

Der Prüfplan hängt an Bauteil + Revision: bei Wiederholteilen ist er schon da, es wird nur gemessen. Eine neue Revision
bekommt einen neuen Plan (auf Wunsch aus dem alten übernommen). Der Prüflauf hängt am Fertigungsbauteil; Spalten sind
die Seriennummern (oder Teil 1, 2 …). Mit dem Abschluss werden Merkmale und Toleranzen eingefroren und das PDF abgelegt;
ändern geht danach nur über eine neue Fassung.

Alles, was aus der Oberfläche kommt, wird hier geprüft (Typen, Längen, Bereiche, Verweise). Die Zeichnung verlässt
CNC One nicht; Ausschnitte kommen als PNG und werden mit Pillow neu geschrieben.
"""

import base64
import hashlib
import io
import json
import re

import frappe
from frappe import _
from frappe.utils import cint, get_fullname, getdate, now_datetime, nowdate

from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import pruefplan as pp
from cnc_one.logic.serien import formatiert

MAX_MERKMALE = 500
MAX_SPALTEN = 200
MAX_AUSSCHNITT = 3 * 1024 * 1024  # Bytes nach dem Dekodieren
MAX_PX = 2000
_KEY = re.compile(r"^[a-z0-9]{6,40}$")
_PASSUNG = re.compile(r"^([A-Z]{1,2}|[a-z]{1,2})\d{1,2}$")


def _iso(v):
	return str(v) if v else ""


def _text(v, laenge, feld):
	s = str(v or "").strip()
	if len(s) > laenge:
		frappe.throw(_("{0} ist zu lang (höchstens {1} Zeichen).").format(feld, laenge))
	return s


def _zahl(v, feld, grenze=100000.0):
	"""Strenge Zahl oder None; außerhalb ±grenze ein Fehler."""
	if v is None or v == "":
		return None
	z = pp.zahl(v)
	if z is None:
		frappe.throw(_("{0}: „{1}“ ist keine gültige Zahl.").format(feld, v))
	if abs(z) > grenze:
		frappe.throw(_("{0}: {1} liegt außerhalb des erlaubten Bereichs.").format(feld, v))
	return z


def _zt(z):
	"""Zahl als Text für Data-Felder (leer = keine Zahl)."""
	return "" if z is None else repr(float(z))


def _zl(t):
	try:
		return float(t) if t not in (None, "") else None
	except (TypeError, ValueError):
		return None


# ----------------------------------------------------------------- Merkmale
def merkmal_ui(r):
	return {
		"key": r.key, "nr": r.nr or 0, "seite": r.seite or 0, "x": r.x or 0, "y": r.y or 0, "art": r.art or "Länge",
		"bezeichnung": r.bezeichnung or "", "nenn": _zl(r.nenn), "nennText": r.nenn_text or "", "toleranz": r.toleranz or "allgemein",
		"oben": _zl(r.oben), "unten": _zl(r.unten), "passung": r.passung or "", "schenkel": _zl(r.schenkel), "einheit": r.einheit or "mm",
		"pruefung": r.pruefung or "messen", "gewinde": r.gewinde or "", "anzahl": r.anzahl or 0, "gelesen": r.gelesen or "",
		"ausschnitt": r.ausschnitt or "", "imBericht": bool(r.im_bericht), "pruefmittelart": r.pruefmittelart or "", "hinweis": r.hinweis or "",
	}


def _merkmal_pruefen(m, plan, i):
	if not isinstance(m, dict):
		frappe.throw(_("Merkmal {0}: ungültige Daten.").format(i + 1))
	wo = _("Merkmal {0}").format(m.get("nr") or i + 1)
	key = str(m.get("key") or "")
	if not _KEY.match(key):
		key = frappe.generate_hash(length=12)
	art = m.get("art") or "Länge"
	if art not in pp.ARTEN:
		frappe.throw(_("{0}: unbekannte Art {1}.").format(wo, art))
	tol = m.get("toleranz") or "allgemein"
	if tol not in pp.TOLERANZARTEN:
		frappe.throw(_("{0}: unbekannte Toleranzart {1}.").format(wo, tol))
	pruefung = m.get("pruefung") or "messen"
	if pruefung not in pp.PRUEFUNGEN:
		frappe.throw(_("{0}: unbekannte Prüfung {1}.").format(wo, pruefung))
	passung = _text(m.get("passung"), 6, _("Passung"))
	if passung and not _PASSUNG.match(passung):
		frappe.throw(_("{0}: „{1}“ ist keine Passung (z. B. H7, g6).").format(wo, passung))
	ausschnitt = _text(m.get("ausschnitt"), 300, _("Ausschnitt"))
	if ausschnitt and not frappe.db.exists("File", {"file_url": ausschnitt, "attached_to_doctype": "Pruefplan", "attached_to_name": plan}):
		ausschnitt = ""  # nur eigene Ausschnitte dieses Plans
	pma = _text(m.get("pruefmittelart"), 140, _("Prüfmittelart"))
	if pma and not frappe.db.exists("Pruefmittelart", pma):
		pma = ""
	schenkel = _zahl(m.get("schenkel"), _("{0}: Schenkel").format(wo), 100000)
	if schenkel is not None and schenkel <= 0:
		schenkel = None
	return {
		"key": key, "nr": max(1, min(cint(m.get("nr")) or i + 1, 9999)), "seite": max(0, min(cint(m.get("seite")), 9999)),
		"x": _zahl(m.get("x"), wo, 50000) or 0, "y": _zahl(m.get("y"), wo, 50000) or 0, "art": art,
		"bezeichnung": _text(m.get("bezeichnung"), 140, _("Merkmal")), "nenn": _zt(_zahl(m.get("nenn"), _("{0}: Nennmaß").format(wo))),
		"nenn_text": _text(m.get("nennText"), 140, _("Nennmaß")), "toleranz": tol,
		"oben": _zt(_zahl(m.get("oben"), _("{0}: Abmaß oben").format(wo), 1000)), "unten": _zt(_zahl(m.get("unten"), _("{0}: Abmaß unten").format(wo), 1000)),
		"passung": passung, "schenkel": _zt(schenkel), "einheit": _text(m.get("einheit") or "mm", 10, _("Einheit")), "pruefung": pruefung,
		"gewinde": _text(m.get("gewinde"), 40, _("Gewinde")), "anzahl": max(0, min(cint(m.get("anzahl")), 999)),
		"gelesen": _text(m.get("gelesen"), 500, _("Gelesener Text")), "ausschnitt": ausschnitt, "im_bericht": 1 if m.get("imBericht") and ausschnitt else 0,
		"pruefmittelart": pma, "hinweis": _text(m.get("hinweis"), 500, _("Hinweis")),
	}


# ----------------------------------------------------------------- Prüfplan
def _stil(text):
	try:
		s = json.loads(text or "{}")
	except (TypeError, ValueError):
		s = {}
	s = s if isinstance(s, dict) else {}
	farbe = s.get("farbe") if isinstance(s.get("farbe"), str) and re.match(r"^#[0-9a-fA-F]{6}$", s.get("farbe") or "") else "#dc2626"
	return {"radiusMm": min(max(float(s.get("radiusMm") or 4), 2), 12), "schrift": min(max(float(s.get("schrift") or 10), 6), 24), "farbe": farbe}


def _datei_sha(url):
	try:
		f = frappe.get_doc("File", {"file_url": url})
		with open(f.get_full_path(), "rb") as fh:
			return hashlib.sha256(fh.read()).hexdigest()
	except Exception:
		return ""


def _darf_bericht():
	from cnc_one.logic import zeichnungsschutz

	return zeichnungsschutz.darf_pruefbericht()


def _fuer_benutzer(url):
	"""Zeichnung für diesen Benutzer: in der Fertigung nur die freigegebene Fassung ohne Kundendaten (gleiche Seitengröße,
	die Ballons passen)."""
	from cnc_one.logic import zeichnungsschutz

	return zeichnungsschutz.fuer_benutzer(url or "")


def plan_ui(d):
	from cnc_one.api import bauteil as bauteil_api

	b = frappe.db.get_value("Bauteil", d.bauteil, ["kunde", "teilenummer", "bezeichnung", "zeichnungsnr"], as_dict=True) or frappe._dict()
	aktuell = bauteil_api.dateien_fuer(d.bauteil, d.revision).get("zeichnung") or ""
	return {
		"id": d.name, "bauteilId": d.bauteil, "revision": d.revision or "", "teilenummer": d.teilenummer or b.teilenummer or "",
		"name": b.bezeichnung or "", "zeichnungsnr": b.zeichnungsnr or "", "kundeId": b.kunde or "",
		"kundeName": frappe.db.get_value("Kunde", b.kunde, "kundenname") if b.kunde else "",
		"zeichnung": _fuer_benutzer(d.zeichnung), "zeichnungNeu": bool(aktuell and aktuell != d.zeichnung), "zeichnungAktuell": _fuer_benutzer(aktuell),
		"allgKlasse": d.allg_klasse or "m", "stil": _stil(d.stil), "status": d.status or "Entwurf",
		"freigegebenVon": d.freigegeben_von or "", "freigegebenAm": _iso(d.freigegeben_am), "notiz": d.notiz or "",
		"merkmale": [merkmal_ui(r) for r in sorted(d.merkmale, key=lambda r: r.nr or 0)],
		"laeufe": frappe.db.count("Prueflauf", {"pruefplan": d.name}),
	}


def _plan_finden(bauteil, revision):
	return frappe.db.get_value("Pruefplan", {"bauteil": bauteil, "revision": revision or ""}, "name")


@frappe.whitelist(methods=["POST"])
def plan_fuer(bauteil, revision=""):
	"""Prüfplan eines Bauteils in einer Revision: { plan } oder { plan: None, andere: [Pläne anderer Revisionen] }."""
	nur_cnc()
	frappe.get_doc("Bauteil", bauteil).check_permission("read")
	name = _plan_finden(bauteil, revision)
	if name:
		return {"plan": plan_ui(frappe.get_doc("Pruefplan", name))}
	andere = frappe.get_all("Pruefplan", filters={"bauteil": bauteil}, fields=["name", "revision", "status", "modified"], order_by="modified desc")
	from cnc_one.api import bauteil as bauteil_api

	return {
		"plan": None, "zeichnung": _fuer_benutzer(bauteil_api.dateien_fuer(bauteil, revision).get("zeichnung")),
		"andere": [{"id": a.name, "revision": a.revision or "", "status": a.status, "merkmale": frappe.db.count("Pruefmerkmal", {"parent": a.name})} for a in andere],
	}


@frappe.whitelist(methods=["POST"])
def zeichnung_hinterlegen(bauteil, revision="", url=""):
	"""Zeichnung (PDF) für Bauteil + Revision nachreichen, wenn ein Prüfplan angelegt werden soll und noch keine da ist.
	Die Datei wurde vorher am Bauteil hochgeladen. Aktuelle Revision: Feld am Bauteil, sonst die Zeile der Revision."""
	nur_cnc()
	from cnc_one.api import bauteil as bauteil_api

	b = frappe.get_doc("Bauteil", bauteil)
	b.check_permission("read")
	url = str(url or "")
	if not url.lower().endswith(".pdf"):
		frappe.throw(_("Bitte eine Zeichnung als PDF wählen."))
	if not frappe.db.exists("File", {"file_url": url, "attached_to_doctype": "Bauteil", "attached_to_name": bauteil}):
		frappe.throw(_("Die Datei gehört nicht zu diesem Bauteil."))
	revision = (revision or "").strip()
	zeile = next((z for z in reversed(b.get("revisionen") or []) if bauteil_api._rev(z.revision) == bauteil_api._rev(revision)), None)
	if bauteil_api._rev(revision) == bauteil_api._rev(b.revision):
		b.zeichnung = url
	elif zeile is None:
		zeile = b.append("revisionen", {"revision": revision, "datum": now_datetime()})
	if zeile is not None:
		zeile.zeichnung = url
	b.flags.ignore_permissions = True
	b.save()
	return plan_fuer(bauteil, revision)


@frappe.whitelist(methods=["POST"])
def bauteil_zuordnen(fb, teilenummer=""):
	"""Fertigungsbauteil ohne Bauteil (z. B. Auftrag ohne Workbench): Bauteil des Kunden zur Teilenummer suchen oder anlegen
	und eintragen – am Fertigungsbauteil, an seinen Teilmengen und an der Auftragsposition. Erst dann gibt es einen Prüfplan."""
	nur_cnc()
	from cnc_one.api import bauteil as bauteil_api

	f = frappe.get_doc("Fertigungsbauteil", fb)
	f.check_permission("read")
	if f.bauteil:
		return {"bauteil": f.bauteil, "revision": f.revision or ""}
	nr = str(teilenummer or f.teilenummer or "").strip()[:140]
	if not nr:
		frappe.throw(_("Bitte die Teilenummer angeben."))
	if not f.kunde:
		frappe.throw(_("Das Fertigungsbauteil hat keinen Kunden."))
	pos = frappe.db.get_value("Auftragsposition", {"parent": f.auftrag, "parenttype": "Auftrag", "position_key": f.auftragsposition_key}, ["angebot", "angebot_position_key"], as_dict=True) if f.auftrag and f.auftragsposition_key else None
	b = bauteil_api.teil_nachtragen(
		f.kunde, nr, angebot=pos and pos.angebot, angebot_key=pos and pos.angebot_position_key, auftrag=f.auftrag, position_key=f.auftragsposition_key,
		name=f.bezeichnung or "", zeichnungsnr=f.get("zeichnungsnr") or "", material=f.material or "",
	)
	if not frappe.db.get_value("Fertigungsbauteil", f.name, "bauteil"):  # ohne Auftragsposition
		frappe.db.set_value("Fertigungsbauteil", f.name, {"bauteil": b.name, **({} if (f.teilenummer or "").strip() else {"teilenummer": nr})})
	return {"bauteil": b.name, "revision": f.revision or ""}


@frappe.whitelist(methods=["POST"])
def plan_anlegen(bauteil, revision="", uebernehmen_von=None):
	"""Neuer Prüfplan für Bauteil + Revision auf der Zeichnung dieser Revision; optional mit den Merkmalen eines anderen Plans."""
	nur_cnc()
	from cnc_one.api import bauteil as bauteil_api

	b = frappe.get_doc("Bauteil", bauteil)
	b.check_permission("read")
	revision = (revision or "").strip()
	if _plan_finden(bauteil, revision):
		frappe.throw(_("Für Revision {0} gibt es schon einen Prüfplan.").format(revision or "–"))
	zeichnung = bauteil_api.dateien_fuer(bauteil, revision).get("zeichnung") or ""
	if not zeichnung or not zeichnung.lower().endswith(".pdf"):
		frappe.throw(_("Zu diesem Bauteil (Revision {0}) gibt es keine Zeichnung als PDF.").format(revision or "–"))
	d = frappe.get_doc({
		"doctype": "Pruefplan", "bauteil": bauteil, "revision": revision, "teilenummer": b.teilenummer, "zeichnung": zeichnung,
		"zeichnung_sha256": _datei_sha(zeichnung), "allg_klasse": "m", "status": "Entwurf",
	})
	if uebernehmen_von:
		alt = frappe.get_doc("Pruefplan", uebernehmen_von)
		if alt.bauteil != bauteil:
			frappe.throw(_("Der Prüfplan gehört zu einem anderen Bauteil."))
		d.allg_klasse, d.stil = alt.allg_klasse, alt.stil
		for r in alt.merkmale:
			z = merkmal_ui(r)
			z.update({"key": "", "ausschnitt": "", "imBericht": False})
			d.append("merkmale", _merkmal_pruefen(z, None, r.idx - 1))
		d.notiz = _("Aus Revision {0} übernommen – Lage der Balloons und Maße bitte prüfen.").format(alt.revision or "–")
	d.insert()
	return {"plan": plan_ui(d)}


@frappe.whitelist(methods=["POST"])
def plan_laden(id):
	nur_cnc()
	d = frappe.get_doc("Pruefplan", id)
	d.check_permission("read")
	return {"plan": plan_ui(d)}


@frappe.whitelist(methods=["POST"])
def plan_speichern(id, daten):
	"""Speichert Klasse, Stil, Notiz und alle Merkmale (ersetzt die Liste). Eine Änderung an einem freigegebenen Plan
	setzt ihn auf Entwurf zurück."""
	nur_cnc()
	daten = json.loads(daten) if isinstance(daten, str) else (daten or {})
	d = frappe.get_doc("Pruefplan", id)
	d.check_permission("write")
	merkmale = daten.get("merkmale")
	if not isinstance(merkmale, list):
		frappe.throw(_("Merkmale fehlen."))
	if len(merkmale) > MAX_MERKMALE:
		frappe.throw(_("Höchstens {0} Merkmale je Prüfplan.").format(MAX_MERKMALE))
	neu = [_merkmal_pruefen(m, d.name, i) for i, m in enumerate(merkmale)]
	if len({m["key"] for m in neu}) != len(neu):
		frappe.throw(_("Merkmale doppelt."))
	nummern = [m["nr"] for m in neu]
	if len(set(nummern)) != len(nummern):
		frappe.throw(_("Die Nummer {0} gibt es zweimal.").format(next(n for n in nummern if nummern.count(n) > 1)))
	klasse = daten.get("allgKlasse") or d.allg_klasse or "m"
	if klasse not in pp.KLASSEN:
		frappe.throw(_("Unbekannte Toleranzklasse {0}.").format(klasse))
	vorher = (d.allg_klasse, json.dumps([merkmal_ui(r) for r in sorted(d.merkmale, key=lambda r: r.nr or 0)], sort_keys=True, default=str))
	d.allg_klasse = klasse
	d.stil = json.dumps(_stil(json.dumps(daten.get("stil") or {})))
	d.notiz = _text(daten.get("notiz"), 2000, _("Notiz"))
	d.set("merkmale", [])
	for m in sorted(neu, key=lambda m: m["nr"]):
		d.append("merkmale", m)
	nachher = (d.allg_klasse, json.dumps([merkmal_ui(r) for r in d.merkmale], sort_keys=True, default=str))
	if d.status == "Freigegeben" and vorher != nachher:
		d.status, d.freigegeben_von, d.freigegeben_am = "Entwurf", "", None
	d.save()
	_ausschnitte_aufraeumen(d)
	return {"plan": plan_ui(d)}


def _ausschnitte_aufraeumen(d):
	"""Ausschnitte, die kein Merkmal mehr nutzt, löschen (nur die dieses Plans)."""
	genutzt = {r.ausschnitt for r in d.merkmale if r.ausschnitt}
	for f in frappe.get_all("File", filters={"attached_to_doctype": "Pruefplan", "attached_to_name": d.name}, fields=["name", "file_url"]):
		if f.file_url not in genutzt:
			frappe.delete_doc("File", f.name, ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def ausschnitt_hochladen(id, inhalt):
	"""Bildausschnitt eines Merkmals (PNG, base64). Wird geprüft, mit Pillow neu geschrieben und am Plan abgelegt."""
	nur_cnc()
	from PIL import Image

	d = frappe.get_doc("Pruefplan", id)
	d.check_permission("write")
	roh = str(inhalt or "")
	if roh.startswith("data:"):
		kopf, _sep, roh = roh.partition(",")
		if kopf != "data:image/png;base64":
			frappe.throw(_("Der Ausschnitt muss ein PNG sein."))
	if len(roh) > MAX_AUSSCHNITT * 4 // 3 + 8:
		frappe.throw(_("Der Ausschnitt ist zu groß."))
	try:
		daten = base64.b64decode(roh, validate=True)
	except Exception:
		frappe.throw(_("Der Ausschnitt ist beschädigt."))
	if not daten.startswith(b"\x89PNG\r\n\x1a\n"):
		frappe.throw(_("Der Ausschnitt muss ein PNG sein."))
	try:
		bild = Image.open(io.BytesIO(daten))
		if bild.width > MAX_PX or bild.height > MAX_PX:
			frappe.throw(_("Der Ausschnitt ist zu groß (höchstens {0} Pixel).").format(MAX_PX))
		bild.load()
		puffer = io.BytesIO()
		bild.convert("RGB").save(puffer, format="PNG", optimize=True)
	except frappe.ValidationError:
		raise
	except Exception:
		frappe.throw(_("Der Ausschnitt ist kein gültiges Bild."))
	f = frappe.get_doc({
		"doctype": "File", "file_name": f"ausschnitt-{frappe.generate_hash(length=10)}.png", "attached_to_doctype": "Pruefplan",
		"attached_to_name": d.name, "is_private": 1, "content": puffer.getvalue(),
	}).insert(ignore_permissions=True)
	return {"url": f.file_url}


def _plan_fehler(d):
	"""Was einer Freigabe im Weg steht (Liste von Texten)."""
	if not d.merkmale:
		return [_("Der Prüfplan hat noch keine Merkmale.")]
	fehler = []
	for r in d.merkmale:
		m = merkmal_ui(r)
		if m["pruefung"] == "lehre" or m["toleranz"] == "keine":
			continue
		if m["nenn"] is None:
			fehler.append(_("Nr. {0}: Nennmaß fehlt.").format(m["nr"]))
		elif not pp.grenzen(m, d.allg_klasse):
			fehler.append(_("Nr. {0}: keine Grenzen ({1}).").format(m["nr"], pp.toleranz_text(m, d.allg_klasse)))
	return fehler


@frappe.whitelist(methods=["POST"])
def plan_freigeben(id):
	nur_cnc()
	d = frappe.get_doc("Pruefplan", id)
	d.check_permission("write")
	fehler = _plan_fehler(d)
	if fehler:
		frappe.throw("<br>".join(fehler[:15]), title=_("Prüfplan noch nicht vollständig"))
	d.status, d.freigegeben_von, d.freigegeben_am = "Freigegeben", get_fullname(frappe.session.user), now_datetime()
	d.save()
	return {"plan": plan_ui(d)}


@frappe.whitelist(methods=["POST"])
def plan_zeichnung_aktualisieren(id):
	"""Die Zeichnung der Revision wurde ersetzt: Plan auf die neue Datei setzen (Balloons bleiben, zurück auf Entwurf)."""
	nur_cnc()
	from cnc_one.api import bauteil as bauteil_api

	d = frappe.get_doc("Pruefplan", id)
	d.check_permission("write")
	neu = bauteil_api.dateien_fuer(d.bauteil, d.revision).get("zeichnung") or ""
	if not neu or neu == d.zeichnung:
		return {"plan": plan_ui(d)}
	d.zeichnung, d.zeichnung_sha256 = neu, _datei_sha(neu)
	d.status, d.freigegeben_von, d.freigegeben_am = "Entwurf", "", None
	d.notiz = ((d.notiz or "") + "\n" + _("Zeichnung am {0} ersetzt – Balloons prüfen.").format(frappe.utils.formatdate(nowdate()))).strip()
	d.save()
	return {"plan": plan_ui(d)}


# ----------------------------------------------------------------- Prüflauf
def _fb_kurz(fb):
	return frappe.db.get_value("Fertigungsbauteil", fb, ["name", "bauteil", "revision", "teilenummer", "bezeichnung", "kunde", "kunde_name", "auftrag", "menge", "serien_von", "serien_bis", "serien_stellen", "zeichnungsnr", "material", "kunden_serialnr", "status"], as_dict=True)


def material_angaben(fb_id):
	"""Werkstoff, Rohteil und die in der Fertigung entnommenen Chargen (mit Zeugnis) sowie Bestellnummer und Einkäufer
	des Kunden aus dem Auftrag – für Prüflauf, Prüfbericht und QS-Liste."""
	fb = frappe.db.get_value("Fertigungsbauteil", fb_id, ["material", "roh_werkstoff", "roh_info", "roh_charge", "roh_entnahmen", "auftrag"], as_dict=True)
	if not fb:
		return {"werkstoff": "", "rohteil": "", "chargen": [], "bestellnr": "", "bestelldatum": "", "einkaeufer": "", "einkaeuferMail": ""}
	try:
		entnahmen = json.loads(fb.roh_entnahmen) if fb.roh_entnahmen else []
	except ValueError:
		entnahmen = []
	ids = []
	for e in entnahmen if isinstance(entnahmen, list) else []:
		if isinstance(e, dict) and e.get("charge") and e["charge"] not in ids:
			ids.append(e["charge"])
	if not ids and fb.roh_charge:
		ids = [fb.roh_charge]
	chargen = []
	for cid in ids[:20]:
		c = frappe.db.get_value("Rohmaterialcharge", cid, ["name", "interne_nr", "chargennr", "lieferant", "zeugnis", "zeugnis_datei", "abmessung_text", "form"], as_dict=True)
		if not c:
			chargen.append({"id": cid, "interneNr": cid, "chargennr": "", "lieferant": "", "zeugnis": "", "zeugnisDatei": "", "abmessung": ""})
			continue
		chargen.append({
			"id": c.name, "interneNr": c.interne_nr or c.name, "chargennr": c.chargennr or "", "zeugnis": c.zeugnis or "", "zeugnisDatei": c.zeugnis_datei or "",
			"lieferant": (frappe.db.get_value("Lieferant", c.lieferant, "lieferantenname") or c.lieferant) if c.lieferant else "",
			"abmessung": " ".join(x for x in (c.form, c.abmessung_text) if x),
		})
	a = frappe.db.get_value("Auftrag", fb.auftrag, ["kundenbestellnr", "bestelldatum", "kontakt_name", "kontakt_email"], as_dict=True) if fb.auftrag else None
	a = a or frappe._dict()
	return {
		"werkstoff": fb.roh_werkstoff or fb.material or "", "rohteil": fb.roh_info or "", "chargen": chargen,
		"bestellnr": a.kundenbestellnr or "", "bestelldatum": _iso(a.bestelldatum), "einkaeufer": a.kontakt_name or "", "einkaeuferMail": a.kontakt_email or "",
	}


def charge_text(c):
	"""„Interne Nr. (Charge 1234, Lieferant, 3.1)“ für Bericht und Listen."""
	teile = [f"Charge {c['chargennr']}" if c.get("chargennr") else "", c.get("lieferant") or "", c.get("zeugnis") or ""]
	rest = ", ".join(t for t in teile if t)
	return f"{c['interneNr']} ({rest})" if rest else c["interneNr"]


def _spalten_vorschlag(fb):
	"""Spalten nach Prüfumfang des Kunden: Seriennummern (bzw. Teil 1, 2 …), bei „Erstes Stück je Los“ nur das erste."""
	umfang = frappe.db.get_value("Kunde", fb.kunde, "pruefumfang") if fb.kunde else ""
	if fb.serien_von:
		alle = [formatiert(n, fb.serien_stellen) for n in range(int(fb.serien_von), int(fb.serien_bis or fb.serien_von) + 1)]
	else:
		alle = [_("Teil {0}").format(i + 1) for i in range(max(1, int(fb.menge or 1)))]
	if umfang == "Jedes Stück":
		return alle[:MAX_SPALTEN], 0
	if umfang == "Stichprobe":
		return alle[:1], 1
	return alle[:1], 0


def lauf_kurz(l):
	return {
		"id": l.name, "status": l.status, "ergebnis": l.ergebnis or "offen", "art": l.art, "datum": _iso(l.datum), "pruefer": l.pruefer or "",
		"fassung": l.fassung or 1, "abgeschlossenAm": _iso(l.abgeschlossen_am),
	}


@frappe.whitelist(methods=["POST"])
def fuer_fb(fb):
	"""Prüfplan und Prüfläufe eines Fertigungsbauteils für die Fertigung."""
	nur_cnc()
	frappe.get_doc("Fertigungsbauteil", fb).check_permission("read")
	f = _fb_kurz(fb)
	plan = _plan_finden(f.bauteil, f.revision) if f.bauteil else None
	laeufe = frappe.get_all("Prueflauf", filters={"fertigungsbauteil": fb}, fields=["name", "status", "ergebnis", "art", "datum", "pruefer", "fassung", "abgeschlossen_am"], order_by="creation desc")
	return {
		"bauteilId": f.bauteil or "", "revision": f.revision or "",
		"plan": {"id": plan, "status": frappe.db.get_value("Pruefplan", plan, "status"), "merkmale": frappe.db.count("Pruefmerkmal", {"parent": plan})} if plan else None,
		"laeufe": [lauf_kurz(l) for l in laeufe],
	}


@frappe.whitelist(methods=["POST"])
def lauf_anlegen(fb, art="Endprüfung"):
	nur_cnc()
	frappe.get_doc("Fertigungsbauteil", fb).check_permission("read")
	f = _fb_kurz(fb)
	if not f.bauteil:
		frappe.throw(_("Das Fertigungsbauteil hat kein Bauteil – zuerst ein Bauteil zuordnen."))
	plan = _plan_finden(f.bauteil, f.revision)
	if not plan:
		frappe.throw(_("Für Revision {0} gibt es noch keinen Prüfplan.").format(f.revision or "–"))
	if frappe.db.get_value("Pruefplan", plan, "status") != "Freigegeben":
		frappe.throw(_("Der Prüfplan ist noch nicht freigegeben."))
	if art not in ("Endprüfung", "Erstmuster", "Zwischenprüfung"):
		art = "Endprüfung"
	spalten, stichprobe = _spalten_vorschlag(f)
	d = frappe.get_doc({
		"doctype": "Prueflauf", "fertigungsbauteil": fb, "pruefplan": plan, "bauteil": f.bauteil, "revision": f.revision or "",
		"teilenummer": f.teilenummer, "kunde": f.kunde, "kunde_name": f.kunde_name, "auftrag": f.auftrag, "art": art,
		"stichprobe": stichprobe, "pruefer": get_fullname(frappe.session.user), "datum": nowdate(), "spalten": json.dumps(spalten),
		"pruefmittel": "{}", "status": "Offen", "ergebnis": "offen", "fassung": 1,
	}).insert()
	return lauf_ui(d)


def _json(text, leer):
	try:
		v = json.loads(text or "")
	except (TypeError, ValueError):
		return leer
	return v if isinstance(v, type(leer)) else leer


def _merkmale_des_laufs(d):
	"""Offen: der aktuelle Prüfplan; abgeschlossen: der eingefrorene Stand."""
	if d.status != "Offen":
		stand = _json(d.stand, {})
		return stand.get("merkmale") or [], stand.get("allgKlasse") or "m"
	p = frappe.get_doc("Pruefplan", d.pruefplan)
	return [merkmal_ui(r) for r in sorted(p.merkmale, key=lambda r: r.nr or 0)], p.allg_klasse or "m"


def _bewertung(merkmale, klasse, werte, n):
	"""{ key: [status je Spalte] }, { key: gesamt }, gesamt."""
	je = {}
	for w in werte:
		je[(w.merkmal, w.spalte)] = w
	einzel, zeile = {}, {}
	for m in merkmale:
		liste = []
		for s in range(n):
			w = je.get((m["key"], s))
			liste.append(pp.status(m, klasse, w.wert if w else None, w.gut if w else None))
		einzel[m["key"]] = liste
		zeile[m["key"]] = pp.gesamt(liste)
	return einzel, zeile, pp.gesamt(list(zeile.values()))


def _je_teil(einzel, n):
	"""Ergebnis je Teil (Spalte) über alle Merkmale: n.i.O. vor offen vor i.O."""
	return [pp.gesamt([liste[s] for liste in einzel.values() if s < len(liste)]) for s in range(n)]


def _pruefmittel_ui(ids):
	ids = [i for i in set(ids) if i]
	if not ids:
		return {}
	heute = getdate(nowdate())
	out = {}
	for p in frappe.get_all("Pruefmittel", filters={"name": ["in", ids]}, fields=["name", "art", "mass", "inventarnr", "status", "naechste_pruefung"]):
		out[p.name] = {
			"id": p.name, "text": " ".join(x for x in (p.art, p.mass, f"({p.inventarnr})" if p.inventarnr else "") if x), "status": p.status,
			"faellig": bool(p.naechste_pruefung and getdate(p.naechste_pruefung) < heute),
		}
	return out


def _pm_vorschlaege(merkmale):
	"""Passende Prüfmittel aus dem Bestand je Merkmal: Lehren mit gleichem Nennmaß und gleicher Toleranz, Messgeräte mit
	passendem Messbereich. Gesperrte und ausgemusterte nicht."""
	alle = frappe.get_all("Pruefmittel", filters={"status": "Aktiv"}, fields=["name", "art", "mass", "inventarnr", "nennmass", "mass_bis", "toleranz", "gewinde", "naechste_pruefung"])
	if not alle:
		return {}
	typen = dict(frappe.get_all("Pruefmittelart", fields=["name", "masstyp"], as_list=True))
	heute = getdate(nowdate())
	out = {}
	for m in merkmale:
		treffer = []
		for p in alle:
			typ = typen.get(p.art) or "Frei"
			nenn = pp.zahl(p.nennmass)
			if typ in ("Bohrung", "Welle", "Nennmaß") and m.get("passung") and nenn is not None and m.get("nenn") is not None:
				if abs(nenn - m["nenn"]) < 1e-9 and (p.toleranz or "") == m["passung"]:
					treffer.append((0, p))
			elif typ.startswith("Gewinde") and m.get("art") == "Gewinde" and nenn is not None and m.get("nenn") is not None:
				if abs(nenn - m["nenn"]) < 1e-9:
					treffer.append((0, p))
			elif typ == "Messbereich" and m.get("pruefung") != "lehre" and m.get("nenn") is not None and nenn is not None:
				bis = pp.zahl(p.mass_bis)
				if bis is not None and nenn <= m["nenn"] <= bis:
					treffer.append((1 if m.get("passung") else 0, p))
		treffer.sort(key=lambda t: (t[0], t[1].art or "", t[1].name))
		if treffer:
			out[m["key"]] = [{
				"id": p.name, "text": " ".join(x for x in (p.art, p.mass, f"({p.inventarnr})" if p.inventarnr else "") if x),
				"faellig": bool(p.naechste_pruefung and getdate(p.naechste_pruefung) < heute),
			} for _r, p in treffer[:8]]
	return out


def lauf_ui(d):
	merkmale, klasse = _merkmale_des_laufs(d)
	spalten = _json(d.spalten, [])
	einzel, zeile, gesamt = _bewertung(merkmale, klasse, d.werte, len(spalten))
	pm = _json(d.pruefmittel, {})
	fb = _fb_kurz(d.fertigungsbauteil) or frappe._dict()
	plan = frappe.db.get_value("Pruefplan", d.pruefplan, ["zeichnung", "stil", "status"], as_dict=True) or frappe._dict()
	return {
		"id": d.name, "status": d.status, "ergebnis": d.ergebnis or "offen", "art": d.art, "stichprobe": bool(d.stichprobe),
		"pruefer": d.pruefer or "", "datum": _iso(d.datum), "spalten": spalten, "bemerkung": d.bemerkung or "", "fassung": d.fassung or 1,
		"vorgaenger": d.vorgaenger or "", "abgeschlossenVon": d.abgeschlossen_von or "", "abgeschlossenAm": _iso(d.abgeschlossen_am),
		"fbId": d.fertigungsbauteil, "auftragId": d.auftrag or "", "kundeName": d.kunde_name or "", "teilenummer": d.teilenummer or "",
		"name": fb.bezeichnung or "", "revision": d.revision or "", "menge": fb.menge or 0, "planId": d.pruefplan, "planStatus": plan.status or "",
		"zeichnung": _fuer_benutzer(plan.zeichnung), "stil": _stil(plan.stil), "allgKlasse": klasse, "merkmale": merkmale,
		"werte": [{"m": w.merkmal, "s": w.spalte, "w": w.wert if not w.gut else None, "g": w.gut or ""} for w in d.werte],
		"pruefmittel": pm, "pruefmittelInfo": _pruefmittel_ui(pm.values()), "vorschlaege": _pm_vorschlaege(merkmale) if d.status == "Offen" else {},
		"bewertung": {"einzel": einzel, "zeile": zeile, "gesamt": gesamt, "teile": _je_teil(einzel, len(spalten))},
		"material": material_angaben(d.fertigungsbauteil),
		"bericht": (frappe.db.get_value("File", {"attached_to_doctype": "Prueflauf", "attached_to_name": d.name, "file_name": _berichtname(d)}, "file_url") or "") if _darf_bericht() else "",
		"berichtErlaubt": _darf_bericht(),
	}


def _berichtname(d):
	return f"Prüfbericht {d.name}.pdf"


@frappe.whitelist(methods=["POST"])
def lauf_laden(id):
	nur_cnc()
	d = frappe.get_doc("Prueflauf", id)
	d.check_permission("read")
	return lauf_ui(d)


@frappe.whitelist(methods=["POST"])
def lauf_speichern(id, daten):
	"""Ändert Messwerte (nur die mitgeschickten: [{m, s, w, g}], w/g leer = löschen), Spalten, Prüfmittel und Kopfangaben
	eines offenen Prüflaufs."""
	nur_cnc()
	daten = json.loads(daten) if isinstance(daten, str) else (daten or {})
	d = frappe.get_doc("Prueflauf", id)
	d.check_permission("write")
	if d.status != "Offen":
		frappe.throw(_("Der Prüflauf ist abgeschlossen. Für Änderungen bitte eine neue Fassung anlegen."))
	merkmale, _klasse = _merkmale_des_laufs(d)
	keys = {m["key"]: m for m in merkmale}
	spalten = _json(d.spalten, [])
	if "spalten" in daten:
		neu = daten.get("spalten")
		if not isinstance(neu, list) or not neu or len(neu) > MAX_SPALTEN:
			frappe.throw(_("Zwischen 1 und {0} Spalten.").format(MAX_SPALTEN))
		spalten = [_text(s, 40, _("Spaltenname")) or str(i + 1) for i, s in enumerate(neu)]
		d.spalten = json.dumps(spalten)
		d.set("werte", [w for w in d.werte if w.spalte < len(spalten)])
	if "pruefmittel" in daten:
		pm = daten.get("pruefmittel") or {}
		if not isinstance(pm, dict):
			frappe.throw(_("Prüfmittel: ungültige Daten."))
		sauber = {}
		for k, v in pm.items():
			if k in keys and v:
				if not frappe.db.exists("Pruefmittel", v):
					frappe.throw(_("Das Prüfmittel {0} gibt es nicht.").format(v))
				sauber[k] = v
		d.pruefmittel = json.dumps(sauber)
	for feld, laenge in (("pruefer", 140), ("bemerkung", 2000)):
		if feld in daten:
			d.set(feld, _text(daten.get(feld), laenge, feld))
	if "datum" in daten:
		d.datum = getdate(daten.get("datum")) if daten.get("datum") else None
	if "art" in daten and daten.get("art") in ("Endprüfung", "Erstmuster", "Zwischenprüfung"):
		d.art = daten.get("art")
	if "stichprobe" in daten:
		d.stichprobe = 1 if daten.get("stichprobe") else 0
	werte = daten.get("werte") or []
	if not isinstance(werte, list) or len(werte) > MAX_MERKMALE * MAX_SPALTEN:
		frappe.throw(_("Messwerte: ungültige Daten."))
	je = {(w.merkmal, w.spalte): w for w in d.werte}
	weg = set()
	for x in werte:
		if not isinstance(x, dict):
			continue
		k, s = str(x.get("m") or ""), cint(x.get("s"))
		if k not in keys or not (0 <= s < len(spalten)):
			frappe.throw(_("Messwert für ein unbekanntes Merkmal oder eine unbekannte Spalte."))
		lehre = keys[k].get("pruefung") == "lehre"
		gut = str(x.get("g") or "")
		wert = None if lehre else _zahl(x.get("w"), _("Nr. {0}, {1}").format(keys[k].get("nr"), spalten[s]), 100000)
		if lehre and gut not in ("", "i.O.", "n.i.O."):
			frappe.throw(_("Lehre: nur i.O. oder n.i.O."))
		if (lehre and not gut) or (not lehre and wert is None):
			weg.add((k, s))
			continue
		z = je.get((k, s))
		if not z:
			z = d.append("werte", {"merkmal": k, "spalte": s})
			je[(k, s)] = z
		z.wert, z.gut = (0 if lehre else wert), (gut if lehre else "")
	if weg:
		d.set("werte", [w for w in d.werte if (w.merkmal, w.spalte) not in weg])
	merkmale2, klasse2 = _merkmale_des_laufs(d)
	d.ergebnis = pp.STATUS_TEXT[_bewertung(merkmale2, klasse2, d.werte, len(spalten))[2]]
	d.save()
	return lauf_ui(d)


@frappe.whitelist(methods=["POST"])
def lauf_abschliessen(id, trotzdem=0):
	"""Friert Merkmale und Toleranzen ein, legt das PDF ab. Mit offenen Werten nur mit `trotzdem`."""
	nur_cnc()
	from cnc_one.api import pruefbericht
	from cnc_one.logic import zeichnungsschutz

	zeichnungsschutz.pruefbericht_pruefen()
	d = frappe.get_doc("Prueflauf", id)
	d.check_permission("write")
	if d.status != "Offen":
		frappe.throw(_("Der Prüflauf ist schon abgeschlossen."))
	p = frappe.get_doc("Pruefplan", d.pruefplan)
	if p.status != "Freigegeben":
		frappe.throw(_("Der Prüfplan wurde geändert und ist nicht mehr freigegeben. Bitte zuerst wieder freigeben."))
	merkmale, klasse = _merkmale_des_laufs(d)
	spalten = _json(d.spalten, [])
	einzel, _z, gesamt = _bewertung(merkmale, klasse, d.werte, len(spalten))
	fehlend = sum(liste.count("offen") for liste in einzel.values())
	if fehlend and not cint(trotzdem):
		return {"offen": True, "fehlend": fehlend}
	for m in merkmale:  # eingefroren: mit den Grenzen und dem Toleranztext von heute
		m["grenzen"] = pp.grenzen(m, klasse)
		m["toleranzText"] = pp.toleranz_text(m, klasse)
	d.stand = json.dumps({"allgKlasse": klasse, "merkmale": merkmale, "planId": p.name, "planFreigegebenVon": p.freigegeben_von, "planFreigegebenAm": _iso(p.freigegeben_am), "zeichnung": p.zeichnung, "zeichnungSha256": p.zeichnung_sha256, "stil": _stil(p.stil)})
	d.status, d.ergebnis = "Abgeschlossen", pp.STATUS_TEXT[gesamt]
	d.abgeschlossen_von, d.abgeschlossen_am = get_fullname(frappe.session.user), now_datetime()
	d.save()
	pruefbericht.pdf_ablegen(d)
	return lauf_ui(d)


@frappe.whitelist(methods=["POST"])
def lauf_neue_fassung(id):
	"""Abgeschlossenen Prüflauf ändern: neue Fassung mit denselben Werten auf dem aktuellen Prüfplan; die alte bleibt als „Ersetzt“."""
	nur_cnc()
	alt = frappe.get_doc("Prueflauf", id)
	alt.check_permission("write")
	if alt.status != "Abgeschlossen":
		frappe.throw(_("Nur ein abgeschlossener Prüflauf bekommt eine neue Fassung."))
	neu = frappe.copy_doc(alt)
	neu.update({"status": "Offen", "stand": None, "abgeschlossen_von": "", "abgeschlossen_am": None, "fassung": (alt.fassung or 1) + 1, "vorgaenger": alt.name, "pruefer": get_fullname(frappe.session.user), "datum": nowdate()})
	neu.insert()
	frappe.db.set_value("Prueflauf", alt.name, "status", "Ersetzt")
	return lauf_ui(neu)


@frappe.whitelist(methods=["POST"])
def lauf_loeschen(id):
	"""Nur offene Prüfläufe (z. B. aus Versehen angelegt)."""
	nur_cnc()
	d = frappe.get_doc("Prueflauf", id)
	d.check_permission("write")
	if d.status != "Offen":
		frappe.throw(_("Abgeschlossene Prüfläufe bleiben erhalten."))
	if d.vorgaenger:
		frappe.db.set_value("Prueflauf", d.vorgaenger, "status", "Abgeschlossen")
	frappe.delete_doc("Prueflauf", d.name, ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def plaene():
	"""Alle Prüfpläne für QS → Prüfpläne (zuletzt geändert zuerst), mit Bauteil, Merkmalen und Prüfläufen."""
	nur_cnc()
	out = []
	for p in frappe.get_all("Pruefplan", fields=["name", "bauteil", "revision", "teilenummer", "status", "freigegeben_von", "freigegeben_am", "modified"], order_by="modified desc", limit=500):
		b = frappe.db.get_value("Bauteil", p.bauteil, ["bezeichnung", "kunde", "teilenummer"], as_dict=True) or frappe._dict()
		out.append({
			"id": p.name, "bauteilId": p.bauteil, "revision": p.revision or "", "teilenummer": p.teilenummer or b.teilenummer or "", "name": b.bezeichnung or "",
			"kundeName": (frappe.db.get_value("Kunde", b.kunde, "kundenname") or "") if b.kunde else "", "status": p.status or "Entwurf",
			"freigegebenVon": p.freigegeben_von or "", "freigegebenAm": _iso(p.freigegeben_am), "geaendert": _iso(p.modified),
			"merkmale": frappe.db.count("Pruefmerkmal", {"parent": p.name, "parenttype": "Pruefplan"}),
			"laeufe": frappe.db.count("Prueflauf", {"pruefplan": p.name, "status": ["!=", "Ersetzt"]}),
		})
	return out


@frappe.whitelist(methods=["POST"])
def laeufe():
	"""Alle Prüfläufe für QS → Prüfberichte (neueste zuerst)."""
	nur_cnc()
	return [{**lauf_kurz(l), "fbId": l.fertigungsbauteil, "teilenummer": l.teilenummer or "", "kundeName": l.kunde_name or "", "auftragId": l.auftrag or ""}
		for l in frappe.get_all("Prueflauf", fields=["name", "status", "ergebnis", "art", "datum", "pruefer", "fassung", "abgeschlossen_am", "fertigungsbauteil", "teilenummer", "kunde_name", "auftrag"], order_by="creation desc", limit=300)]
