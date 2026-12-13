"""QS-Modul: Prüfmittel und ihre Gliederung (Arten), Import aus Excel/CSV, Prüfberichte je Fertigungsbauteil.

Prüfberichte selbst (Ballons in der Zeichnung, Messwerte) folgen; hier schon, welche Fertigungsbauteile einen brauchen
(Einstellung am Kunden, in der Fertigung änderbar).
"""

import base64
import json

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from cnc_one.logic import qs

QS_ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Fertigung", "System Manager")
STATUS = ("Aktiv", "Gesperrt", "Ausgemustert")


def nur_qs():
	frappe.only_for(QS_ROLLEN)


def _iso(d):
	return str(d) if d else ""


def _datum(v):
	v = str(v or "").strip()
	if not v:
		return None
	try:
		return getdate(v)
	except Exception:
		frappe.throw(_("Ungültiges Datum: {0}").format(v))


# ----------------------------------------------------------------- Arten (Gliederung)
def art_ui(d):
	typ = d.masstyp or "Frei"
	return {
		"id": d.name, "bezeichnung": d.bezeichnung, "massHinweis": d.mass_hinweis or "", "reihenfolge": d.reihenfolge or 0, "aktiv": bool(d.aktiv),
		"masstyp": typ, "toleranzen": qs.toleranzen(typ, d.toleranzen), "toleranzenEigen": d.toleranzen or "",
	}


ART_FELDER = ["name", "bezeichnung", "mass_hinweis", "reihenfolge", "aktiv", "masstyp", "toleranzen"]


def _art(name):
	return frappe.db.get_value("Pruefmittelart", name, ART_FELDER, as_dict=True)


def standard_arten():
	"""Legt die Standard-Gliederung an, solange es noch keine Arten gibt."""
	if frappe.db.count("Pruefmittelart"):
		return
	for i, (name, beispiel, typ) in enumerate(qs.STANDARD_ARTEN):
		frappe.get_doc({"doctype": "Pruefmittelart", "bezeichnung": name, "mass_hinweis": beispiel, "masstyp": typ, "reihenfolge": (i + 1) * 10, "aktiv": 1}).insert(ignore_permissions=True)


@frappe.whitelist(methods=["POST"])
def arten():
	nur_qs()
	return [art_ui(d) for d in frappe.get_all("Pruefmittelart", fields=ART_FELDER, order_by="reihenfolge asc, bezeichnung asc")]


def art_sicherstellen(bezeichnung):
	"""Art zum Namen (gleich geschrieben oder nur anders groß/klein), sonst neu angelegt."""
	b = " ".join(str(bezeichnung or "").split())[:140]
	if not b:
		frappe.throw(_("Bitte die Art des Prüfmittels angeben."))
	vorhanden = frappe.db.get_value("Pruefmittelart", {"bezeichnung": b}, "name")
	if vorhanden:
		return vorhanden
	gleich = next((n for n in frappe.get_all("Pruefmittelart", pluck="name") if n.lower() == b.lower()), None)
	if gleich:
		return gleich
	letzte = frappe.db.sql("select max(reihenfolge) from `tabPruefmittelart`")[0][0] or 0
	return frappe.get_doc({"doctype": "Pruefmittelart", "bezeichnung": b, "masstyp": "Frei", "reihenfolge": letzte + 10, "aktiv": 1}).insert().name


@frappe.whitelist(methods=["POST"])
def art_speichern(daten):
	"""Art anlegen oder ändern (Umbenennen ändert alle Prüfmittel dieser Art mit)."""
	nur_qs()
	d = frappe.parse_json(daten) if isinstance(daten, str) else daten
	b = " ".join(str(d.get("bezeichnung") or "").split())[:140]
	if not b:
		frappe.throw(_("Bitte eine Bezeichnung angeben."))
	if d.get("id"):
		doc = frappe.get_doc("Pruefmittelart", d["id"])
		if b != doc.name:
			if frappe.db.exists("Pruefmittelart", b):
				frappe.throw(_("Die Art {0} gibt es schon.").format(b))
			frappe.rename_doc("Pruefmittelart", doc.name, b, force=True)
			doc = frappe.get_doc("Pruefmittelart", b)
		doc.bezeichnung = b
	else:
		if frappe.db.exists("Pruefmittelart", b):
			frappe.throw(_("Die Art {0} gibt es schon.").format(b))
		doc = frappe.new_doc("Pruefmittelart")
		doc.bezeichnung = b
	doc.mass_hinweis = " ".join(str(d.get("massHinweis") or "").split())[:140]
	doc.reihenfolge = int(d.get("reihenfolge") or 0)
	doc.aktiv = 1 if d.get("aktiv", True) else 0
	if d.get("masstyp") in qs.MASSTYPEN:
		doc.masstyp = d["masstyp"]
	# eigene Toleranzen: eine je Zeile, ohne Doppelte; gleich dem Standard = leer (folgt dann dem Standard)
	eigene = list(dict.fromkeys(" ".join(z.split()) for z in str(d.get("toleranzenEigen") or "").splitlines() if z.strip()))[:60]
	doc.toleranzen = "" if eigene == qs.toleranzen(doc.masstyp) else "\n".join(eigene)
	doc.save()
	return art_ui(doc)


