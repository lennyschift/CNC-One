"""STEP-Modelle direkt in Fusion öffnen.

Im Browser darf eine Seite kein Programm auf dem PC starten. Deshalb läuft in Fusion ein kleines Add-in (CNC One, Dateien
unter public/fusion/CNCOne), das alle zwei Sekunden fragt, ob etwas zu öffnen ist:

1. Im 3D-Viewer „In Fusion öffnen“ → `oeffnen` merkt sich das Modell für den angemeldeten Benutzer (2 Minuten), mit
   dem eingeblendeten Rohteil (Quader oder Rundmaterial in Modellkoordinaten).
2. Das Add-in holt mit `abholen` die wartenden Modelle, lädt sie mit `datei` und öffnet sie in Fusion als neue Konstruktion:
   Komponente mit dem Dateinamen, dazu die Komponente „Rohteil …“ deckungsgleich.

Zurück aus Fusion: Das geöffnete Modell weiß, zu welchem Bauteil bzw. Fertigungsbauteil es gehört (`ziel` am Auftrag). Das
Add-in fragt mit `ziele` nach den Arbeitsgängen und schickt mit `senden` das fertige CNC-Programm und das Rüstblatt (Bild
der Aufspannung) an den Arbeitsgang; verteilt wird in api/programm.py (`verteilen`). Hat das Bauteil noch keinen eigenen
Arbeitsgang, bietet `ziele` den Arbeitsplan aus dem Angebot oder die Arbeitsgangarten an; `plan_anlegen` legt ihn an.

Schlüssel: Jeder PC bekommt beim Einrichten einen eigenen Fusion-Schlüssel (Doctype „Fusion Zugang“). Er gilt nur für
`abholen`, `datei` (nur Modelle, die gerade an Fusion geschickt wurden), `ziele`, `plan_anlegen` (nur wo es noch keinen
eigenen Arbeitsgang gibt), `senden` und `fassung`, nicht für den Rest des ERP, und lässt sich je PC sperren. Gespeichert wird nur sein Fingerabdruck
(SHA-256); den Schlüssel selbst sieht der Benutzer einmal im Einrichtungsbefehl, danach steht er nur auf dem PC."""

import hashlib
import json
import math
import secrets
import time
import uuid

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from cnc_one.api import programm
from cnc_one.api.stamm import arbeitsgang_zeile, nur_cnc
from cnc_one.logic import programm as regel

WARTEN_SEK = 120  # so lange wartet ein Modell auf Fusion
VERBUNDEN_SEK = 15  # so lange gilt Fusion nach der letzten Abfrage als verbunden
FREI_SEK = 600  # so lange darf das Add-in ein abgeholtes Modell laden
ZULETZT_SPEICHERN_SEK = 300  # „zuletzt verbunden“ in der Datenbank höchstens alle 5 Minuten nachführen
ENDUNGEN = (".step", ".stp")
KOPF = "X-CNCOne-Key"
PRAEFIX = "cnc1_"
MAX_MM = 100000  # Plausibilitätsgrenze fürs Rohteil (mm)


def _schluessel(art, user=None):
	return f"cnc_one:fusion:{art}:{user or frappe.session.user}"


def fingerabdruck(schluessel):
	return hashlib.sha256((schluessel or "").encode()).hexdigest()


def _datei_doc(url):
	"""Der Dateieintrag zur Adresse, den der Benutzer lesen darf (dieselbe Datei kann an mehreren Belegen hängen)."""
	url = (url or "").strip()
	if not url.lower().endswith(ENDUNGEN):
		frappe.throw(_("In Fusion öffnen lassen sich nur STEP-Modelle (.step, .stp)."))
	for name in frappe.get_all("File", filters={"file_url": url, "is_folder": 0}, pluck="name"):
		f = frappe.get_doc("File", name)
		if frappe.has_permission("File", "read", doc=f):
			return f
	frappe.throw(_("Das Modell gibt es nicht oder du darfst es nicht sehen."), frappe.PermissionError)


