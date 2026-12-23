"""CNC-Programme je Arbeitsgang: am Arbeitsplan des Bauteils (Quelle) und am Fertigungsbauteil.

Regeln und Datenmodell stehen in logic/programm.py. Programme liegen nur am Doctype „CNC Programm“, nie am Bauteil, am
Angebot oder an einer Mail. Deshalb tauchen sie in keiner Anhang-Auswahl und in keinem Register auf.
"""

import hashlib
import os

import frappe
from frappe import _
from frappe.utils import cint, get_files_path, now_datetime

from cnc_one.logic import programm as regel
from cnc_one.logic import werkzeuge as leser
from cnc_one.logic.daten import iso

ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Fertigung", "System Manager")
EINSTELLEN = ("CNC Admin", "System Manager")
ZUORDNUNG = "CNC Programm Zuordnung"
FELDER = ["name", "programm", "bauteil", "fertigungsbauteil", "ag_id", "arbeitsgang", "revision", "art", "pruefen", "aus_revision", "geprueft_von", "geprueft_am", "seit", "seit_von", "bis", "bis_von", "grund", "creation"]


def _nur_cnc():
	frappe.only_for(ROLLEN)


# ----------------------------------------------------------------- Einstellungen
def einstellungen_lesen():
	werte = frappe.db.get_singles_dict("Fertigung Einstellungen")
	endungen, _schlecht = regel.endungen_bereinigt(werte.get("programm_endungen") or "")
	return {"endungen": endungen or list(regel.STANDARD_ENDUNGEN), "maxMb": min(_grenze_mb(), cint(werte.get("programm_max_mb")) or regel.STANDARD_MAX_MB)}


def _grenze_mb():
	"""Mehr nimmt der Server beim Hochladen nicht an."""
	from frappe.core.api.file import get_max_file_size

	return max(1, int(get_max_file_size() / 1048576))


@frappe.whitelist(methods=["POST"])
def einstellungen():
	_nur_cnc()
	return {**einstellungen_lesen(), "standard": list(regel.STANDARD_ENDUNGEN), "grenzeMb": _grenze_mb(), "darf": bool(set(frappe.get_roles()) & set(EINSTELLEN))}


@frappe.whitelist(methods=["POST"])
def einstellungen_speichern(endungen, max_mb):
	"""Erlaubte Endungen und Größe. Dokumente, Bilder, Modelle und ausführbare Dateien lassen sich nicht erlauben."""
	frappe.only_for(EINSTELLEN)
	gut, schlecht = regel.endungen_bereinigt(endungen)
	if schlecht:
		frappe.throw(_("Diese Endungen gehen nicht für CNC-Programme: {0}").format(", ".join("." + x for x in schlecht)))
	if not gut:
		frappe.throw(_("Bitte mindestens eine Endung angeben."))
	frappe.db.set_single_value("Fertigung Einstellungen", "programm_endungen", ", ".join(gut))
	frappe.db.set_single_value("Fertigung Einstellungen", "programm_max_mb", max(1, min(_grenze_mb(), cint(max_mb) or regel.STANDARD_MAX_MB)))
	return einstellungen()


# ----------------------------------------------------------------- Ziel: Bauteil oder Fertigungsbauteil
def _ziel(bauteil="", fb="", schreiben=False):
	"""Der Ort, an dem Programme hängen: { bauteil, fb, revision, ags: [(id, name)], maschinen }. Beim Schreiben wird die
	Zeile gesperrt, damit zwei gleichzeitige Uploads keine Version doppelt vergeben."""
	if fb:
		doc = frappe.get_doc("Fertigungsbauteil", fb, for_update=schreiben)
		ags = doc.arbeitsgaenge
		revision = doc.revision or _revision_beim_start(doc)
		if schreiben and doc.bauteil:
			frappe.db.get_value("Bauteil", doc.bauteil, "name", for_update=True)
		name = doc.bauteil or ""
	elif bauteil:
		doc = frappe.get_doc("Bauteil", bauteil, for_update=schreiben)
		ags, revision, name = doc.arbeitsplan, doc.revision or "", doc.name
	else:
		frappe.throw(_("Bitte ein Bauteil oder Fertigungsbauteil angeben."))
	doc.check_permission("write" if schreiben else "read")
	return frappe._dict(bauteil=name, fb=fb or "", revision=revision, ags=[(a.ag_id or a.name, a.bezeichnung or "") for a in ags], maschinen={(a.ag_id or a.name): a.maschine or None for a in ags})


def _revision_beim_start(fb):
	"""Fertigungsbauteil ohne eigene Revision: die Revision, die galt, als die ersten Programme dazukamen. Die aktuelle
	des Bauteils wäre falsch, sobald es danach eine neue Revision gibt (der Stand für A käme ungeprüft nach B)."""
	erste = frappe.get_all(ZUORDNUNG, filters={"fertigungsbauteil": fb.name}, fields=["revision"], order_by="seit asc, creation asc", limit=1)
	if erste:
		return erste[0].revision or ""
	return (frappe.db.get_value("Bauteil", fb.bauteil, "revision") if fb.bauteil else "") or ""


def _ag_name(z, ag_id):
	for i, n in z.ags:
		if i == ag_id:
			return n
	frappe.throw(_("Diesen Arbeitsgang gibt es nicht (mehr). Bitte die Seite neu laden, am Bauteil zuerst speichern."))


def _zeilen(z):
	"""Alle Zuordnungen am Ziel (auch beendete), mit den Angaben der Programmversion."""
	filter_ = {"fertigungsbauteil": z.fb} if z.fb else {"bauteil": z.bauteil, "fertigungsbauteil": ["is", "not set"]}
	return _mit_programm(frappe.get_all(ZUORDNUNG, filters=filter_, fields=FELDER, order_by="seit asc, creation asc"))