@frappe.whitelist(methods=["POST"])
def art_loeschen(id):
	nur_qs()
	n = frappe.db.count("Pruefmittel", {"art": id})
	if n:
		frappe.throw(_("Die Art hat noch {0} Prüfmittel. Bitte erst diese umhängen oder die Art auf inaktiv setzen.").format(n))
	frappe.delete_doc("Pruefmittelart", id)
	return {"ok": True}


# ----------------------------------------------------------------- Prüfmittel
PM_FELDER = ["name", "art", "mass", "gewinde", "nennmass", "steigung", "mass_bis", "toleranz", "inventarnr", "lieferant", "datum", "naechste_pruefung", "status", "info"]


def pm_ui(d):
	return {
		"id": d.name, "art": d.art, "mass": d.mass or "", "gewinde": d.gewinde or "", "nennmass": d.nennmass or "", "steigung": d.steigung or "",
		"bis": d.mass_bis or "", "toleranz": d.toleranz or "", "inventarnr": d.inventarnr or "", "lieferant": d.lieferant or "",
		"datum": _iso(d.datum), "naechstePruefung": _iso(d.naechste_pruefung), "status": d.status or "Aktiv", "info": d.info or "",
	}


@frappe.whitelist(methods=["POST"])
def liste():
	nur_qs()
	standard_arten()
	return {
		"arten": arten(),
		"pruefmittel": [pm_ui(d) for d in frappe.get_all("Pruefmittel", fields=PM_FELDER, order_by="art asc, mass asc, creation asc", limit=0)],
		"lieferanten": lieferanten(),
		"masstypen": list(qs.MASSTYPEN), "gewindearten": list(qs.GEWINDEARTEN),
	}


def lieferanten():
	return [{"id": d.name, "name": d.lieferantenname or d.name, "leistung": d.leistung or ""} for d in frappe.get_all("Lieferant", fields=["name", "lieferantenname", "leistung"], order_by="lieferantenname asc", limit=0)]


def lieferant_finden(text):
	"""Lieferant zum Namen (genau oder ohne Groß/klein), sonst ''."""
	t = " ".join(str(text or "").split())
	if not t:
		return ""
	if frappe.db.exists("Lieferant", t):
		return t
	return next((x["id"] for x in lieferanten() if x["name"].lower() == t.lower() or x["id"].lower() == t.lower()), "")


@frappe.whitelist(methods=["POST"])
def lieferant_anlegen(name):
	"""Neuen Lieferanten direkt aus dem Prüfmittel-Dialog anlegen (nur Name; Rest später in den Stammdaten)."""
	nur_qs()
	n = " ".join(str(name or "").split())[:140]
	if not n:
		frappe.throw(_("Bitte einen Namen eingeben."))
	vorhanden = lieferant_finden(n)
	if vorhanden:
		return {"id": vorhanden, "name": frappe.db.get_value("Lieferant", vorhanden, "lieferantenname") or vorhanden, "neu": False}
	frappe.has_permission("Lieferant", "create", throw=True)
	d = frappe.get_doc({"doctype": "Lieferant", "lieferantenname": n}).insert()
	return {"id": d.name, "name": d.lieferantenname, "neu": True}


