"""Revisionen von Zeichnungen und Modellen: je Kunde angelernte Regel für die Revision im Dateinamen und die Bereiche der
Zeichnung, die beim Revisionsvergleich nicht als Änderung zählen (Schriftfeld, Revisionstabelle). Der Vergleich selbst
läuft im Browser (frontend/src/lib/zeichnungsvergleich.js, modellvergleich.js)."""

import re

import frappe
from frappe import _
from frappe.utils import now_datetime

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


# ----------------------------------------------------------------- alte Stände von Hand (Altbestand, übernommene Firma)
def rang(a, b):
	"""Reihenfolge zweier Revisionen wie revisionVergleichen in lib/revision.js: <0, wenn a älter ist, 0 gleich, None nicht
	vergleichbar. Ohne Index ist am ältesten, Ziffern kommen vor Buchstaben."""
	x, y = (re.sub(r"^(REV|IDX|INDEX)[\s._-]*", "", str(w or "").strip().upper()) for w in (a, b))
	if x == y:
		return 0
	if x in ("", "-"):
		return -1
	if y in ("", "-"):
		return 1

	def art(w):
		return 0 if re.fullmatch(r"[0-9]+", w) else 1 if re.fullmatch(r"[A-Z]+", w) else 2

	if 2 in (art(x), art(y)):
		return None
	if art(x) != art(y):
		return art(x) - art(y)
	if art(x) == 0:
		return int(x) - int(y)
	return len(x) - len(y) or (-1 if x < y else 1)


def _bauteil_schreiben(name):
	from cnc_one.logic.zeichnungsschutz import nur_buero

	nur_cnc()
	nur_buero()
	if not name or not frappe.db.exists("Bauteil", name):
		frappe.throw(_("Das Bauteil gibt es nicht."))
	doc = frappe.get_doc("Bauteil", name)
	doc.check_permission("write")
	return doc


def _alte_datei(url, bauteil, endungen, was):
	url = str(url or "").strip()
	if not url:
		return ""
	if not url.lower().endswith(endungen):
		frappe.throw(_("Als {0} geht nur {1}.").format(was, " / ".join(endungen)))
	if not frappe.db.exists("File", {"file_url": url, "attached_to_doctype": "Bauteil", "attached_to_name": bauteil}):
		frappe.throw(_("Die Datei {0} ist nicht am Bauteil hochgeladen.").format(url.split("/")[-1]))
	return url


def _vorhandene(url, feld, doc):
	"""Liegt dieselbe Datei (gleicher Inhalt) schon an einer Revision des Bauteils, deren Adresse, sonst `url`."""
	inhalt = frappe.db.get_value("File", {"file_url": url}, "content_hash")
	bekannt = [doc.get(feld)] + [z.get(feld) for z in reversed(doc.revisionen)]
	return next((u for u in bekannt if u and inhalt and frappe.db.get_value("File", {"file_url": u}, "content_hash") == inhalt), url)


def _antwort(doc, **mehr):
	from cnc_one.api.bauteil import revisionen_ui

	return {
		"bauteil": doc.name, "revision": doc.revision or "", "revisionen": revisionen_ui(doc), "zeichnung": doc.zeichnung or "", "stepDatei": doc.step_datei or "",
		"vorschaubild": doc.vorschaubild or "", "frueher": {"gefertigt": bool(doc.frueher_gefertigt), "notiz": doc.frueher_notiz or ""}, **mehr,
	}