def _mit_programm(zeilen):
	namen = list({r.programm for r in zeilen})
	progs = {p.name: p for p in frappe.get_all("CNC Programm", filters={"name": ["in", namen]}, fields=["name", "dateiname", "version", "gruppe", "groesse", "sha256", "bemerkung", "revision", "hochgeladen_von", "hochgeladen_am", "fertigungsbauteil", "maschine", "angaben"])} if namen else {}
	for r in zeilen:
		p = progs[r.programm]
		r.update({"dateiname": p.dateiname, "version": p.version, "gruppe": p.gruppe, "p": p})
	return zeilen


def _wirksam(z, zeilen, ag_id):
	"""(offene Zeilen des Arbeitsgangs, eigene). Am Fertigungsbauteil gibt es nur einen Stand, am Bauteil je Revision."""
	am_ag = [r for r in zeilen if r.ag_id == ag_id]
	if z.fb:
		return [r for r in am_ag if not r.bis], True
	return regel.wirksam(am_ag, z.revision)


def _name(user):
	return frappe.utils.get_fullname(user) if user else ""


def _zeit(wert):
	return iso(wert) if wert else ""


def _eintrag(r, eigene=True):
	p = r.p
	return {
		"id": r.name, "programm": p.name, "gruppe": p.gruppe, "name": p.dateiname, "version": p.version, "art": r.art,
		"groesse": p.groesse or 0, "pruefwert": (p.sha256 or "")[:12], "bemerkung": p.bemerkung or "",
		"von": _name(p.hochgeladen_von), "am": _zeit(p.hochgeladen_am), "seit": _zeit(r.seit), "seitVon": _name(r.seit_von),
		"pruefen": bool(r.pruefen) or not eigene, "ausRevision": (r.aus_revision if eigene else r.revision) or "",
		"angaben": frappe.parse_json(p.angaben) if p.get("angaben") else None,
		"geprueftVon": _name(r.geprueft_von) if eigene else "", "geprueftAm": _zeit(r.geprueft_am) if eigene else "",
	}


def _sortiert(zeilen):
	return sorted(zeilen, key=lambda r: (r.art == regel.RUESTBLATT, r.art != "Hauptprogramm", (r.dateiname or "").lower(), str(r.creation)))


# ----------------------------------------------------------------- Werkzeuge
def _auslesen(daten, dateiname):
	"""Werkzeuge einer Datei. Ein Fehler beim Lesen darf das Anhängen nie verhindern; die Liste gilt dann als unbekannt."""
	try:
		return leser.lesen(daten, regel.endung(dateiname))
	except Exception:
		frappe.log_error(title="CNC-Programm: Werkzeuge nicht lesbar")
		return {"leser": leser.LESER, "dialekt": "", "gelesen": False, "werkzeuge": [], "heisst": [], "ruft": [], "hinweise": [_("Die Werkzeuge ließen sich nicht auslesen.")]}


def _werkzeuge_laden(programme):
	"""{ Programmversion: Ergebnis des Lesers }. Fehlt es oder stammt es von einem älteren Leser, wird neu gelesen."""
	namen = list(set(programme))
	out = {}
	for p in frappe.get_all("CNC Programm", filters={"name": ["in", namen]}, fields=["name", "dateiname", "werkzeuge"]) if namen else []:
		ergebnis = frappe.parse_json(p.werkzeuge) if p.werkzeuge else None
		if not ergebnis or ergebnis.get("leser") != leser.LESER:
			try:
				daten = inhalt(p.name)[1]
			except (frappe.ValidationError, OSError):
				# Datei fehlt oder wurde verändert: nicht speichern, der Fehler soll beim Herunterladen sichtbar bleiben
				frappe.clear_last_message()
				ergebnis = {"dialekt": "", "gelesen": False, "werkzeuge": [], "heisst": [], "ruft": [], "hinweise": [_("Die Datei fehlt oder ist beschädigt, Werkzeuge unbekannt.")]}
			else:
				ergebnis = _auslesen(daten, p.dateiname)
				frappe.db.set_value("CNC Programm", p.name, "werkzeuge", frappe.as_json(ergebnis, indent=None), update_modified=False)
		out[p.name] = ergebnis
	return out


# ----------------------------------------------------------------- Lesen
def _zuordnung_zum_bauteil(z, zeilen, b, b_zeilen):
	"""{ ag_id der Fertigung: ag_id am Bauteil }, Hinweis ist dasselbe Programm an beiden."""
	hinweise = {(r.ag_id, s.ag_id) for r in zeilen for s in b_zeilen if r.gruppe == s.gruppe}
	return regel.ags_zuordnen(z.ags, b.ags, hinweise)


def _bauteil_ziel(z):
	"""Das Bauteil zur Fertigung, in der gefertigten Revision."""
	b = _ziel_roh(z.bauteil)
	b.revision = z.revision
	return b


def _ziel_roh(bauteil):
	doc = frappe.get_doc("Bauteil", bauteil)
	return frappe._dict(bauteil=doc.name, fb="", revision=doc.revision or "", ags=[(a.ag_id or a.name, a.bezeichnung or "") for a in doc.arbeitsplan], maschinen={(a.ag_id or a.name): a.maschine or None for a in doc.arbeitsplan})