def _mass_setzen(doc, d, art):
	"""Maß aus Teilen: Nennmaß (Zahl), Toleranz aus der Auswahl der Art, Gewinde/Steigung, Messbereich; „Frei“ = Text."""
	typ = art.masstyp or "Frei"
	doc.gewinde = doc.nennmass = doc.steigung = doc.mass_bis = doc.toleranz = ""
	if typ == "Frei":
		doc.mass = qs.mass_text(typ, frei=d.get("mass"))
		return
	roh = {k: str(d.get(k) or "").strip() for k in ("nennmass", "steigung", "bis", "toleranz", "gewinde")}
	for k, name in (("nennmass", "Nennmaß" if typ != "Messbereich" else "von"), ("steigung", "Steigung"), ("bis", "bis")):
		if roh[k] and not qs.zahl_text(roh[k]):
			frappe.throw(_("{0}: „{1}“ ist keine Zahl (z. B. 10 oder 10,5).").format(name, roh[k]))
	nenn, stg, bis = qs.zahl_text(roh["nennmass"]), qs.zahl_text(roh["steigung"]), qs.zahl_text(roh["bis"])
	auswahl = qs.toleranzen(typ, art.toleranzen)
	tol = roh["toleranz"]
	if tol and auswahl and tol not in auswahl:
		frappe.throw(_("Die Toleranz {0} steht nicht in der Auswahl von {1}. Bitte unter QS → Gliederung ergänzen.").format(tol, art.name))
	if typ == "Messbereich" and not bis and nenn:
		frappe.throw(_("Bitte den Messbereich bis … angeben."))
	doc.nennmass, doc.toleranz = nenn, tol if typ != "Messbereich" else ""
	if typ.startswith("Gewinde"):
		doc.gewinde = roh["gewinde"] if roh["gewinde"] in qs.GEWINDEARTEN else "M"
		doc.steigung = stg
	if typ == "Messbereich":
		doc.mass_bis = bis
	doc.mass = qs.mass_text(typ, nenn, doc.toleranz, doc.steigung, doc.mass_bis, doc.gewinde)


def _setzen(doc, d):
	doc.art = art_sicherstellen(d.get("art"))
	_mass_setzen(doc, d, _art(doc.art))
	doc.inventarnr = " ".join(str(d.get("inventarnr") or "").split())[:140]
	lief = " ".join(str(d.get("lieferant") or "").split())
	doc.lieferant = lieferant_finden(lief) if lief else ""
	if lief and not doc.lieferant:
		frappe.throw(_("Den Lieferanten „{0}“ gibt es nicht. Bitte aus der Liste wählen oder neu anlegen.").format(lief))
	doc.datum = _datum(d.get("datum")) or getdate(nowdate())  # leer = heute
	doc.naechste_pruefung = _datum(d.get("naechstePruefung"))
	doc.status = d.get("status") if d.get("status") in STATUS else "Aktiv"
	doc.info = str(d.get("info") or "")[:2000]


MAX_NEU = 100


@frappe.whitelist(methods=["POST"])
def speichern(daten, anzahl=1, exemplare=None):
	"""Prüfmittel anlegen oder ändern. Neu: `exemplare` = Zeilen je Lieferant/Kennzeichnung
	[{lieferant, inventarnr, datum, naechstePruefung, anzahl}] (Art, Maß, Status, Info gelten für alle);
	ohne Zeilen `anzahl` gleiche. Liefert die gespeicherten."""
	nur_qs()
	d = frappe.parse_json(daten) if isinstance(daten, str) else daten
	if d.get("id"):
		doc = frappe.get_doc("Pruefmittel", d["id"])
		_setzen(doc, d)
		doc.save()
		return [pm_ui(doc)]
	exemplare = frappe.parse_json(exemplare) if isinstance(exemplare, str) else exemplare
	zeilen = []
	for e in exemplare or [{}]:
		n = max(1, int(frappe.utils.cint((e or {}).get("anzahl") or (anzahl if not exemplare else 1))))
		zeilen += [{**d, **{k: v for k, v in (e or {}).items() if k != "anzahl"}}] * n
	if len(zeilen) > MAX_NEU:
		frappe.throw(_("Höchstens {0} Prüfmittel auf einmal.").format(MAX_NEU))
	out = []
	for z in zeilen:
		doc = frappe.new_doc("Pruefmittel")
		_setzen(doc, z)
		doc.insert()
		out.append(pm_ui(doc))
	return out