def _zugang_pruefen():
	"""Für Aufrufe des Add-ins: Fusion-Schlüssel aus dem Kopf prüfen und als dessen Benutzer weiterarbeiten.
	Nur die Aufrufe ganz unten kennen den Schlüssel; eine Anmeldung im ERP ist damit nicht möglich."""
	roh = (frappe.get_request_header(KOPF) or "").strip()
	if not roh.startswith(PRAEFIX):
		raise frappe.AuthenticationError
	z = frappe.db.get_value("Fusion Zugang", {"schluessel_hash": fingerabdruck(roh)}, ["name", "benutzer", "zuletzt"], as_dict=True)
	if not z or not frappe.db.get_value("User", z.benutzer, "enabled"):
		raise frappe.AuthenticationError
	frappe.set_user(z.benutzer)
	nur_cnc()
	jetzt = time.time()
	frappe.cache.set_value(_schluessel("gesehen"), str(jetzt), expires_in_sec=86400 * 30)
	frappe.cache.set_value(f"cnc_one:fusion:zugang:{z.name}", str(jetzt), expires_in_sec=86400 * 30)
	if not z.zuletzt or (now_datetime() - get_datetime(z.zuletzt)).total_seconds() > ZULETZT_SPEICHERN_SEK:
		frappe.db.set_value("Fusion Zugang", z.name, "zuletzt", now_datetime(), update_modified=False)
	return z


def _ziel_daten(z):
	"""Bauteil oder Fertigungsbauteil fürs Add-in: nur Nummer, Name, Revision und die eigenen Arbeitsgänge."""
	dt, name = ("Fertigungsbauteil", z.fb) if z.fb else ("Bauteil", z.bauteil)
	t = frappe.db.get_value(dt, name, ["teilenummer", "bezeichnung"], as_dict=True)
	doc = frappe.get_doc(dt, name)
	zeilen = doc.arbeitsgaenge if z.fb else doc.arbeitsplan
	ags = [{"id": a.ag_id or a.name, "nr": n, "name": a.bezeichnung or "", "maschine": a.maschine or ""} for n, a in enumerate(zeilen, start=1) if (a.typ or "Intern") == "Intern"]
	return {"bauteil": z.bauteil or "", "fb": z.fb or "", "revision": z.revision or "", "teilenummer": t.teilenummer or "", "bezeichnung": t.bezeichnung or "", "ags": ags}


def _plan_aus_angebot(bauteil):
	"""Der zuletzt kalkulierte Arbeitsplan des Bauteils (Workbench), wenn er eigene Arbeitsgänge hat, sonst []."""
	zeilen = frappe.db.sql(
		"""select ap.kalkulation from `tabAngebotsposition` ap join `tabAngebot` a on a.name = ap.parent
		where ap.bauteil = %s order by a.creation desc, ap.idx desc""", (bauteil,))
	for (roh,) in zeilen:
		plan = [a for a in (frappe.parse_json(roh) or {}).get("arbeitsgaenge") or [] if a.get("name")] if roh else []
		if any(a.get("typ") != "fremd" for a in plan) and all(a.get("id") for a in plan):
			return plan
	return []


def _eigene_arten():
	"""Arbeitsgangarten, an die ein CNC-Programm gehören kann; Fräsen und Drehen zuerst."""
	namen = frappe.get_all("Arbeitsgangart", filters={"aktiv": 1, "typ": "Intern", "serie": 0}, pluck="bezeichnung", order_by="creation asc")
	return sorted(namen, key=lambda n: not any(x in n.lower() for x in ("fräs", "dreh")))