def stand(z):
	"""Programme je Arbeitsgang; in der Fertigung dazu der Vergleich mit dem Bauteil."""
	zeilen = _zeilen(z)
	ids = [i for i, _n in z.ags]
	ags = {}
	for i in ids:
		offen, eigene = _wirksam(z, zeilen, i)
		ags[i] = {"programme": [_eintrag(r, eigene) for r in _sortiert(offen)], "verlauf": len([r for r in zeilen if r.ag_id == i])}
	# Programme, deren Arbeitsgang aus dem Plan verschwunden ist: bleiben sichtbar und lassen sich neu zuordnen
	ohne = []
	for i in dict.fromkeys(r.ag_id for r in zeilen if r.ag_id not in ids):
		offen, eigene = _wirksam(z, zeilen, i)
		ohne += [{**_eintrag(r, eigene), "arbeitsgang": r.arbeitsgang or ""} for r in _sortiert(offen)]
	out = {"bauteil": z.bauteil, "fb": z.fb, "revision": z.revision, "ags": ags, "ohneArbeitsgang": ohne, "amBauteil": [], **einstellungen_lesen()}
	nc = {i: [e for e in ag["programme"] if e["art"] != regel.RUESTBLATT] for i, ag in ags.items()}
	gelesen = _werkzeuge_laden([e["programm"] for liste in nc.values() for e in liste])
	for i, ag in ags.items():
		for e in nc[i]:
			e["dialekt"] = gelesen[e["programm"]]["dialekt"]
		ag["werkzeuge"] = leser.zusammenfassen([(e["name"], gelesen[e["programm"]]) for e in nc[i]])
	if z.fb and z.bauteil:
		_mit_bauteil_vergleichen(z, zeilen, out)
	return out


def _mit_bauteil_vergleichen(z, zeilen, out):
	b = _bauteil_ziel(z)
	b_zeilen = _zeilen(b)
	paare = _zuordnung_zum_bauteil(z, zeilen, b, b_zeilen)
	for i, ag in out["ags"].items():
		hier = {r.name: r for r in _wirksam(z, zeilen, i)[0]}
		ziel = paare.get(i)
		dort, eigene = _wirksam(b, b_zeilen, ziel) if ziel else ([], True)
		vergleich, nur_dort = regel.vergleichen(list(hier.values()), dort)
		partner = {h.name: p for h, p in vergleich}
		for e in ag["programme"]:
			p = partner.get(e["id"])
			e["amBauteil"] = "fehlt" if not p else "gleich" if p.programm == e["programm"] else "anders"
			e["versionAmBauteil"] = p.version if p else None
		ag["nurAmBauteil"] = [_eintrag(r, eigene) for r in _sortiert(nur_dort)]
		ag["hatPlanAg"] = bool(ziel)
		ag["abweichend"] = bool(nur_dort) or any(e["amBauteil"] != "gleich" for e in ag["programme"])
	# Arbeitsgänge am Bauteil mit Programmen, die hier keinem Arbeitsgang sicher entsprechen
	for nr, (i, name) in enumerate(b.ags, start=1):
		if i in paare.values():
			continue
		offen, eigene = _wirksam(b, b_zeilen, i)
		if offen:
			out["amBauteil"].append({"agId": i, "nr": nr, "arbeitsgang": name, "programme": [_eintrag(r, eigene) for r in _sortiert(offen)]})


@frappe.whitelist(methods=["POST"])
def fuer(bauteil="", fb=""):
	"""Programme aller Arbeitsgänge eines Bauteils (aktuelle Revision) oder Fertigungsbauteils."""
	_nur_cnc()
	return stand(_ziel(bauteil, fb))


@frappe.whitelist(methods=["POST"])
def verlauf(ag_id, bauteil="", fb=""):
	"""Alle Stände der Programme eines Arbeitsgangs: jede Version mit wer/wann und wo sie von wann bis wann galt (am
	Bauteil und in jeder Fertigung)."""
	_nur_cnc()
	z = _ziel(bauteil, fb)
	gruppen = list({r.gruppe for r in _zeilen(z) if r.ag_id == ag_id})
	if not gruppen:
		return []
	progs = frappe.get_all("CNC Programm", filters={"gruppe": ["in", gruppen]}, fields=["name", "dateiname", "version", "gruppe", "groesse", "sha256", "bemerkung", "revision", "hochgeladen_von", "hochgeladen_am", "fertigungsbauteil", "maschine"], order_by="dateiname asc, version desc")
	orte = {}
	for r in frappe.get_all(ZUORDNUNG, filters={"programm": ["in", [p.name for p in progs]]}, fields=FELDER, order_by="seit desc, creation desc"):
		orte.setdefault(r.programm, []).append({
			"fb": r.fertigungsbauteil or "", "revision": r.revision or "", "seit": _zeit(r.seit), "seitVon": _name(r.seit_von),
			"bis": _zeit(r.bis), "bisVon": _name(r.bis_von), "grund": r.grund or "",
			"hier": (r.fertigungsbauteil or "") == z.fb and r.ag_id == ag_id,
		})
	aktiv = {p["programm"] for p in (stand(z)["ags"].get(ag_id) or {"programme": []})["programme"]}
	return [{
		"programm": p.name, "gruppe": p.gruppe, "name": p.dateiname, "version": p.version, "groesse": p.groesse or 0, "pruefwert": (p.sha256 or "")[:12],
		"revision": p.revision or "", "bemerkung": p.bemerkung or "", "von": _name(p.hochgeladen_von), "am": _zeit(p.hochgeladen_am),
		"inFertigung": p.fertigungsbauteil or "", "maschine": p.maschine or "", "aktiv": p.name in aktiv, "orte": orte.get(p.name, []),
	} for p in progs]


def zahl_je_fb():
	"""{ Fertigungsbauteil: { anzahl, pruefen } } für die Karten der Übersicht, eine Abfrage je Anfrage."""
	if not hasattr(frappe.local, "cnc_programm_zahl"):
		zeilen = frappe.get_all(ZUORDNUNG, filters={"fertigungsbauteil": ["is", "set"], "bis": ["is", "not set"], "art": ["!=", regel.RUESTBLATT]}, fields=["fertigungsbauteil", "pruefen"]) if frappe.db.table_exists(ZUORDNUNG) else []
		out = {}
		for r in zeilen:
			e = out.setdefault(r.fertigungsbauteil, {"anzahl": 0, "pruefen": 0})
			e["anzahl"] += 1
			e["pruefen"] += 1 if r.pruefen else 0
		frappe.local.cnc_programm_zahl = out
	return frappe.local.cnc_programm_zahl