@frappe.whitelist(methods=["POST"])
def loeschen(id):
	nur_qs()
	frappe.delete_doc("Pruefmittel", id)
	return {"ok": True}


# ----------------------------------------------------------------- Import aus Excel/CSV
@frappe.whitelist(methods=["POST"])
def import_lesen(dateiname, inhalt):
	"""Tabelle lesen: Kopfzeile, erkannte Zuordnung der Spalten und die ersten Zeilen für die Vorschau. `inhalt` Base64."""
	nur_qs()
	try:
		zeilen = qs.tabelle_lesen(dateiname or "", base64.b64decode(inhalt or ""))
	except ValueError as e:
		frappe.throw(str(e))
	except Exception:
		frappe.throw(_("Die Datei ließ sich nicht lesen. Ist es eine Excel-Tabelle (.xlsx) oder CSV?"))
	if not zeilen:
		frappe.throw(_("Die Tabelle ist leer."))
	kopf = qs._kopfzeile(zeilen)
	return {
		"kopfIndex": kopf,
		"spalten": [qs._text(v) or f"Spalte {i + 1}" for i, v in enumerate(zeilen[kopf])],
		"zuordnung": qs.spalten_erkennen(zeilen[kopf]),
		"zeilen": [[qs._text(v) if not hasattr(v, "isoformat") else qs.datum_deuten(v) for v in z] for z in zeilen[kopf + 1:][: qs.MAX_ZEILEN]],
		"anzahl": len(zeilen) - kopf - 1,
	}


@frappe.whitelist(methods=["POST"])
def import_anlegen(zeilen, zuordnung):
	"""Prüfmittel aus den Tabellenzeilen anlegen (Spalten laut `zuordnung` { feld: index }). Fehlende Arten werden
	angelegt, ein leeres Datum wird heute. Liefert { angelegt, neueArten, fehler: [{ zeile, text }] }."""
	nur_qs()
	zeilen = frappe.parse_json(zeilen) if isinstance(zeilen, str) else zeilen
	zuordnung = frappe.parse_json(zuordnung) if isinstance(zuordnung, str) else zuordnung
	zuordnung = {f: int(i) for f, i in (zuordnung or {}).items() if f in qs.FELDER and i not in (None, "", -1, "-1")}
	if "art" not in zuordnung:
		frappe.throw(_("Bitte die Spalte mit der Art des Prüfmittels zuordnen."))
	vorher = set(frappe.get_all("Pruefmittelart", pluck="name"))
	eintraege = qs.zeilen_deuten([[]] + list(zeilen or []), zuordnung, 0)
	angelegt, fehler, hinweise = 0, [], []
	for e in eintraege:
		if e["fehler"]:
			fehler.append({"zeile": e["zeile"], "text": e["fehler"]})
			continue
		try:
			daten = {k: e[k] for k in ("art", "mass", "inventarnr", "datum", "naechstePruefung", "status", "info")}
			daten["art"] = art_sicherstellen(e["art"])
			typ = _art(daten["art"]).masstyp or "Frei"
			if typ != "Frei" and e["mass"]:
				teile = qs.mass_deuten(e["mass"], typ)
				if teile["rest"]:
					raise frappe.ValidationError(_("Maß „{0}“ passt nicht zu {1} ({2})").format(e["mass"], daten["art"], typ))
				daten.update(teile)
			# Lieferant nur aus den Stammdaten; unbekannte Namen landen in der Info
			lief = lieferant_finden(e["lieferant"]) if e["lieferant"] else ""
			if e["lieferant"] and not lief:
				daten["info"] = "\n".join(x for x in (daten["info"], f"Lieferant laut Liste: {e['lieferant']}") if x)
				hinweise.append({"zeile": e["zeile"], "text": f"Lieferant „{e['lieferant']}“ nicht in den Stammdaten – steht in der Info"})
			daten["lieferant"] = lief
			angelegt += len(speichern(daten, e["anzahl"]))
		except frappe.ValidationError as ex:
			frappe.clear_messages()
			fehler.append({"zeile": e["zeile"], "text": frappe.utils.strip_html(str(ex))[:200]})
	neue = sorted(set(frappe.get_all("Pruefmittelart", pluck="name")) - vorher)
	return {"angelegt": angelegt, "neueArten": neue, "fehler": fehler, "hinweise": hinweise}