@frappe.whitelist(methods=["POST"])
def alter_stand_speichern(bauteil, revision="", zeichnung="", step_datei="", gefertigt=0, notiz=""):
	"""Alten Stand eines Bauteils von Hand einfügen (Zeichnung und/oder Modell vorher am Bauteil hochgeladen).

	Er wird vor der aktuellen Revision eingeordnet und macht sie nie zur alten: was zuletzt aus Angebot oder Bestellung kam,
	bleibt aktuell. Hat das Bauteil sonst nichts (oder nur ältere von Hand eingefügte Stände), ist der eingefügte Stand der
	aktuelle. Sind die Dateien genau die der aktuellen Revision, entsteht keine zweite Zeile (`unveraendert`)."""
	from cnc_one.api import bauteil as api

	doc = _bauteil_schreiben(bauteil)
	rev = str(revision or "").strip()[:20]
	neu = {"zeichnung": _alte_datei(zeichnung, bauteil, (".pdf",), _("Zeichnung")), "step_datei": _alte_datei(step_datei, bauteil, (".step", ".stp"), _("3D-Modell"))}
	neu = {k: _vorhandene(v, k, doc) for k, v in neu.items() if v}
	if not neu:
		frappe.throw(_("Bitte eine Zeichnung (PDF) oder ein 3D-Modell (STEP) einfügen."))
	gefertigt, notiz = 1 if frappe.utils.cint(gefertigt) else 0, str(notiz or "").strip()[:140]
	zeilen = list(doc.revisionen)
	gleich = lambda z: api._rev(z.revision) == api._rev(rev)  # noqa: E731
	if not zeilen and (doc.revision or doc.zeichnung or doc.step_datei):
		zeilen.append(doc.append("revisionen", {"revision": doc.revision, **{f: doc.get(f) for f in api.DATEIFELDER}, "datum": now_datetime()}))
	aktuelle = [z for z in zeilen if api._rev(z.revision) == api._rev(doc.revision)]
	letzte = aktuelle[-1] if aktuelle else None

	unveraendert = bool(letzte and gleich(letzte) and all((letzte.get(f) or "") == url for f, url in neu.items()))
	ergaenzt = None if unveraendert else next((z for z in zeilen if z.von_hand and gleich(z) and all((z.get(f) or "") in ("", url) for f, url in neu.items())), None)
	if unveraendert or ergaenzt:
		zeile = letzte if unveraendert else ergaenzt
		zeile.update(neu)
		if gefertigt:
			zeile.gefertigt = 1
		zeile.notiz = notiz or zeile.notiz
	else:
		zeile = doc.append("revisionen", {"revision": rev, **neu, "datum": now_datetime(), "von_hand": 1, "gefertigt": gefertigt, "notiz": notiz})
		if not zeilen:
			doc.revision = rev
		elif aktuelle and all(z.von_hand for z in aktuelle) and (rang(rev, doc.revision) or 0) > 0 and not api.revision_verwendet(bauteil, doc.revision):
			doc.revision = rev  # bisher nur alte Stände: der neueste davon ist der aktuelle
		else:
			vor = next((i for i, z in enumerate(zeilen) if gleich(z)), None)
			if vor is None:
				vor = next((i for i, z in enumerate(zeilen) if (rang(z.revision, rev) or 0) > 0), len(zeilen))
			if aktuelle:
				vor = min(vor, zeilen.index(aktuelle[0]))
			doc.revisionen.remove(zeile)
			doc.revisionen.insert(vor, zeile)
			for i, z in enumerate(doc.revisionen, 1):
				z.idx = i
	api.felder_aus_aktueller(doc)
	if gefertigt:
		doc.frueher_gefertigt = 1
		if not doc.frueher_notiz:
			doc.frueher_notiz = " · ".join(x for x in (rev and f"Rev. {rev}", notiz) if x)[:140]
	doc.save()
	return _antwort(doc, zeile=zeile.name, unveraendert=unveraendert)


@frappe.whitelist(methods=["POST"])
def alter_stand_entfernen(bauteil, zeile):
	"""Einen von Hand eingefügten Stand wieder herausnehmen. Die Dateien bleiben im Dokumentenarchiv."""
	from cnc_one.api import bauteil as api

	doc = _bauteil_schreiben(bauteil)
	z = next((x for x in doc.revisionen if x.name == zeile), None)
	if not z or not z.von_hand:
		frappe.throw(_("Entfernen lassen sich nur von Hand eingefügte Stände."))
	andere = [x for x in doc.revisionen if x is not z and api._rev(x.revision) == api._rev(z.revision)]
	if not andere and api.revision_verwendet(bauteil, z.revision):
		frappe.throw(_("Revision {0} wird in Angeboten, Aufträgen oder der Fertigung gebraucht.").format(z.revision or "–"))
	war_aktuell = not andere and api._rev(z.revision) == api._rev(doc.revision)
	doc.remove(z)
	if war_aktuell:
		doc.revision = doc.revisionen[-1].revision if doc.revisionen else ""
		if not doc.revisionen:
			doc.zeichnung = doc.step_datei = ""
	api.felder_aus_aktueller(doc)
	doc.save()
	return _antwort(doc)