# ----------------------------------------------------------------- Herunterladen
def inhalt(programm):
	"""Die Bytes der Datei, genau wie hochgeladen; stimmt der Prüfwert nicht, wird nichts ausgeliefert."""
	p = frappe.get_doc("CNC Programm", programm)
	datei = frappe.db.get_value("File", {"file_url": p.datei, "attached_to_doctype": "CNC Programm", "attached_to_name": p.name}, "name")
	if not datei:
		frappe.throw(_("Die Datei zu {0} fehlt.").format(p.dateiname))
	datei = frappe.get_doc("File", datei)
	if not datei.is_downloadable():
		frappe.throw(_("Dafür fehlt dir das Recht."), frappe.PermissionError)
	with open(datei.get_full_path(), "rb") as f:
		daten = f.read()
	if hashlib.sha256(daten).hexdigest() != p.sha256:
		frappe.throw(_("Die Datei {0} wurde auf dem Server verändert (Prüfwert stimmt nicht). Bitte nicht verwenden.").format(p.dateiname), title=_("Programm beschädigt"))
	return p, daten


@frappe.whitelist(methods=["GET"])
def herunterladen(id):
	_nur_cnc()
	p, daten = inhalt(id)
	frappe.local.response.filename = p.dateiname
	frappe.local.response.filecontent = daten
	frappe.local.response.type = "download"


@frappe.whitelist(methods=["GET"])
def ansehen(id):
	"""Rüstblatt direkt im Browser zeigen (Bild oder PDF). CNC-Programme gibt es hier nicht, nur zum Herunterladen."""
	_nur_cnc()
	p, daten = inhalt(id)
	if not regel.ist_ruestblatt(p.dateiname):
		frappe.throw(_("Das ist kein Rüstblatt."))
	e = regel.endung(p.dateiname)
	frappe.local.response.filename = f"{p.name}.{e}"
	frappe.local.response.filecontent = daten
	frappe.local.response.content_type = regel.RUESTBLATT_ENDUNGEN[e][1]
	frappe.local.response.display_content_as = "inline"
	frappe.local.response.type = "download"


# ----------------------------------------------------------------- Zuordnungen schreiben
def _beenden(r, grund):
	frappe.db.set_value(ZUORDNUNG, r.name, {"bis": now_datetime(), "bis_von": frappe.session.user, "grund": grund[:140]})


def _zuordnen(z, ag_id, ag_name, programm, art, pruefen=0, aus_revision="", geprueft=None):
	doc = frappe.get_doc({
		"doctype": ZUORDNUNG, "programm": programm, "bauteil": z.bauteil or None, "fertigungsbauteil": z.fb or None,
		"ag_id": ag_id, "arbeitsgang": ag_name, "revision": z.revision, "art": art, "pruefen": 1 if pruefen else 0, "aus_revision": aus_revision or "",
		"geprueft_von": geprueft[0] if geprueft else None, "geprueft_am": geprueft[1] if geprueft else None,
		"seit": now_datetime(), "seit_von": frappe.session.user,
	}).insert(ignore_permissions=True)
	if hasattr(frappe.local, "cnc_programm_zahl"):
		del frappe.local.cnc_programm_zahl
	return doc.name


def _uebernehmen(z, ag_id, ag_name, quelle, eigene):
	"""Zeilen eines anderen Stands hierher kopieren. Was dort noch zu prüfen war oder aus einer anderen Revision stammt,
	bleibt es hier auch. Liefert { alte Zuordnung: neue }."""
	return {r.name: _zuordnen(
		z, ag_id, ag_name, r.programm, r.art, pruefen=r.pruefen or not eigene,
		aus_revision=r.aus_revision if eigene else r.revision, geprueft=(r.geprueft_von, r.geprueft_am) if eigene and r.geprueft_von else None,
	) for r in quelle}


def _eigener_stand(z, ag_id):
	"""Vor einer Änderung am Bauteil: gilt für diese Revision noch der Stand einer anderen, wird er erst übernommen. Der
	Stand der anderen Revision bleibt so, wie er ist. Liefert { alte Zuordnung: neue }."""
	if z.fb:
		return {}
	offen, eigene = _wirksam(z, _zeilen(z), ag_id)
	return {} if eigene else _uebernehmen(z, ag_id, _ag_name(z, ag_id), offen, False)


def _laden(zuordnung, ag_pflicht=True):
	"""Zuordnung zum Ändern: (Ziel, Zeile). Gehört sie zu einer anderen Revision als der aktuellen, gilt die Änderung für
	den übernommenen Stand der aktuellen Revision."""
	r = frappe.db.get_value(ZUORDNUNG, zuordnung, FELDER, as_dict=True)
	if not r or r.bis:
		frappe.throw(_("Dieser Stand ist nicht mehr aktuell. Bitte die Seite neu laden."))
	z = _ziel("" if r.fertigungsbauteil else r.bauteil, r.fertigungsbauteil, schreiben=True)
	if ag_pflicht or any(i == r.ag_id for i, _n in z.ags):
		neu = _eigener_stand(z, r.ag_id).get(zuordnung)
		if neu:
			r = frappe.db.get_value(ZUORDNUNG, neu, FELDER, as_dict=True)
	return z, _mit_programm([r])[0]