def _ohne_plan(d):
	"""Bauteil ohne eigenen Arbeitsgang: Was kann das Add-in anbieten? Mit kalkuliertem Arbeitsplan dessen Arbeitsgänge
	(`ausAngebot`): Ein einzelner leerer Arbeitsgang am Bauteil würde diesen Plan sonst im Auftrag verdrängen. Sonst `arten`."""
	if d["ags"] or d["fb"]:
		return d
	plan = [] if frappe.db.exists("Arbeitsgang Plan", {"parent": d["bauteil"], "parenttype": "Bauteil"}) else _plan_aus_angebot(d["bauteil"])
	if plan:
		ags = [{"id": a["id"], "nr": n, "name": a["name"], "maschine": a.get("maschine") or ""} for n, a in enumerate(plan, start=1) if a.get("typ") != "fremd"]
		return {**d, "ags": ags, "ausAngebot": True}
	return {**d, "arten": _eigene_arten()}


def _verknuepfung(bauteil="", fb=""):
	"""{ bauteil, fb, revision, teilenummer, bezeichnung } oder None, wenn es das Ziel nicht (mehr) gibt."""
	if not (fb and frappe.db.exists("Fertigungsbauteil", fb)) and not (bauteil and frappe.db.exists("Bauteil", bauteil)):
		return None
	d = _ziel_daten(programm._ziel("" if fb else bauteil, fb))
	return {k: d[k] for k in ("bauteil", "fb", "revision", "teilenummer", "bezeichnung")}


def _zuletzt():
	return float(frappe.cache.get_value(_schluessel("gesehen")) or 0)


def _status():
	t = _zuletzt()
	return {"verbunden": bool(t) and time.time() - t < VERBUNDEN_SEK, "zuletzt": t or None}


def _vektor(v, normiert=False):
	if not isinstance(v, (list, tuple)) or len(v) != 3:
		raise ValueError
	v = [float(x) for x in v]
	if not all(math.isfinite(x) and abs(x) <= MAX_MM for x in v) or (normiert and math.hypot(*v) < 1e-6):
		raise ValueError
	return v


def _laenge(x):
	x = float(x)
	if not (math.isfinite(x) and 0 < x <= MAX_MM):
		raise ValueError
	return x


def rohteil_pruefen(roh):
	"""Rohteil aus dem 3D-Viewer (lib/fusion.js, mm in Modellkoordinaten) prüfen; geht unverändert ans Add-in."""
	if not roh:
		return None
	try:
		r = json.loads(roh) if isinstance(roh, str) else roh
		text = " ".join(str(r.get("text") or "").split())[:80]
		if r.get("art") == "Quader":
			return {"art": "Quader", "mitte": _vektor(r["mitte"]), "richtungX": _vektor(r["richtungX"], True), "richtungY": _vektor(r["richtungY"], True), "masse": [_laenge(x) for x in _vektor(r["masse"])], "text": text}
		if r.get("art") == "Rund":
			von, bis = _vektor(r["von"]), _vektor(r["bis"])
			if math.dist(von, bis) < 1e-6:
				raise ValueError
			return {"art": "Rund", "von": von, "bis": bis, "durchmesser": _laenge(r["durchmesser"]), "text": text}
	except (ValueError, TypeError, KeyError, AttributeError):
		pass
	frappe.throw(_("Das Rohteil ist unvollständig."))


# ------------------------------------------------------------------ aus dem Browser
@frappe.whitelist(methods=["POST"])
def oeffnen(url, name="", rohteil=None, bauteil="", fb="", revision=None):
	"""Modell für die Fusion des angemeldeten Benutzers bereitstellen, auf Wunsch mit dem Rohteil als eigener Komponente.
	Mit `bauteil` oder `fb` ist das Fusion-Dokument gleich verknüpft; `revision` ist die gezeigte Revision."""
	nur_cnc()
	ziel = _verknuepfung(bauteil, fb)
	if ziel and revision is not None:
		ziel["revision"] = (revision or "").strip()
	f = _datei_doc(url)
	roh = rohteil_pruefen(rohteil)
	jetzt = time.time()
	wartend = [x for x in json.loads(frappe.cache.get_value(_schluessel("auftraege")) or "[]") if jetzt - x["zeit"] < WARTEN_SEK]
	wartend.append({"id": uuid.uuid4().hex[:12], "url": f.file_url, "name": (name or f.file_name or "Modell").strip()[:120], "datei": f.file_name, "rohteil": roh, "ziel": ziel, "zeit": jetzt})
	frappe.cache.set_value(_schluessel("auftraege"), json.dumps(wartend), expires_in_sec=WARTEN_SEK)
	return _status()