# ----------------------------------------------------------------- Prüfberichte (vorbereitet)
@frappe.whitelist(methods=["POST"])
def pruefberichte():
	"""Fertigungsbauteile, die einen Prüfbericht brauchen (Kennzeichen in der Fertigung, aus der Einstellung des Kunden)."""
	nur_qs()
	from cnc_one.api.home import _bild_fb

	kunden = {}
	out = []
	from cnc_one.api.pruefplan import _plan_finden, charge_text, material_angaben

	# gekennzeichnete Fertigungsbauteile und alle, für die schon ein Prüflauf angelegt wurde
	mit_lauf = frappe.get_all("Prueflauf", pluck="fertigungsbauteil", distinct=True, limit=1000)
	for d in frappe.get_all(
		"Fertigungsbauteil", or_filters={"pruefbericht": 1, "name": ["in", mit_lauf or ["-"]]},
		fields=["name", "pruefbericht", "auftrag", "auftragsposition_key", "bauteil", "revision", "material", "kunde", "kunde_name", "bezeichnung", "teilenummer", "menge", "status", "termin", "fertig_bis", "kunden_serialnr", "serien_von", "serien_bis"],
		order_by="creation desc", limit=500,
	):
		if d.kunde not in kunden:
			kunden[d.kunde] = frappe.db.get_value("Kunde", d.kunde, ["pruefbericht", "pruefumfang", "pruefbericht_hinweis"], as_dict=True) or {}
		k = kunden[d.kunde]
		lauf = frappe.get_all("Prueflauf", filters={"fertigungsbauteil": d.name, "status": ["!=", "Ersetzt"]}, fields=["name", "status", "ergebnis"], order_by="creation desc", limit=1)
		mat = material_angaben(d.name)
		plan = _plan_finden(d.bauteil, d.revision) if d.bauteil else None
		out.append({
			"id": d.name, "auftragId": d.auftrag, "kundeName": d.kunde_name or "", "name": d.bezeichnung or "", "teilenummer": d.teilenummer or "",
			"material": d.material or "", "vorschaubild": _bild_fb(d), "menge": d.menge or 0, "status": d.status, "termin": _iso(d.fertig_bis or d.termin),
			"kundenSerialnr": d.kunden_serialnr or "", "pruefumfang": k.get("pruefumfang") or "", "hinweis": k.get("pruefbericht_hinweis") or "",
			"lauf": {"id": lauf[0].name, "status": lauf[0].status, "ergebnis": lauf[0].ergebnis or "offen"} if lauf else None,
			"bauteilId": d.bauteil or "", "revision": d.revision or "", "werkstoff": mat["werkstoff"], "rohteil": mat["rohteil"],
			"chargen": [{**c, "text": charge_text(c)} for c in mat["chargen"]], "bestellnr": mat["bestellnr"], "einkaeufer": mat["einkaeufer"],
			"pruefberichtNoetig": bool(d.get("pruefbericht")), "kundeJedes": k.get("pruefbericht") == "Jedes Fertigungsbauteil",
			"plan": {"id": plan, "status": frappe.db.get_value("Pruefplan", plan, "status"), "merkmale": frappe.db.count("Pruefmerkmal", {"parent": plan})} if plan else None,
		})
	return out


def pruefbericht_nachziehen(kunde):
	"""Kunde steht (neu) auf „Jedes Fertigungsbauteil“: seine noch nicht fertigen Fertigungsbauteile bekommen das Kennzeichen
	auch, nicht nur die künftig angelegten. Liefert die Anzahl."""
	namen = frappe.get_all("Fertigungsbauteil", filters={"kunde": kunde, "pruefbericht": 0, "status": ["in", ["Offen", "In Fertigung"]]}, pluck="name")
	for n in namen:
		frappe.db.set_value("Fertigungsbauteil", n, "pruefbericht", 1, update_modified=False)
	return len(namen)


@frappe.whitelist(methods=["POST"])
def pruefbericht_setzen(id, wert):
	"""Kennzeichen „Prüfbericht erforderlich“ an einem Fertigungsbauteil (für Kunden „bei Bedarf“)."""
	frappe.only_for(QS_ROLLEN)
	frappe.db.set_value("Fertigungsbauteil", id, "pruefbericht", 1 if frappe.utils.cint(wert) else 0)
	return {"id": id, "pruefbericht": bool(frappe.utils.cint(wert))}