def _original_pruefen(name, daten):
	"""Rüstblätter sieht die Fertigung. Eine Originalzeichnung des Kunden darf nicht auf diesem Weg dorthin kommen."""
	from cnc_one.logic import zeichnungsschutz

	for f in frappe.get_all("File", filters={"content_hash": hashlib.md5(daten, usedforsecurity=False).hexdigest(), "is_folder": 0}, fields=["file_url", "attached_to_doctype"]):
		if zeichnungsschutz.ist_original(f.file_url, f):
			frappe.throw(_("„{0}“ ist eine Originaldatei des Kunden. Rüstblätter sieht auch die Fertigung, deshalb bitte die geschwärzte Zeichnung oder ein eigenes Bild nehmen.").format(name), title=_("Rüstblatt nicht angenommen"))


def ablegen(z, ag_id, name, daten, art="", ersetzt="", bemerkung="", angaben=None):
	"""Datei an den Arbeitsgang hängen. Gleicher Dateiname (oder `ersetzt`) = neue Version desselben Programms. Derselbe
	Inhalt legt keine neue Version an. Liefert { name, version, ergebnis: neu | version | unveraendert }."""
	ag_name = _ag_name(z, ag_id)
	e = einstellungen_lesen()
	name = regel.dateiname_sauber(name)
	blatt = regel.ist_ruestblatt(name)
	fehler = regel.ruestblatt_pruefen(name, daten, e["maxMb"]) if blatt else regel.datei_pruefen(name, daten, e["endungen"], e["maxMb"])
	if fehler:
		frappe.throw(fehler, title=_("Rüstblatt nicht angenommen") if blatt else _("Programm nicht angenommen"))
	if blatt:
		_original_pruefen(name, daten)
	neu = _eigener_stand(z, ag_id)
	zeilen = [r for r in _zeilen(z) if r.ag_id == ag_id]
	offen = [r for r in _wirksam(z, zeilen, ag_id)[0]]
	if ersetzt:
		vorher = next((r for r in offen if r.name == neu.get(ersetzt, ersetzt)), None)
		if not vorher:
			frappe.throw(_("Das Programm, das ersetzt werden soll, ist nicht mehr aktuell. Bitte die Seite neu laden."))
		if blatt != (vorher.art == regel.RUESTBLATT):
			frappe.throw(_("Ein Rüstblatt kann kein CNC-Programm ersetzen und umgekehrt."))
	else:
		vorher = next((r for r in offen if r.dateiname.lower() == name.lower()), None)
	gruppe = vorher.gruppe if vorher else _gruppe_finden(z, zeilen, ag_id, name)
	sha = hashlib.sha256(daten).hexdigest()
	if vorher and vorher.p.sha256 == sha and vorher.dateiname == name:
		return {"name": name, "version": vorher.version, "ergebnis": "unveraendert"}
	p = frappe.db.get_value("CNC Programm", {"gruppe": gruppe, "sha256": sha, "dateiname": name}, ["name", "version"], as_dict=True) or _version_anlegen(z, ag_id, ag_name, gruppe, name, daten, sha, bemerkung, angaben)
	if vorher:
		_beenden(vorher, _("ersetzt durch {0} Version {1}").format(name, p.version))
	art = regel.RUESTBLATT if blatt else vorher.art if vorher else art if art in ("Hauptprogramm", "Unterprogramm") else regel.art_vorschlag(name, any(r.art == "Hauptprogramm" for r in offen))
	_zuordnen(z, ag_id, ag_name, p.name, art)
	return {"name": name, "version": p.version, "ergebnis": "version" if vorher else "neu"}


def _gruppe_finden(z, zeilen, ag_id, name):
	"""Gab es das Programm hier schon einmal (entfernt), oder gibt es das gleichnamige am Bauteil? Dann ist es dasselbe."""
	frueher = next((r for r in reversed(zeilen) if r.dateiname.lower() == name.lower()), None)
	if not frueher and z.fb and z.bauteil:
		b = _bauteil_ziel(z)
		b_zeilen = _zeilen(b)
		ziel = _zuordnung_zum_bauteil(z, _zeilen(z), b, b_zeilen).get(ag_id)
		frueher = next((r for r in reversed(b_zeilen) if ziel and r.ag_id == ziel and r.dateiname.lower() == name.lower()), None)
	return frueher.gruppe if frueher else frappe.generate_hash(length=12)


def _version_anlegen(z, ag_id, ag_name, gruppe, name, daten, sha, bemerkung, angaben=None):
	version = cint(frappe.db.get_value("CNC Programm", {"gruppe": gruppe}, "version", order_by="version desc")) + 1
	p = frappe.get_doc({
		"doctype": "CNC Programm", "dateiname": name, "version": version, "gruppe": gruppe, "bauteil": z.bauteil or None, "revision": z.revision,
		"arbeitsgang": ag_name, "maschine": z.maschinen.get(ag_id), "fertigungsbauteil": z.fb or None, "groesse": len(daten), "sha256": sha,
		"werkzeuge": None if regel.ist_ruestblatt(name) else frappe.as_json(_auslesen(daten, name), indent=None), "angaben": frappe.as_json(angaben, indent=None) if angaben else None,
		"bemerkung": (bemerkung or "").strip()[:500], "hochgeladen_von": frappe.session.user, "hochgeladen_am": now_datetime(),
	}).insert(ignore_permissions=True)
	p.db_set("datei", _datei_schreiben(p.name, name, daten), update_modified=False)
	return p