@frappe.whitelist(methods=["POST"])
def status():
	nur_cnc()
	return _status()


def _zugang_ui(z):
	gesehen = float(frappe.cache.get_value(f"cnc_one:fusion:zugang:{z.name}") or 0)
	return {
		"id": z.name, "bezeichnung": z.bezeichnung, "angelegt": get_datetime(z.creation).isoformat() if z.creation else "",
		"zuletzt": gesehen or (get_datetime(z.zuletzt).timestamp() if z.zuletzt else None),
		"verbunden": bool(gesehen) and time.time() - gesehen < VERBUNDEN_SEK,
	}


@frappe.whitelist(methods=["POST"])
def zugaenge():
	"""Die eingerichteten PCs des angemeldeten Benutzers."""
	nur_cnc()
	liste = frappe.get_all("Fusion Zugang", filters={"benutzer": frappe.session.user}, fields=["name", "bezeichnung", "creation", "zuletzt"], order_by="creation asc")
	return {"zugaenge": [_zugang_ui(z) for z in liste], "aktualisieren": aktualisierungsbefehl(_server()), **_status()}


def _server():
	"""Adresse, unter der der CAM-PC den Server erreicht: wie im Browser des Benutzers."""
	anfrage = getattr(frappe.local, "request", None)
	host = anfrage.headers.get("Host") if anfrage else ""
	return f"{anfrage.scheme}://{host}" if host else frappe.utils.get_url()


def _addin_laden(server):
	return (
		"$z=\"$env:APPDATA\\Autodesk\\Autodesk Fusion 360\\API\\AddIns\\CNCOne\"; "
		"New-Item -ItemType Directory -Force $z | Out-Null; "
		f"foreach($f in 'CNCOne.py','CNCOne.manifest'){{ Invoke-WebRequest -UseBasicParsing \"{server}/assets/cnc_one/fusion/CNCOne/$f\" -OutFile \"$z\\$f\" }}; "
	)


def einrichtungsbefehl(server, schluessel):
	"""PowerShell-Befehl für den CAM-PC: legt das Add-in in den Add-in-Ordner von Fusion und schreibt die Verbindung."""
	cfg = json.dumps({"server": server, "schluessel": schluessel})
	return _addin_laden(server) + f"[IO.File]::WriteAllText(\"$z\\config.json\", '{cfg}'); " + "Write-Host 'CNC One Add-in eingerichtet. Fusion neu starten.'"


def aktualisierungsbefehl(server):
	"""Neue Fassung des Add-ins holen; der Schlüssel in config.json bleibt, wie er ist."""
	return _addin_laden(server) + "Write-Host 'CNC One Add-in aktualisiert. Fusion neu starten.'"


@frappe.whitelist(methods=["POST"])
def einrichten(bezeichnung):
	"""Neuer PC: eigenen Fusion-Schlüssel erzeugen und den Befehl zum Einrichten liefern. Der Schlüssel steht nur in diesem
	Befehl; gespeichert wird sein Fingerabdruck."""
	nur_cnc()
	if frappe.session.user in ("Guest", "Administrator"):
		frappe.throw(_("Bitte mit dem eigenen Benutzer anmelden."))
	bezeichnung = " ".join((bezeichnung or "").split())[:80]
	if not bezeichnung:
		frappe.throw(_("Bitte den PC benennen, z. B. „CAM-PC Halle“."))
	schluessel = PRAEFIX + secrets.token_urlsafe(32)
	z = frappe.get_doc({"doctype": "Fusion Zugang", "benutzer": frappe.session.user, "bezeichnung": bezeichnung, "schluessel_hash": fingerabdruck(schluessel)})
	z.insert(ignore_permissions=True)
	return {"befehl": einrichtungsbefehl(_server(), schluessel), "zugang": _zugang_ui(z)}


@frappe.whitelist(methods=["POST"])
def sperren(id):
	"""PC sperren: sein Schlüssel gilt ab sofort nicht mehr (eigene PCs; Admins alle)."""
	nur_cnc()
	benutzer = frappe.db.get_value("Fusion Zugang", id, "benutzer")
	if not benutzer:
		frappe.throw(_("Diesen PC gibt es nicht."))
	if benutzer != frappe.session.user and not set(frappe.get_roles()) & {"CNC Admin", "System Manager"}:
		raise frappe.PermissionError
	frappe.delete_doc("Fusion Zugang", id, ignore_permissions=True)
	frappe.cache.delete_value(f"cnc_one:fusion:zugang:{id}")
	return zugaenge()


# ------------------------------------------------------------------ vom Add-in (nur mit Fusion-Schlüssel)
@frappe.whitelist(allow_guest=True, methods=["POST"])
def abholen():
	"""Die wartenden Modelle (danach nicht mehr wartend). Merkt sich, dass Fusion verbunden ist."""
	_zugang_pruefen()
	jetzt = time.time()
	roh = frappe.cache.get_value(_schluessel("auftraege"))
	if not roh:
		return []
	frappe.cache.delete_value(_schluessel("auftraege"))
	liste = [{k: x.get(k) for k in ("id", "url", "name", "datei", "rohteil", "ziel")} for x in json.loads(roh) if jetzt - x["zeit"] < WARTEN_SEK]
	frei = {u: t for u, t in json.loads(frappe.cache.get_value(_schluessel("frei")) or "{}").items() if jetzt - t < FREI_SEK}
	frei.update({x["url"]: jetzt for x in liste})
	frappe.cache.set_value(_schluessel("frei"), json.dumps(frei), expires_in_sec=FREI_SEK)
	return liste


@frappe.whitelist(allow_guest=True, methods=["POST"])
def datei(url):
	"""Das STEP-Modell selbst (nur Modelle, die der Benutzer sehen darf)."""
	_zugang_pruefen()
	frei = json.loads(frappe.cache.get_value(_schluessel("frei")) or "{}")
	if time.time() - frei.get((url or "").strip(), 0) > FREI_SEK:
		raise frappe.PermissionError(_("Dieses Modell wurde nicht an Fusion geschickt."))
	f = _datei_doc(url)
	inhalt = f.get_content()
	frappe.local.response.filename = f.file_name
	frappe.local.response.filecontent = inhalt.encode("utf-8") if isinstance(inhalt, str) else inhalt
	frappe.local.response.type = "download"


@frappe.whitelist(allow_guest=True, methods=["POST"])
def ziele(suche="", bauteil="", fb=""):
	"""Wohin kann Fusion senden? Mit `fb`/`bauteil` genau dieses Ziel, sonst Treffer zur Teilenummer oder Bezeichnung:
	offene Fertigungen zuerst, dann Bauteile."""
	_zugang_pruefen()
	if fb or bauteil:
		if not frappe.db.exists("Fertigungsbauteil" if fb else "Bauteil", fb or bauteil):
			return []
		return [_ohne_plan(_ziel_daten(programm._ziel("" if fb else bauteil, fb)))]
	suche = " ".join((suche or "").split())
	if len(suche) < 3:
		return []
	muster = "%" + suche.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
	oder = [["teilenummer", "like", muster], ["bezeichnung", "like", muster]]
	fbs = frappe.get_list("Fertigungsbauteil", filters={"status": ["!=", "Fertig"]}, or_filters=[*oder, ["name", "like", muster]], pluck="name", order_by="creation desc", limit=10)
	teile = frappe.get_list("Bauteil", or_filters=oder, pluck="name", order_by="modified desc", limit=10)
	return [_ziel_daten(programm._ziel("", n)) for n in fbs] + [_ohne_plan(_ziel_daten(programm._ziel(n))) for n in teile]