def _datei_schreiben(programm, name, daten):
	"""Schreibt die Bytes selbst auf die Platte. Frappes `save_file` liest Textdateien als Text und schreibt sie als UTF-8
	zurück, Umlaute in Kommentaren wären verändert. Außerdem legt Frappe gleiche Inhalte zusammen; ein Programm, das auch
	an einer Kundenmail hing, teilte sich dann die Adresse mit ihr und wäre für die Fertigung gesperrt. Der eigene
	`content_hash` verhindert das."""
	kennung = frappe.generate_hash(length=10)
	datei = f"{programm}_{kennung}.{regel.endung(name)}"
	pfad = get_files_path(datei, is_private=1)

	def wegwerfen():
		if os.path.exists(pfad):
			os.remove(pfad)

	frappe.db.after_rollback.add(wegwerfen)
	with open(pfad, "xb") as f:
		f.write(daten)
		os.fsync(f.fileno())
	doc = frappe.get_doc({
		"doctype": "File", "file_name": name, "file_url": f"/private/files/{datei}", "is_private": 1, "file_size": len(daten),
		"content_hash": f"programm-{kennung}", "attached_to_doctype": "CNC Programm", "attached_to_name": programm, "attached_to_field": "datei",
	})
	doc.flags.copy_from_existing_file = True
	doc.insert(ignore_permissions=True)
	return doc.file_url


@frappe.whitelist(methods=["POST"])
def hochladen(ag_id, bauteil="", fb="", art="", ersetzt="", bemerkung=""):
	"""Eine Datei (multipart, Feld `file`) an einen Arbeitsgang hängen."""
	_nur_cnc()
	datei = (frappe.request.files if frappe.request else {}).get("file")
	if not datei:
		frappe.throw(_("Es ist keine Datei angekommen."))
	z = _ziel(bauteil, fb, schreiben=True)
	ergebnis = ablegen(z, ag_id, datei.filename, datei.stream.read(), art, ersetzt, bemerkung)
	return {"ergebnis": ergebnis, "stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def entfernen(zuordnung):
	"""Programm vom Arbeitsgang nehmen. Die Datei und alle früheren Stände bleiben im Verlauf."""
	_nur_cnc()
	z, r = _laden(zuordnung, ag_pflicht=False)
	_beenden(r, _("entfernt"))
	return {"stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def art_setzen(zuordnung, art):
	_nur_cnc()
	if art not in ("Hauptprogramm", "Unterprogramm"):
		frappe.throw(_("Unbekannte Art {0}.").format(art))
	z, r = _laden(zuordnung)
	if r.art == regel.RUESTBLATT:
		frappe.throw(_("Ein Rüstblatt lässt sich nicht zum Programm machen."))
	frappe.db.set_value(ZUORDNUNG, r.name, "art", art)
	return {"stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def geprueft(zuordnung):
	"""Programm aus einer anderen Revision passt auch für diese: wer und wann wird festgehalten."""
	_nur_cnc()
	z, r = _laden(zuordnung)
	frappe.db.set_value(ZUORDNUNG, r.name, {"pruefen": 0, "geprueft_von": frappe.session.user, "geprueft_am": now_datetime()})
	return {"stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def version_verwenden(ag_id, programm, bauteil="", fb=""):
	"""Einen früheren Stand wieder verwenden: er ersetzt die jetzige Version desselben Programms."""
	_nur_cnc()
	z = _ziel(bauteil, fb, schreiben=True)
	ag_name = _ag_name(z, ag_id)
	_eigener_stand(z, ag_id)
	zeilen = [r for r in _zeilen(z) if r.ag_id == ag_id]
	p = frappe.db.get_value("CNC Programm", programm, ["name", "gruppe", "dateiname", "version", "revision"], as_dict=True)
	frueher = [r for r in zeilen if p and r.gruppe == p.gruppe]
	if not frueher:
		frappe.throw(_("Dieses Programm gehört nicht zu diesem Arbeitsgang."))
	jetzt = next((r for r in _wirksam(z, zeilen, ag_id)[0] if r.gruppe == p.gruppe), None)
	if jetzt and jetzt.programm == p.name:
		return {"stand": stand(z)}
	if jetzt:
		_beenden(jetzt, _("ersetzt durch {0} Version {1}").format(p.dateiname, p.version))
	anders = regel.rev(p.revision) != regel.rev(z.revision)
	_zuordnen(z, ag_id, ag_name, p.name, (jetzt or frueher[-1]).art, pruefen=anders, aus_revision=p.revision if anders else "")
	return {"stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def umhaengen(zuordnung, ag_id):
	"""Programm, dessen Arbeitsgang aus dem Plan verschwunden ist, an einen anderen Arbeitsgang hängen."""
	_nur_cnc()
	z, r = _laden(zuordnung, ag_pflicht=False)
	ag_name = _ag_name(z, ag_id)
	_eigener_stand(z, ag_id)
	anders = not z.fb and regel.rev(r.revision) != regel.rev(z.revision)
	_beenden(r, _("umgehängt zu {0}").format(ag_name))
	_zuordnen(z, ag_id, ag_name, r.programm, r.art, pruefen=r.pruefen or anders, aus_revision=r.revision if anders else r.aus_revision)
	return {"stand": stand(z)}


# ----------------------------------------------------------------- Bauteil <-> Fertigung
def an_fertigung(fb, plan):
	"""Neues Fertigungsbauteil: Programme vom Bauteil übernehmen (bestellte Revision). `plan` sind die Arbeitsgänge des
	Auftrags in derselben Reihenfolge wie am Fertigungsbauteil; sie tragen oft noch die Ids des Bauteils."""
	if not fb.bauteil or not frappe.db.table_exists(ZUORDNUNG):
		return
	z = _ziel("", fb.name)
	b = _bauteil_ziel(z)
	b_zeilen = _zeilen(b)
	if not b_zeilen:
		return
	plan_ags = [(str(a.get("id") or f"plan-{n}"), a.get("name") or "") for n, a in enumerate(plan)]
	nummer = {i: n for n, (i, _name_) in enumerate(plan_ags)}
	for b_ag, p_ag in regel.ags_zuordnen(b.ags, plan_ags).items():
		ag_id, ag_name = z.ags[nummer[p_ag]]
		offen, eigene = _wirksam(b, b_zeilen, b_ag)
		_uebernehmen(z, ag_id, ag_name, offen, eigene)


def _abgleichen(ziel, ag_id, quelle, quelle_eigene, grund):
	"""Der Arbeitsgang `ag_id` am Ziel bekommt genau die Programme der Quelle. Unveränderte bleiben stehen."""
	ag_name = _ag_name(ziel, ag_id)
	_eigener_stand(ziel, ag_id)
	offen, _e = _wirksam(ziel, _zeilen(ziel), ag_id)
	paare, nur_ziel = regel.vergleichen(quelle, offen)
	geaendert = 0
	for q, vorhanden in paare:
		if vorhanden and vorhanden.programm == q.programm:
			if vorhanden.art != q.art:
				frappe.db.set_value(ZUORDNUNG, vorhanden.name, "art", q.art)
			# Prüfung für die Revision gilt auch am anderen Ort
			if vorhanden.pruefen and quelle_eigene and not q.pruefen:
				frappe.db.set_value(ZUORDNUNG, vorhanden.name, {"pruefen": 0, "geprueft_von": q.geprueft_von, "geprueft_am": q.geprueft_am})
			continue
		if vorhanden:
			_beenden(vorhanden, grund)
		_uebernehmen(ziel, ag_id, ag_name, [q], quelle_eigene)
		geaendert += 1
	for r in nur_ziel:
		_beenden(r, grund)
	return {"geaendert": geaendert, "entfernt": len(nur_ziel)}


def _fertigung_und_bauteil(fb):
	z = _ziel("", fb, schreiben=True)
	if not z.bauteil:
		frappe.throw(_("Zu diesem Fertigungsbauteil gibt es kein Bauteil in den Stammdaten."))
	return z, _bauteil_ziel(z)


@frappe.whitelist(methods=["POST"])
def ans_bauteil(fb, ag_id):
	"""Stand dieses Arbeitsgangs aus der Fertigung ans Bauteil übernehmen (gefertigte Revision, gilt für künftige Aufträge)."""
	_nur_cnc()
	z, b = _fertigung_und_bauteil(fb)
	zeilen = _zeilen(z)
	ziel = _zuordnung_zum_bauteil(z, zeilen, b, _zeilen(b)).get(ag_id)
	if not ziel:
		frappe.throw(_("Dieser Arbeitsgang steht so nicht im Arbeitsplan des Bauteils. Bitte zuerst oben den Arbeitsplan „Am Bauteil speichern“."))
	offen = _wirksam(z, zeilen, ag_id)[0]
	if not offen:
		frappe.throw(_("An diesem Arbeitsgang hängt kein Programm."))
	ergebnis = _abgleichen(b, ziel, offen, True, _("Stand aus {0} übernommen").format(fb))
	return {"ergebnis": ergebnis, "stand": stand(z)}


@frappe.whitelist(methods=["POST"])
def vom_bauteil(fb, ag_id, von_ag=""):
	"""Den jetzigen Stand des Bauteils in die Fertigung holen. `von_ag`: Arbeitsgang am Bauteil, wenn er sich nicht
	eindeutig zuordnen lässt (z. B. „Fräsen“ gibt es dort zweimal)."""
	_nur_cnc()
	z, b = _fertigung_und_bauteil(fb)
	b_zeilen = _zeilen(b)
	quelle = von_ag or _zuordnung_zum_bauteil(z, _zeilen(z), b, b_zeilen).get(ag_id)
	offen, eigene = _wirksam(b, b_zeilen, quelle) if quelle else ([], True)
	if not offen:
		frappe.throw(_("Am Bauteil gibt es für diesen Arbeitsgang kein Programm."))
	ergebnis = _abgleichen(z, ag_id, offen, eigene, _("Stand vom Bauteil geholt"))
	return {"ergebnis": ergebnis, "stand": stand(z)}


def offene_fertigungen(bauteil, revision):
	"""Fertigungsbauteile dieses Bauteils, die noch nicht fertig sind und zur Revision gehören."""
	namen = frappe.get_all("Fertigungsbauteil", filters={"bauteil": bauteil, "status": ["!=", "Fertig"]}, pluck="name", order_by="creation asc") if bauteil else []
	return [n for n in namen if regel.rev(_ziel("", n).revision) == regel.rev(revision)]


def verteilen(ag_id, name, daten, bauteil="", fb="", revision=None, angaben=None, bemerkung="", ag_name=""):
	"""Datei aus Fusion ablegen: am Arbeitsplan des Bauteils (gilt für künftige Aufträge) und in den offenen Fertigungen.

	- Die verknüpfte Fertigung bekommt sie auch, wenn der Arbeitsgang schon läuft (Korrektur an der Maschine), aber nicht
	  mehr, wenn er fertig ist: was gefertigt wurde, bleibt mit seinem Programm stehen.
	- Andere offene Fertigungen nur, wenn der Arbeitsgang dort noch nicht begonnen hat.
	Liefert { ergebnis, orte: [Text], ausgelassen: [Text] }."""
	start = _ziel(bauteil, fb, schreiben=True)
	if ag_name and not any(i == ag_id for i, _n in start.ags):
		# Beim Speichern des Arbeitsplans bekommen die Arbeitsgänge am Bauteil neue Ids: dann über den eindeutigen Namen
		gleich = [i for i, n in start.ags if regel.rev(n) == regel.rev(ag_name)]
		ag_id = gleich[0] if len(gleich) == 1 else ag_id
	_ag_name(start, ag_id)
	if revision is not None and regel.rev(revision) != regel.rev(start.revision):
		frappe.throw(_("Das Modell in Fusion gehört zu Revision {0}, in CNC One gilt Revision {1}. Bitte das aktuelle Modell öffnen oder in Fusion neu verknüpfen.").format(revision or "–", start.revision or "–"), title=_("Andere Revision"))
	orte, ausgelassen, ergebnis = [], [], None
	zeilen = _zeilen(start)
	b = _bauteil_ziel(start) if start.bauteil else None
	b_zeilen = _zeilen(b) if b else []
	b_ag = ag_id if not start.fb else _zuordnung_zum_bauteil(start, zeilen, b, b_zeilen).get(ag_id) if b else None
	# Ziele bestimmen, bevor geschrieben wird (die Zuordnung der Arbeitsgänge stützt sich auf den jetzigen Stand)
	ziele = []
	for n in dict.fromkeys(([start.fb] if start.fb else []) + offene_fertigungen(start.bauteil, start.revision)):
		z = start if n == start.fb else _ziel("", n, schreiben=True)
		ag = ag_id if n == start.fb else (_zuordnung_zum_bauteil(z, _zeilen(z), b, b_zeilen) if b_ag else {})
		if n != start.fb:
			ag = next((f for f, p in ag.items() if p == b_ag), None)
		if not ag:
			ausgelassen.append(_("{0}: Arbeitsgang nicht eindeutig").format(n))
			continue
		s = frappe.db.get_value("Fertigungsarbeitsgang", {"parent": n, "parenttype": "Fertigungsbauteil", "ag_id": ag}, ["status", "gebucht"], as_dict=True) or frappe._dict()
		if s.status == "Fertig":
			ausgelassen.append(_("{0}: Arbeitsgang schon fertig").format(n))
		elif n != start.fb and (s.status == "Läuft" or cint(s.gebucht)):
			ausgelassen.append(_("{0}: Arbeitsgang läuft schon, dort bei Bedarf „Vom Bauteil holen“").format(n))
		else:
			ziele.append((n, z, ag))
	if b_ag:
		ergebnis = ablegen(b, b_ag, name, daten, bemerkung=bemerkung, angaben=angaben)
		orte.append(_("Bauteil"))
	for n, z, ag in ziele:
		r = ablegen(z, ag, name, daten, bemerkung=bemerkung, angaben=angaben)
		ergebnis = ergebnis or r
		orte.append(n)
	if not orte:
		frappe.throw(_("„{0}“ wurde nicht abgelegt. {1}").format(name, "; ".join(ausgelassen)))
	return {"ergebnis": ergebnis, "orte": orte, "ausgelassen": ausgelassen}


# ----------------------------------------------------------------- Aufrufe aus anderen Modulen
def arbeitsgang_entfernt(fb, ag_id):
	"""Arbeitsgang in der Fertigung gelöscht: die Programme gelten dort nicht mehr, der Verlauf bleibt."""
	for r in frappe.get_all(ZUORDNUNG, filters={"fertigungsbauteil": fb, "ag_id": ag_id, "bis": ["is", "not set"]}, fields=["name"]):
		_beenden(r, _("Arbeitsgang entfernt"))


def fertigung_geloescht(fb):
	"""Fertigungsbauteil ohne Buchungen gelöscht (Position entfallen). Frappe vergibt die letzte Nummer danach neu, die
	Zuordnungen dürfen nicht am nächsten Bauteil mit dieser Nummer auftauchen."""
	if frappe.db.table_exists(ZUORDNUNG):
		frappe.db.delete(ZUORDNUNG, {"fertigungsbauteil": fb})


def plan_abgleichen(doc):
	"""Nach dem Speichern eines Bauteils: Wird der Arbeitsplan ersetzt, bekommen die Arbeitsgänge oft neue Ids. Die
	Programme ziehen mit um, wo der Arbeitsgang eindeutig wiederzufinden ist; sonst bleiben sie als „ohne Arbeitsgang“
	sichtbar. `frappe.flags.programm_hinweise`: [(alte Id, neue Id)] aus der Fertigung (dasselbe Programm an beiden)."""
	vorher = doc.get_doc_before_save()
	if not vorher or not frappe.db.table_exists(ZUORDNUNG):
		return
	alt = [(a.ag_id or a.name, a.bezeichnung or "") for a in vorher.arbeitsplan]
	neu = [(a.ag_id or a.name, a.bezeichnung or "") for a in doc.arbeitsplan]
	if alt == neu:
		return
	zeilen = frappe.get_all(ZUORDNUNG, filters={"bauteil": doc.name, "fertigungsbauteil": ["is", "not set"]}, fields=["name", "ag_id", "arbeitsgang"])
	if not zeilen:
		return
	paare = regel.ags_zuordnen(alt, neu, frappe.flags.programm_hinweise or ())
	namen = dict(neu)
	for r in zeilen:
		ziel = paare.get(r.ag_id)
		if ziel and (ziel != r.ag_id or namen[ziel] != (r.arbeitsgang or "")):
			frappe.db.set_value(ZUORDNUNG, r.name, {"ag_id": ziel, "arbeitsgang": namen[ziel]}, update_modified=False)


def hinweise_aus_fertigung(fb):
	"""[(ag_id am Bauteil, ag_id in der Fertigung)], bevor der Plan der Fertigung ans Bauteil geht (der bringt die Ids der
	Fertigung mit)."""
	z = _ziel("", fb)
	if not z.bauteil or not frappe.db.table_exists(ZUORDNUNG):
		return []
	b = _bauteil_ziel(z)
	return [(b_ag, f_ag) for f_ag, b_ag in _zuordnung_zum_bauteil(z, _zeilen(z), b, _zeilen(b)).items()]