@frappe.whitelist(allow_guest=True, methods=["POST"])
def plan_anlegen(bauteil, namen=""):
	"""Bauteil ohne eigenen Arbeitsgang: vor dem Senden den Arbeitsplan anlegen. Ohne `namen` den aus dem Angebot, sonst je
	Name (JSON-Liste von Arbeitsgangarten) einen Arbeitsgang ohne Zeiten, vor den Fremdvergaben. Einen vorhandenen Plan
	ändert das nie. Liefert die eigenen Arbeitsgänge."""
	_zugang_pruefen()
	doc = frappe.get_doc("Bauteil", bauteil, for_update=True)
	doc.check_permission("write")
	namen = list(dict.fromkeys(str(n) for n in (json.loads(namen) if namen else [])))
	eigene = {(a.bezeichnung or "").lower() for a in doc.arbeitsplan if (a.typ or "Intern") == "Intern"}
	if eigene:
		# inzwischen angelegt (zweiter PC, Doppelklick): nur weiter, wenn es passt
		if not namen or any(n.lower() not in eigene for n in namen):
			frappe.throw(_("Das Bauteil hat inzwischen einen Arbeitsplan. Bitte „An CNC One senden“ neu öffnen und dort den Arbeitsgang wählen."))
		return _ziel_daten(programm._ziel(bauteil))["ags"]
	if namen:
		arten = _eigene_arten()
		for n in namen:
			if n not in arten:
				frappe.throw(_("Die Arbeitsgangart {0} gibt es nicht.").format(n))
		neu = [{"name": n, "typ": "intern"} for n in namen]
	else:
		neu = [] if doc.arbeitsplan else _plan_aus_angebot(bauteil)
		if not neu:
			frappe.throw(_("Den Arbeitsplan aus dem Angebot gibt es nicht mehr. Bitte „An CNC One senden“ neu öffnen."))
	fremd = list(doc.arbeitsplan)
	doc.set("arbeitsplan", [])
	for a in neu:
		doc.append("arbeitsplan", arbeitsgang_zeile(a))
	for a in fremd:
		doc.append("arbeitsplan", a)
	for i, a in enumerate(doc.arbeitsplan, start=1):
		a.idx = i
	doc.save()
	return _ziel_daten(programm._ziel(bauteil))["ags"]


@frappe.whitelist(allow_guest=True, methods=["POST"])
def senden(ag_id, bauteil="", fb="", revision="", angaben="", bemerkung="", ag_name=""):
	"""CNC-Programm oder Rüstblatt (multipart, Feld `file`) aus Fusion an den Arbeitsgang."""
	_zugang_pruefen()
	datei_ = (frappe.request.files if frappe.request else {}).get("file")
	if not datei_:
		frappe.throw(_("Es ist keine Datei angekommen."))
	try:
		roh = json.loads(angaben) if angaben else None
	except ValueError:
		roh = None
	return programm.verteilen(ag_id, datei_.filename, datei_.stream.read(), bauteil, fb, revision, regel.angaben_sauber(roh), bemerkung or _("aus Fusion"), ag_name)


def _addin_datei(name):
	with open(frappe.get_app_path("cnc_one", "public", "fusion", "CNCOne", name), "rb") as f:
		return f.read()


@frappe.whitelist(allow_guest=True, methods=["POST"])
def fassung():
	"""Prüfwerte der Add-in-Dateien auf dem Server: So merkt das Add-in, dass es eine neuere Fassung gibt."""
	_zugang_pruefen()
	return {n: hashlib.sha256(_addin_datei(n)).hexdigest() for n in ("CNCOne.py", "CNCOne.manifest")}
