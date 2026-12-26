"""CNC One für Fusion: öffnet STEP-Modelle aus CNC One direkt in Fusion und schickt CNC-Programme und Rüstblätter zurück.

Im 3D-Viewer von CNC One gibt es den Knopf „In Fusion öffnen“. Das Add-in fragt alle zwei Sekunden beim Server nach
(mit dem Schlüssel des Benutzers aus config.json), lädt wartende Modelle in einen Arbeitsordner und öffnet sie in Fusion
als neue Konstruktion: das Modell als Komponente mit seinem Dateinamen, dazu (wenn im Viewer eingeblendet) das Rohteil
als eigene Komponente „Rohteil …“ an der richtigen Stelle (im CAM-Setup als Rohteil aus Körper wählbar). Eingerichtet wird es aus CNC One unter „Meine Einstellungen → Fusion“.

Zurück zu CNC One: Ein so geöffnetes Modell weiß, zu welchem Bauteil oder Fertigungsbauteil es gehört (Attribut „ziel“ am
Dokument, wird mit ihm gespeichert). Nach jedem Postprozess erkennt das Add-in die neue Programmdatei und schickt sie an den
Arbeitsgang der Aufspannung, dazu ein Bild der Aufspannung als Rüstblatt. Beim ersten Mal fragt es, welche Aufspannung
(Setup) welcher Arbeitsgang ist; solange das offen ist, fragt es bei jedem Postprozess wieder. Hat das Bauteil noch keinen
Arbeitsplan, lässt sich der Arbeitsgang dort gleich anlegen. Dasselbe von Hand: Knopf „An CNC One senden“. Gepostet wird immer von Fusion selbst; das
Add-in liest nur die fertige Datei.

config.json (liegt neben dieser Datei): {"server": "http://…", "schluessel": "cnc1_…"} – eigener Schlüssel dieses PCs,
gilt nur für Modelle, Programme und Rüstblätter und lässt sich in CNC One je PC sperren.
Arbeitsordner der Modelle: %TEMP%\\CNC One (wird beim Start von älteren Dateien befreit)."""

import hashlib
import json
import os
import queue
import re
import struct
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib

import adsk.cam
import adsk.core
import adsk.fusion

EREIGNIS = "CNCOneModellOeffnen"
HIER = os.path.dirname(os.path.abspath(__file__))
ARBEITSORDNER = os.path.join(tempfile.gettempdir(), "CNC One")
TAKT = 2  # Sekunden zwischen zwei Abfragen
PAUSE_BEI_FEHLER = 15
GRUPPE = "CNCOne"  # Name unserer Attribute am Fusion-Dokument und an den Setups
BEFEHL = "CNCOneSenden"
DATEIEN = ("CNCOne.py", "CNCOne.manifest")
KEINE_PROGRAMME = (".failed", ".log", ".html", ".htm", ".xml", ".pdf", ".png", ".jpg", ".cps", ".csv", ".bak", ".tmp")

app = None
ui = None
_handler = []
_stopp = threading.Event()
_start = time.time()
_sendungen = queue.Queue()  # fertige Pakete für den Server (der Versand läuft neben Fusion her)
_beobachtet = []  # Programmdateien des offenen Dokuments: [{ name, ordner, stamm, endung }]
_gesendet = {}  # { Pfad: Änderungszeit }: schon geschickt
_gemeldet = set()  # Hinweise, die in dieser Sitzung schon gezeigt wurden
_letzter_blick = 0.0
_dialog = {"offen": False, "gefragt": 0.0}  # damit mehrere Programme auf einmal nur einen Dialog öffnen


def _log(text):
	try:
		app.log(f"CNC One: {text}")
	except Exception:
		pass


def _config():
	with open(os.path.join(HIER, "config.json"), encoding="utf-8-sig") as f:
		cfg = json.load(f)
	if not all(cfg.get(k) for k in ("server", "schluessel")):
		raise ValueError("config.json ist unvollständig")
	return cfg


def _aufruf(cfg, methode, daten=None, datei=None, zeit=120):
	"""Aufruf am Server; `datei` = (Name, Bytes) geht als Dateifeld mit."""
	url = cfg["server"].rstrip("/") + "/api/method/" + methode
	kopf = {"X-CNCOne-Key": cfg["schluessel"], "Accept": "application/json"}
	if datei:
		grenze = uuid.uuid4().hex
		teile = [f'--{grenze}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in (daten or {}).items()]
		name = datei[0].replace('"', "_")
		teile.append(f'--{grenze}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + datei[1] + b"\r\n")
		inhalt = b"".join(teile) + f"--{grenze}--\r\n".encode()
		kopf["Content-Type"] = f"multipart/form-data; boundary={grenze}"
	else:
		inhalt = urllib.parse.urlencode(daten or {}).encode()
	with urllib.request.urlopen(urllib.request.Request(url, data=inhalt, headers=kopf), timeout=zeit) as antwort:
		return antwort.read()


def _fragen(methode, daten=None, datei=None, zeit=120):
	return json.loads(_aufruf(_config(), "cnc_one.api.fusion." + methode, daten, datei, zeit)).get("message")


def _fehlertext(e):
	"""Die Meldung des Servers in Klartext (Frappe legt sie als JSON in _server_messages ab)."""
	if isinstance(e, urllib.error.HTTPError):
		if e.code == 401:
			return "CNC One lehnt den Schlüssel dieses PCs ab. Bitte in CNC One unter „Meine Einstellungen → Fusion“ den PC neu einrichten."
		if e.code == 413:
			return "Die Datei ist zu groß."
		try:
			d = json.loads(e.read())
			m = json.loads(d.get("_server_messages") or "[]")
			if m:
				return re.sub(r"<[^>]+>", "", str(json.loads(m[-1]).get("message")))
		except Exception:
			pass
		return f"CNC One antwortet mit Fehler {e.code}."
	if isinstance(e, (urllib.error.URLError, OSError)):
		return "CNC One ist gerade nicht erreichbar."
	return str(e)


def _dateiname(auftrag):
	"""Der echte Dateiname aus CNC One (z. B. 4711-200_C.stp), sonst die Bezeichnung."""
	name = auftrag.get("datei") or auftrag.get("name") or "Modell"
	name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .") or "Modell"
	endung = os.path.splitext(auftrag.get("datei") or "")[1].lower()
	if not name.lower().endswith((".step", ".stp")):
		name += endung if endung in (".step", ".stp") else ".step"
	return name


def _aufraeumen():
	"""Modelle älter als 7 Tage aus dem Arbeitsordner entfernen."""
	try:
		grenze = time.time() - 7 * 86400
		for n in os.listdir(ARBEITSORDNER):
			p = os.path.join(ARBEITSORDNER, n)
			if os.path.isfile(p) and os.path.getmtime(p) < grenze:
				os.remove(p)
	except Exception:
		pass


def _melden(**daten):
	app.fireCustomEvent(EREIGNIS, json.dumps(daten))


class Abholer(threading.Thread):
	daemon = True

	def run(self):
		try:
			cfg = _config()
		except Exception as e:
			_melden(fehler=f"CNC One ist nicht eingerichtet ({e}). Bitte in CNC One unter „Meine Einstellungen → Fusion“ den Befehl zum Einrichten ausführen.")
			return
		os.makedirs(ARBEITSORDNER, exist_ok=True)
		_aufraeumen()
		_neue_fassung(cfg)
		gemeldet = False
		warten = TAKT
		while not _stopp.wait(warten):
			warten = TAKT
			try:
				auftraege = json.loads(_aufruf(cfg, "cnc_one.api.fusion.abholen")).get("message") or []
				gemeldet = False
				for a in auftraege:
					inhalt = _aufruf(cfg, "cnc_one.api.fusion.datei", {"url": a["url"]})
					pfad = os.path.join(ARBEITSORDNER, _dateiname(a))
					with open(pfad, "wb") as f:
						f.write(inhalt)
					_melden(pfad=pfad, name=a.get("name") or "", rohteil=a.get("rohteil"), ziel=a.get("ziel"))
			except urllib.error.HTTPError as e:
				warten = PAUSE_BEI_FEHLER
				if e.code == 401 and not gemeldet:
					gemeldet = True
					_melden(fehler="CNC One lehnt den Schlüssel dieses PCs ab (gesperrt oder ersetzt). Bitte in CNC One unter „Meine Einstellungen → Fusion“ den PC neu einrichten.")
				_log(f"Server antwortet mit {e.code}")
			except Exception:
				warten = PAUSE_BEI_FEHLER  # Server gerade nicht erreichbar: später weiter versuchen
				_log(traceback.format_exc())


def _neue_fassung(cfg):
	"""Hat der Server eine andere Fassung des Add-ins, wird gefragt; ohne Zustimmung ändert sich nichts."""
	try:
		soll = json.loads(_aufruf(cfg, "cnc_one.api.fusion.fassung", zeit=20)).get("message") or {}
		if soll and any(_pruefwert(n) != soll.get(n) for n in DATEIEN):
			_melden(fassung=soll)
	except Exception:
		_log(traceback.format_exc())


def _pruefwert(name):
	try:
		with open(os.path.join(HIER, name), "rb") as f:
			return hashlib.sha256(f.read()).hexdigest()
	except OSError:
		return ""


def _aktualisieren(soll):
	if ui.messageBox("Es gibt eine neue Fassung des CNC-One-Add-ins. Jetzt vom CNC-One-Server laden?", "CNC One", adsk.core.MessageBoxButtonTypes.YesNoButtonType) != adsk.core.DialogResults.DialogYes:
		return
	server = _config()["server"].rstrip("/")
	neu = {}
	for n in DATEIEN:
		with urllib.request.urlopen(f"{server}/assets/cnc_one/fusion/CNCOne/{n}?v={soll.get(n, '')[:12]}", timeout=30) as antwort:
			neu[n] = antwort.read()
		if hashlib.sha256(neu[n]).hexdigest() != soll.get(n):
			ui.messageBox("Die neue Fassung kam nicht vollständig an, es bleibt bei der bisherigen.", "CNC One")
			return
	for n, inhalt in neu.items():
		with open(os.path.join(HIER, n), "wb") as f:
			f.write(inhalt)
	ui.messageBox("Das CNC-One-Add-in ist aktualisiert. Es gilt ab dem nächsten Start von Fusion.", "CNC One")


class Versender(threading.Thread):
	"""Schickt die Pakete nacheinander und meldet danach das Ergebnis."""

	daemon = True

	def run(self):
		while not _stopp.is_set():
			try:
				p = _sendungen.get(timeout=1)
			except queue.Empty:
				continue
			ok, hinweise, fehler = [], [], []
			for d in p["dateien"]:
				try:
					r = _fragen("senden", d["felder"], (d["name"], d["inhalt"]))
					e = r["ergebnis"]
					art = {"unveraendert": "unverändert", "version": f"Version {e['version']}"}.get(e["ergebnis"], "neu")
					ok.append(f"{d['name']} ({art}): {', '.join(r['orte'])}")
					hinweise += r["ausgelassen"]
				except Exception as e:
					_log(traceback.format_exc())
					fehler.append(f"{d['name']}: {_fehlertext(e)}")
			_melden(ergebnis={"ok": ok, "hinweise": list(dict.fromkeys(hinweise)), "fehler": fehler, "angelegt": p.get("angelegt") or "", "auto": p["auto"]})


def _programmdatei(e):
	"""Die gepostete Datei zu einem NC-Programm (gleicher Name im Ausgabeordner, die neueste) oder None."""
	try:
		namen = os.listdir(e["ordner"])
	except OSError:
		return None
	treffer = []
	for n in namen:
		stamm, endung = os.path.splitext(n)
		if stamm.lower() != e["stamm"].lower() or endung.lower() in KEINE_PROGRAMME:
			continue
		if e["endung"] and endung.lower() != e["endung"].lower():
			continue
		p = os.path.join(e["ordner"], n)
		if os.path.isfile(p):
			treffer.append((os.path.getmtime(p), p))
	return max(treffer)[1] if treffer else None


class Beobachter(threading.Thread):
	"""Achtet auf neue Programmdateien des offenen Dokuments (nur Dateisystem, die Fusion-API darf hier nicht benutzt
	werden). Gemeldet wird eine Datei erst, wenn sie sich zwei Sekunden lang nicht mehr ändert."""

	daemon = True

	def run(self):
		vorher = {}
		while not _stopp.wait(TAKT):
			jetzt = {}
			for e in list(_beobachtet):
				try:
					p = _programmdatei(e)
					if not p:
						continue
					s = os.stat(p)
					jetzt[p] = (s.st_mtime, s.st_size)
					if s.st_mtime > _start and s.st_size and _gesendet.get(p) != s.st_mtime and vorher.get(p) == jetzt[p]:
						_gesendet[p] = s.st_mtime
						_melden(gepostet=e["name"], datei=p)
				except Exception:
					_log(traceback.format_exc())
			vorher = jetzt


MM = 0.1  # die Fusion-API rechnet in cm


def _punkt(v):
	return adsk.core.Point3D.create(v[0] * MM, v[1] * MM, v[2] * MM)


def _richtung(v):
	r = adsk.core.Vector3D.create(*v)
	r.normalize()
	return r


def _rohteil_koerper(r):
	"""Quader oder Rundmaterial als vorübergehender Körper (Maße aus CNC One in mm, Modellkoordinaten)."""
	tbm = adsk.fusion.TemporaryBRepManager.get()
	if r["art"] == "Quader":
		x, y, z = r["masse"]
		box = adsk.core.OrientedBoundingBox3D.create(_punkt(r["mitte"]), _richtung(r["richtungX"]), _richtung(r["richtungY"]), x * MM, y * MM, z * MM)
		return tbm.createBox(box)
	rad = r["durchmesser"] / 2 * MM
	return tbm.createCylinderOrCone(_punkt(r["von"]), rad, _punkt(r["bis"]), rad)


def _komponente(design, name):
	occ = design.rootComponent.occurrences.addNewComponent(adsk.core.Matrix3D.create())
	occ.component.name = name
	return occ


def _rohteil_anlegen(design, r):
	"""Eigene Komponente „Rohteil …“ mit dem Körper, halb durchsichtig über dem Bauteil (im CAM-Setup: Rohteil aus Körper)."""
	komp = _komponente(design, ("Rohteil " + (r.get("text") or "")).strip()).component
	koerper = _rohteil_koerper(r)
	if design.designType == adsk.fusion.DesignTypes.ParametricDesignType:
		basis = komp.features.baseFeatures.add()
		basis.startEdit()
		komp.bRepBodies.add(koerper, basis)
		basis.finishEdit()
		try:
			basis.name = "Rohteil aus CNC One"
		except Exception:
			pass
	else:
		komp.bRepBodies.add(koerper)
	try:
		neu = komp.bRepBodies.item(komp.bRepBodies.count - 1)
		neu.name = "Rohteil"
		neu.opacity = 0.3
	except Exception:
		pass


def _oeffnen(d):
	stamm = os.path.splitext(os.path.basename(d["pfad"]))[0]
	im = app.importManager
	doc = app.documents.add(adsk.core.DocumentTypes.FusionDesignDocumentType)
	try:
		doc.name = stamm  # nur wenn Fusion das zulässt; sonst heißt die Konstruktion bis zum Speichern „Unbenannt“
	except Exception:
		pass
	design = adsk.fusion.Design.cast(app.activeProduct)
	_verknuepfen(design, d.get("ziel"))
	ziel = _komponente(design, stamm)
	im.importToTarget(im.createSTEPImportOptions(d["pfad"]), ziel.component)
	if d.get("rohteil"):
		try:
			_rohteil_anlegen(design, d["rohteil"])
		except Exception:
			_log(traceback.format_exc())
			ui.messageBox("Das Modell ist geöffnet, das Rohteil ließ sich aber nicht anlegen:\n" + traceback.format_exc(), "CNC One")
	try:
		app.activeViewport.fit()
	except Exception:
		pass


# ------------------------------------------------------------------ Verknüpfung und Daten aus dem Dokument
def _suche(hole):
	"""Suche in der Fusion-API: Gibt es das Gesuchte nicht, kommt je nach Stelle und Fassung None oder ein RuntimeError
	(„failed to find product“ bei einem Dokument ohne Fertigung). Hier immer None."""
	try:
		return hole()
	except RuntimeError:
		return None


def _attribut(objekt, name):
	a = _suche(lambda: objekt.attributes.itemByName(GRUPPE, name)) if objekt else None
	return a.value if a else ""


def _verknuepfen(design, ziel, auto=True):
	if design and ziel:
		design.attributes.add(GRUPPE, "ziel", json.dumps(ziel))
		design.attributes.add(GRUPPE, "auto", "1" if auto else "0")


def _dokument():
	"""(Design, CAM, Verknüpfung) des offenen Dokuments; CAM ist None, solange es keine Fertigung gibt."""
	doc = _suche(lambda: app.activeDocument)
	if not doc:
		return None, None, None
	design = adsk.fusion.Design.cast(_suche(lambda: doc.products.itemByProductType("DesignProductType")))
	cam = adsk.cam.CAM.cast(_suche(lambda: doc.products.itemByProductType("CAMProductType")))
	try:
		ziel = json.loads(_attribut(design, "ziel") or "null")
	except ValueError:
		ziel = None
	return design, cam, ziel


def _setups(cam):
	return [cam.setups.item(i) for i in range(cam.setups.count)] if cam else []


def _parameter(objekt, name):
	p = _suche(lambda: objekt.parameters.itemByName(name))
	try:
		return p.value.value if p else None
	except Exception:
		return None


def _ausdruck(objekt, name):
	"""Maß so, wie es in Fusion eingetragen ist, mit Einheit („35 mm“). Formeln werden weggelassen, statt falsch zu raten."""
	try:
		p = objekt.parameters.itemByName(name)
		m = re.fullmatch(r"\s*(\d+(?:[.,]\d*)?)\s*(mm|in)\s*", p.expression if p else "")
		return f"{m[1].rstrip('.,').replace('.', ',')} {m[2]}" if m else ""
	except Exception:
		return ""


def _nc_programme(cam, mit_setups=True):
	"""Die NC-Programme des Dokuments mit Ausgabeordner und Dateiname: [{ name, ordner, stamm, endung, setups }]."""
	liste = []
	for i in range(cam.ncPrograms.count if cam else 0):
		p = cam.ncPrograms.item(i)
		stamm, ordner = str(_parameter(p, "nc_program_filename") or "").strip(), str(_parameter(p, "nc_program_output_folder") or "").strip()
		if not stamm or not ordner:
			continue
		endung = str(_parameter(p, "nc_program_nc_extension") or "").strip()
		if endung and not endung.startswith("."):
			endung = "." + endung
		if endung and stamm.lower().endswith(endung.lower()):
			stamm = stamm[: -len(endung)]
		e = {"name": p.name, "ordner": ordner, "stamm": stamm, "endung": endung, "setups": []}
		if mit_setups:
			for op in p.filteredOperations:
				s = op.parentSetup
				if s and s.name not in e["setups"]:
					e["setups"].append(s.name)
		liste.append(e)
	return liste


def _werkzeuge(setup):
	"""Werkzeugliste der Aufspannung fürs Rüstblatt: Nummer, Bezeichnung, Durchmesser, Auskragung."""
	out = {}
	ops = setup.allOperations
	for i in range(ops.count):
		try:
			op = adsk.cam.Operation.cast(ops.item(i))
			w = op.tool if op and not op.isSuppressed else None
			if not w:
				continue
			nr = _parameter(w, "tool_number")
			zeile = {"nr": "" if nr is None else str(int(nr)), "text": w.description or "", "durchmesser": _ausdruck(w, "tool_diameter"), "auskragung": _ausdruck(w, "tool_bodyLength")}
			out.setdefault((zeile["nr"], zeile["text"], zeile["auskragung"]), zeile)
		except Exception:
			_log(traceback.format_exc())
	return sorted(out.values(), key=lambda z: (int(z["nr"] or 0), z["text"]))


def _bild(setup, modus):
	"""Bild der Aufspannung (PNG-Bytes). „auto“: schräg von vorn oben, Z wie an der Maschine (Drehen: Z nach rechts), die
	Ansicht des Benutzers kommt danach zurück. „ansicht“: genau das, was gerade zu sehen ist."""
	vp = app.activeViewport
	alt = None
	pfad = os.path.join(ARBEITSORDNER, f"bild-{uuid.uuid4().hex}.png")
	os.makedirs(ARBEITSORDNER, exist_ok=True)
	try:
		if modus == "auto":
			try:
				setup.activate()
			except Exception:
				pass
			alt = vp.camera
			_, x, y, z = setup.workCoordinateSystem.getAsCoordinateSystem()
			drehen = setup.operationType == adsk.cam.OperationTypes.TurningOperation
			hoch, anteile = (x, ((x, 0.35), (y, 1.0), (z, 0.25))) if drehen else (z, ((x, 0.7), (y, -1.0), (z, 0.8)))
			blick = [sum(getattr(v, k) * f for v, f in anteile) for k in ("x", "y", "z")]
			neu = vp.camera
			neu.isSmoothTransition = False
			m = neu.target
			neu.eye = adsk.core.Point3D.create(m.x + blick[0] * 100, m.y + blick[1] * 100, m.z + blick[2] * 100)
			neu.upVector = hoch
			neu.isFitView = True
			vp.camera = neu
			adsk.doEvents()
		if not vp.saveAsImageFile(pfad, 1600, 1100):
			raise RuntimeError("Fusion konnte das Bild nicht speichern")
		with open(pfad, "rb") as f:
			return f.read()
	finally:
		if alt:
			alt.isSmoothTransition = False
			vp.camera = alt
		if os.path.exists(pfad):
			os.remove(pfad)


# ------------------------------------------------------------------ Senden
def _senden(wahl, auto, nur_programm=None, angelegt="", offen=()):
	"""`wahl`: { Setup-Name: { ag, agName, bild } }. Sammelt Programme und Bilder ein und gibt sie dem Versender. `angelegt`:
	Text für die Ergebnismeldung, `offen`: Aufspannungen, für die noch kein Arbeitsgang gewählt ist."""
	_design, cam, ziel = _dokument()
	if not cam or not ziel:
		if not auto:
			_hinweis("Es wurde nichts gesendet: In diesem Dokument gibt es noch keine Fertigung mit Aufspannung (Setup).")
		return
	basis = {k: ziel.get(k) or "" for k in ("bauteil", "fb", "revision")}
	dateien, probleme = [], []
	betroffen = set(wahl)
	mit_programm = set()
	for e in _nc_programme(cam):
		mit_programm.update(e["setups"])
		if nur_programm and e["name"] != nur_programm:
			continue
		ags = {wahl[s]["ag"]: wahl[s] for s in e["setups"] if s in wahl}
		if not ags:
			continue
		if len(ags) > 1:
			probleme.append(f"{e['name']}: enthält Aufspannungen für verschiedene Arbeitsgänge. Bitte je Arbeitsgang ein eigenes NC-Programm posten.")
			continue
		if nur_programm:
			betroffen = {s for s in e["setups"] if s in wahl}
		pfad = _programmdatei(e)
		if not pfad:
			if not auto:
				probleme.append(f"{e['name']}: noch nicht gepostet (keine Datei {e['stamm']} in {e['ordner']}).")
			continue
		ag = next(iter(ags.values()))
		_gesendet[pfad] = os.path.getmtime(pfad)
		with open(pfad, "rb") as f:
			dateien.append({"name": os.path.basename(pfad), "inhalt": f.read(), "pfad": pfad, "felder": {**basis, "ag_id": ag["ag"], "ag_name": ag["agName"]}})
	for s in _setups(cam):
		w = wahl.get(s.name)
		# automatisch nur das einheitliche Bild; ein von Hand gewählter Blickwinkel wird nie überschrieben
		if not w or s.name not in betroffen or not w["bild"] or (auto and w["bild"] != "auto"):
			continue
		try:
			name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", f"Rüstblatt {s.name}").strip(" .") + ".png"
			angaben = {"setup": s.name, "werkzeuge": _werkzeuge(s)}
			dateien.append({"name": name, "inhalt": _bild(s, w["bild"]), "felder": {**basis, "ag_id": w["ag"], "ag_name": w["agName"], "angaben": json.dumps(angaben)}})
		except Exception as e:
			_log(traceback.format_exc())
			probleme.append(f"Bild von {s.name}: {e}")
	if dateien:
		_sendungen.put({"dateien": dateien, "auto": auto, "angelegt": angelegt})
	if not auto:
		probleme += [f"{n}: noch kein Arbeitsgang gewählt." for n in offen]
		if not dateien:
			probleme += [f"{n}: noch kein NC-Programm in Fusion angelegt, und beim Rüstblatt steht „kein Bild“." for n in wahl if n not in mit_programm]
			if not wahl and not offen:
				probleme.append("Alle Aufspannungen stehen auf „nicht senden“.")
			probleme = ["Es wurde nichts gesendet."] + ([angelegt] if angelegt else []) + probleme + ["", "Ändern: Knopf „An CNC One senden“ und dort je Aufspannung den Arbeitsgang wählen."]
	if probleme:
		_hinweis("\n".join(probleme), einmal=auto)


def _hinweis(text, einmal=False):
	if einmal and text in _gemeldet:
		return
	_gemeldet.add(text)
	ui.messageBox(text, "CNC One")


def _gemerkt(setup):
	"""Gemerkte Zuordnung einer Aufspannung: { ag, agName, bild, nicht } oder None. „nicht“: bewusst nicht senden."""
	try:
		return json.loads(_attribut(setup, "arbeitsgang") or "null")
	except ValueError:
		return None


def _entschieden(w):
	"""Ein leerer Arbeitsgang ohne „nicht“ stammt aus Fassung 2.0 (dort nicht von „noch nichts gewählt“ zu unterscheiden)
	und gilt deshalb als offen."""
	return bool(w and (w.get("ag") or w.get("nicht")))


def _wahl_aus_setups(cam):
	"""Die gemerkte Zuordnung der Aufspannungen: { Setup-Name: { ag, agName, bild } }, nur die mit Arbeitsgang."""
	return {s.name: w for s in _setups(cam) for w in [_gemerkt(s)] if w and w.get("ag")}


def _gepostet(name):
	"""Neue Programmdatei gefunden: ist der Arbeitsgang bekannt, gleich senden, sonst nachfragen (bei jedem Postprozess
	wieder, bis ein Arbeitsgang oder „nicht senden“ gewählt ist)."""
	design, cam, ziel = _dokument()
	if not cam or not ziel or _attribut(design, "auto") != "1":
		return
	e = next((x for x in _nc_programme(cam) if x["name"] == name), None)
	if not e:
		return
	if any(s.name in e["setups"] and not _entschieden(_gemerkt(s)) for s in _setups(cam)):
		if not _dialog["offen"] and time.time() - _dialog["gefragt"] > 10:
			_dialog["gefragt"] = time.time()
			ui.commandDefinitions.itemById(BEFEHL).execute()
		return
	_senden(_wahl_aus_setups(cam), True, nur_programm=name)


def _hinschauen():
	"""Welche Programmdateien gehören zum offenen Dokument? Läuft nach Befehlen, höchstens alle drei Sekunden."""
	global _letzter_blick
	if time.time() - _letzter_blick < 3:
		return
	_letzter_blick = time.time()
	design, cam, ziel = _dokument()
	_beobachtet[:] = _nc_programme(cam, mit_setups=False) if cam and ziel and _attribut(design, "auto") == "1" else []


# ------------------------------------------------------------------ Dialog „An CNC One senden“
NICHT = "– nicht senden –"
WAEHLEN = "– bitte wählen –"
AG_WAEHLEN = "– bitte Arbeitsgang wählen –"
BILDER = (("auto", "Bild automatisch (schräg von oben, wie an der Maschine)"), ("ansicht", "Bild: genau die jetzige Ansicht"), ("", "kein Bild"))


def _zieltext(z):
	t = " ".join(x for x in (z.get("teilenummer"), z.get("bezeichnung")) if x) or z.get("bauteil") or z.get("fb")
	return f"{t}{' Rev. ' + z['revision'] if z.get('revision') else ''}{' · Fertigung ' + z['fb'] if z.get('fb') else ' · Bauteil'}"


def _ag_text(a):
	return f"{a['nr']}. {a['name']}{' (' + a['maschine'] + ')' if a.get('maschine') else ''}"


def _art_von(name):
	"""Fräsen oder Drehen, soweit es der Name des Arbeitsgangs verrät: Teilmenge von {"fräsen", "drehen"}."""
	n = (name or "").lower()
	return {art for art, wort in (("fräsen", "fräs"), ("drehen", "dreh")) if wort in n}


def _art_der_aufspannung(setup):
	typ = _suche(lambda: setup.operationType)
	return {adsk.cam.OperationTypes.MillingOperation: "fräsen", adsk.cam.OperationTypes.TurningOperation: "drehen"}.get(typ, "")


def _passend(art, namen):
	"""Stellen in `namen`, die zur Aufspannung passen. Beim Fräsen zählt „Drehfräsen“ nur, wenn es kein reines Fräsen gibt;
	eine Dreh-Aufspannung kann beides sein."""
	treffer = [n for n, x in enumerate(namen) if art and art in _art_von(x)]
	rein = [n for n in treffer if _art_von(namen[n]) == {art}]
	return rein or treffer if art == "fräsen" else treffer


def _suchwort(name):
	"""Dokumentname ohne Versionsanhang von Fusion („4711-200_C v3“ -> „4711-200_C“)."""
	return re.sub(r"\s+v\d+\*?$", "", name or "").strip()


class Dialog:
	"""Inhalt des Dialogs; lebt, solange er offen ist."""

	def __init__(self, befehl):
		self.design, self.cam, self.ziel = _dokument()
		self.setups = _setups(self.cam)
		self.ziele, self.gewaehlt = [], None
		self.ein = befehl.commandInputs
		self.programme = _nc_programme(self.cam)

	def aufbauen(self):
		e = self.ein
		meldung = ""
		if self.ziel:
			try:
				r = _fragen("ziele", {k: self.ziel.get(k) or "" for k in ("bauteil", "fb")}, zeit=15)
				self.ziele = r or []
				if not r:
					meldung = "Das verknüpfte Bauteil gibt es in CNC One nicht mehr, bitte neu suchen."
				elif (r[0]["revision"] or "").lower() != (self.ziel.get("revision") or "").lower():
					meldung = f"<b>Achtung:</b> Dieses Dokument wurde mit Rev. {self.ziel.get('revision') or '–'} verknüpft, in CNC One gilt Rev. {r[0]['revision'] or '–'}. Nur senden, wenn das Modell hier dem neuen Stand entspricht."
			except Exception as x:
				meldung = _fehlertext(x)
		else:
			meldung = "Dieses Dokument ist noch mit keinem Bauteil verknüpft. Teilenummer eingeben und „Suchen“."
		e.addStringValueInput("suche", "Teilenummer", "" if self.ziele else _suchwort(app.activeDocument.name))
		e.addBoolValueInput("suchen", "Suchen", False, "", False)
		e.addDropDownCommandInput("ziel", "Gehört zu", adsk.core.DropDownStyles.TextListDropDownStyle)
		e.addTextBoxCommandInput("meldung", "", meldung, 3, True)
		for i, s in enumerate(self.setups):
			e.addDropDownCommandInput(f"ag{i}", s.name, adsk.core.DropDownStyles.TextListDropDownStyle)
			b = e.addDropDownCommandInput(f"bild{i}", "Rüstblatt", adsk.core.DropDownStyles.TextListDropDownStyle)
			gemerkt = _gemerkt(s)
			for wert, text in BILDER:
				b.listItems.add(text, wert == (gemerkt["bild"] if gemerkt else "auto"))
			e.addTextBoxCommandInput(f"datei{i}", "Programm", self._dateitext(s), 2, True)
		if not self.setups:
			e.addTextBoxCommandInput("leer", "", "In diesem Dokument gibt es noch keine Aufspannung (Setup).", 2, True)
		e.addBoolValueInput("auto", "Künftig nach jedem Postprozess automatisch senden", True, "", _attribut(self.design, "auto") != "0")
		e.addTextBoxCommandInput("stand", "", "", 4, True)
		self.ziele_zeigen()

	def _dateitext(self, s):
		zeilen = []
		for e in self.programme:
			if s.name in e["setups"]:
				p = _programmdatei(e)
				zeilen.append(f"{os.path.basename(p)}, gepostet {time.strftime('%d.%m.%Y %H:%M', time.localtime(os.path.getmtime(p)))}" if p else f"{e['name']}: noch nicht gepostet")
		return "<br>".join(zeilen) or "noch kein NC-Programm angelegt"

	def ziele_zeigen(self):
		liste = self.ein.itemById("ziel").listItems
		liste.clear()
		self.gewaehlt = self.ziele[0] if len(self.ziele) == 1 else None
		if not self.gewaehlt:
			liste.add(WAEHLEN if self.ziele else "– nichts gefunden –", True)
		for i, z in enumerate(self.ziele):
			liste.add(f"{i + 1}) {_zieltext(z)}" if len(self.ziele) > 1 else _zieltext(z), z is self.gewaehlt)
		self.ags_zeigen()

	def ags_zeigen(self):
		"""Auswahl je Aufspannung. `self.auswahl` hält zu jedem Listeneintrag, was er bedeutet: ("offen",), ("ag", Arbeitsgang),
		("neu", Arbeitsgangart) oder ("nicht",)."""
		ags = self.gewaehlt["ags"] if self.gewaehlt else []
		arten = (self.gewaehlt.get("arten") or []) if self.gewaehlt else []
		self.auswahl = [("offen",)] + [("ag", a) for a in ags] + [("neu", n) for n in arten] + [("nicht",)]
		texte = [AG_WAEHLEN] + [_ag_text(a) for a in ags] + [f"+ neu: {n}" for n in arten] + [NICHT]
		for i, s in enumerate(self.setups):
			liste = self.ein.itemById(f"ag{i}").listItems
			liste.clear()
			nr = self._vorschlag(s, ags, arten)
			for n, t in enumerate(texte):
				liste.add(t, n == nr)
		self.stand_zeigen()

	def _vorschlag(self, s, ags, arten):
		"""Stelle in `self.auswahl`: gemerkte Wahl, sonst der gleichnamige Arbeitsgang, sonst der zur Art der Aufspannung
		passende, sonst der Reihe nach (nur bei gleicher Anzahl). Was nicht eindeutig ist, bleibt offen (0)."""
		g = _gemerkt(s) or {}
		if g.get("nicht"):
			return len(self.auswahl) - 1
		namen = [a["name"] for a in ags]
		if g.get("ag"):
			treffer = [n for n, a in enumerate(ags) if a["id"] == g["ag"]] or [n for n, x in enumerate(namen) if x == g.get("agName")]
			if len(treffer) == 1:
				return treffer[0] + 1
		gleich = [n for n, x in enumerate(namen) if x.lower() == s.name.lower()]
		if len(gleich) == 1:
			return gleich[0] + 1
		art = _art_der_aufspannung(s)
		if not ags:
			passend = _passend(art, arten)
			return passend[0] + 1 if len(passend) == 1 else 0
		passend = _passend(art, namen)
		if len(passend) == 1:
			return passend[0] + 1
		verwandt = [x for x in self.setups if _art_der_aufspannung(x) == art]
		if passend and len(passend) == len(verwandt):
			return passend[[x.name for x in verwandt].index(s.name)] + 1
		# Namen, die weder Fräsen noch Drehen verraten: der Reihe nach
		if len(ags) == len(self.setups) and not any(_art_von(x) for x in namen):
			return [x.name for x in self.setups].index(s.name) + 1
		return 0

	def wahl(self, i):
		gewaehlt = self.ein.itemById(f"ag{i}").selectedItem
		return self.auswahl[gewaehlt.index] if gewaehlt and 0 <= gewaehlt.index < len(self.auswahl) else ("offen",)

	def gueltig(self):
		"""Darf „Senden“ gedrückt werden? Ja, wenn es etwas zu senden oder zu merken gibt."""
		if not self.gewaehlt:
			return False
		wahl = [self.wahl(i)[0] for i in range(len(self.setups))]
		return "ag" in wahl or "neu" in wahl or "offen" not in wahl or not self.ein.itemById("auto").value

	def stand_zeigen(self):
		"""Unten im Dialog steht, was noch fehlt."""
		z, zeilen = self.gewaehlt, []
		if not z:
			zeilen.append("<b>Noch offen:</b> zu welchem Bauteil gehört dieses Dokument?")
		else:
			if z.get("ausAngebot"):
				zeilen.append("Das Bauteil hat noch keinen Arbeitsplan. Beim Senden wird der aus dem Angebot am Bauteil gespeichert.")
			elif z.get("arten"):
				zeilen.append("Das Bauteil hat noch keinen eigenen Arbeitsgang. „+ neu“ legt ihn beim Senden am Bauteil an, die Zeiten trägst du später in CNC One nach.")
			elif not z["ags"]:
				zeilen.append("<b>Hier gibt es keinen eigenen Arbeitsgang.</b> Bitte zuerst in CNC One einen anlegen und diesen Dialog neu öffnen.")
			offen = [s.name for i, s in enumerate(self.setups) if self.wahl(i)[0] == "offen"]
			if offen and (z["ags"] or z.get("arten")):
				zeilen.append(f"<b>Noch offen:</b> Arbeitsgang für {', '.join(offen)} wählen, sonst wird davon nichts gesendet.")
		self.ein.itemById("stand").formattedText = "<br>".join(zeilen)

	def geaendert(self, eingabe):
		if eingabe.id == "suchen":
			wort = self.ein.itemById("suche").value
			try:
				self.ziele = _fragen("ziele", {"suche": wort}, zeit=15) or []
				self.ein.itemById("meldung").formattedText = "" if self.ziele else "Nichts gefunden (mindestens drei Zeichen eingeben)."
			except Exception as x:
				self.ziele = []
				self.ein.itemById("meldung").formattedText = _fehlertext(x)
			self.ziele_zeigen()
		elif eingabe.id == "ziel" and eingabe.selectedItem:
			n = eingabe.selectedItem.index - (1 if len(self.ziele) != 1 else 0)
			self.gewaehlt = self.ziele[n] if 0 <= n < len(self.ziele) else None
			self.ags_zeigen()
		elif eingabe.id.startswith("ag"):
			self.stand_zeigen()

	def ergebnis(self):
		"""Eingaben als einfache Daten; gesendet wird erst, wenn der Dialog zu ist."""
		if not self.gewaehlt:
			return None
		setups = {}
		for i, s in enumerate(self.setups):
			w = self.wahl(i)
			e = {"ag": "", "agName": "", "bild": BILDER[self.ein.itemById(f"bild{i}").selectedItem.index][0]}
			if w[0] == "ag":
				e.update(ag=w[1]["id"], agName=w[1]["name"])
			elif w[0] == "neu":
				e.update(neu=True, agName=w[1])
			elif w[0] == "nicht":
				e["nicht"] = True
			setups[s.name] = e
		return {"ausAngebot": bool(self.gewaehlt.get("ausAngebot")), "ziel": {k: self.gewaehlt[k] for k in ("bauteil", "fb", "revision", "teilenummer", "bezeichnung")}, "setups": setups, "auto": self.ein.itemById("auto").value}


def _plan_anlegen(d):
	"""Fehlt am Bauteil der Arbeitsgang, legt CNC One ihn jetzt an. Liefert den Text für die Meldung."""
	neu = [w for w in d["setups"].values() if w.pop("neu", False)]
	if neu:
		namen = list(dict.fromkeys(w["agName"] for w in neu))
		ags = {a["name"].lower(): a for a in _fragen("plan_anlegen", {"bauteil": d["ziel"]["bauteil"], "namen": json.dumps(namen)}, zeit=20)}
		for w in neu:
			w["ag"] = ags[w["agName"].lower()]["id"]
		return "Am Bauteil angelegt: " + ", ".join(namen) + " (Zeiten bitte in CNC One nachtragen)."
	if d.get("ausAngebot") and any(w["ag"] for w in d["setups"].values()):
		_fragen("plan_anlegen", {"bauteil": d["ziel"]["bauteil"]}, zeit=20)
		return "Der Arbeitsplan aus dem Angebot steht jetzt am Bauteil."
	return ""


def _dialog_fertig(d):
	design, cam, _ziel = _dokument()
	if not design:
		return
	_verknuepfen(design, d["ziel"], d["auto"])
	try:
		angelegt = _plan_anlegen(d)
	except Exception as e:
		# nichts merken: Beim nächsten Mal wird wieder gefragt
		_log(traceback.format_exc())
		_hinweis("Es wurde nichts gesendet, weil sich der Arbeitsgang nicht anlegen ließ:\n" + _fehlertext(e))
		return
	for s in _setups(cam):
		if s.name in d["setups"]:
			# Offenes bleibt offen (ohne „ag“ und „nicht“), nur die Bildwahl wird gemerkt
			s.attributes.add(GRUPPE, "arbeitsgang", json.dumps(d["setups"][s.name]))
	global _letzter_blick
	_letzter_blick = 0.0
	offen = [n for n, w in d["setups"].items() if not _entschieden(w)]
	_senden({n: w for n, w in d["setups"].items() if w["ag"]}, False, angelegt=angelegt, offen=offen)
	_hinschauen()


class _Bei:
	"""Baut aus einer Funktion den passenden Fusion-Handler und hält ihn am Leben. `nebenbei`: läuft ohne Zutun des
	Benutzers mit, ein Fehler wird deshalb nur einmal gezeigt und stört nicht nach jedem Befehl."""

	def __new__(cls, basis, funktion, nebenbei=False):
		class H(basis):
			def notify(self, args):
				try:
					funktion(args)
				except Exception:
					_log(traceback.format_exc())
					_hinweis("In CNC One ist etwas schiefgegangen:\n" + traceback.format_exc(), einmal=nebenbei)

		h = H()
		_handler.append(h)
		return h


def _befehl_offen(args):
	befehl = args.command
	d = Dialog(befehl)
	befehl.isExecutedWhenPreEmpted = False
	befehl.okButtonText = "Senden"
	befehl.setDialogInitialSize(460, 600)
	d.aufbauen()
	_dialog["offen"] = True

	def ausfuehren(_a):
		e = d.ergebnis()
		_melden(dialog=e) if e else _melden(fehler="Es wurde kein Bauteil gewählt, deshalb wurde nichts gesendet.")

	def pruefen(a):
		a.areInputsValid = d.gueltig()

	befehl.validateInputs.add(_Bei(adsk.core.ValidateInputsEventHandler, pruefen, nebenbei=True))
	befehl.destroy.add(_Bei(adsk.core.CommandEventHandler, lambda _a: _dialog.update(offen=False), nebenbei=True))
	befehl.inputChanged.add(_Bei(adsk.core.InputChangedEventHandler, lambda a: d.geaendert(a.input)))
	befehl.execute.add(_Bei(adsk.core.CommandEventHandler, ausfuehren))


def _symbole():
	"""Kleines Symbol für den Knopf (roter Pfeil nach oben), beim Start erzeugt: So bleibt das Add-in bei zwei Dateien."""
	ordner = os.path.join(ARBEITSORDNER, "symbole")
	os.makedirs(ordner, exist_ok=True)
	for n in (16, 32, 64):
		zeilen = b""
		for y in range(n):
			zeilen += b"\x00"
			for x in range(n):
				u, v = abs((x + 0.5) / n - 0.5), (y + 0.5) / n
				pfeil = (0.1 < v < 0.5 and u < v - 0.1) or (0.5 <= v < 0.75 and u < 0.13) or (0.82 < v < 0.94 and u < 0.38)
				zeilen += b"\xe2\x23\x1a\xff" if pfeil else b"\x00\x00\x00\x00"

		def stueck(art, d):
			return struct.pack(">I", len(d)) + art + d + struct.pack(">I", zlib.crc32(art + d))

		with open(os.path.join(ordner, f"{n}x{n}.png"), "wb") as f:
			f.write(b"\x89PNG\r\n\x1a\n" + stueck(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + stueck(b"IDAT", zlib.compress(zeilen)) + stueck(b"IEND", b""))
	return ordner


def _leisten():
	"""Wo der Knopf hinkommt: Schnellzugriff ganz oben (immer sichtbar) und, wenn vorhanden, bei „Aktionen“ der Fertigung."""
	out = []
	for hole in (lambda: ui.toolbars.itemById("QAT"), lambda: ui.workspaces.itemById("CAMEnvironment").toolbarPanels.itemById("CAMActionPanel")):
		try:
			x = hole()
			if x:
				out.append(x.controls)
		except Exception:
			pass
	return out


def _knopf_anlegen():
	_knopf_weg()
	d = ui.commandDefinitions.addButtonDefinition(BEFEHL, "An CNC One senden", "CNC-Programm und Rüstblatt an den Arbeitsgang in CNC One schicken", _symbole())
	d.commandCreated.add(_Bei(adsk.core.CommandCreatedEventHandler, _befehl_offen))
	for c in _leisten():
		k = c.addCommand(d)
		try:
			k.isPromoted = True
		except Exception:
			pass


def _knopf_weg():
	for c in _leisten():
		k = _suche(lambda: c.itemById(BEFEHL))
		if k:
			k.deleteMe()
	d = _suche(lambda: ui.commandDefinitions.itemById(BEFEHL))
	if d:
		d.deleteMe()


def _ergebnis_zeigen(e):
	for z in e["ok"]:
		_log("gesendet: " + z)
	text = []
	if e["ok"] and not e["auto"]:
		text.append("An CNC One gesendet:\n" + "\n".join(e["ok"]))
	if e.get("angelegt"):
		text.append(e["angelegt"])
	if e["hinweise"]:
		text.append("Dort nicht geändert:\n" + "\n".join(e["hinweise"]))
	if e["fehler"]:
		text.append("Nicht gesendet (nochmal mit „An CNC One senden“):\n" + "\n".join(e["fehler"]))
	if text:
		_hinweis("\n\n".join(text), einmal=e["auto"] and not e["fehler"])


class Oeffnen(adsk.core.CustomEventHandler):
	"""Läuft im Hauptfaden von Fusion: nur dort darf die Fusion-API benutzt werden."""

	def notify(self, args):
		try:
			d = json.loads(args.additionalInfo)
			if d.get("fehler"):
				ui.messageBox(d["fehler"], "CNC One")
				return
			for name, tun in (("fassung", _aktualisieren), ("ergebnis", _ergebnis_zeigen), ("dialog", _dialog_fertig), ("gepostet", _gepostet)):
				if name in d:
					tun(d[name])
					return
			try:
				_oeffnen(d)
			except Exception:
				# Notweg: wie bisher als eigene Konstruktion öffnen (ohne Rohteil)
				_log(traceback.format_exc())
				im = app.importManager
				im.importToNewDocument(im.createSTEPImportOptions(d["pfad"]))
				_verknuepfen(_dokument()[0], d.get("ziel"))
			_log(f"geöffnet: {d.get('name') or d['pfad']}")
		except Exception:
			ui.messageBox("Das hat nicht geklappt:\n" + traceback.format_exc(), "CNC One")


def run(context):
	global app, ui
	app = adsk.core.Application.get()
	ui = app.userInterface
	try:
		ereignis = app.registerCustomEvent(EREIGNIS)
		h = Oeffnen()
		ereignis.add(h)
		_handler.append(h)
		_stopp.clear()
		_knopf_anlegen()
		ui.commandTerminated.add(_Bei(adsk.core.ApplicationCommandEventHandler, lambda _a: _hinschauen(), nebenbei=True))
		for faden in (Abholer, Versender, Beobachter):
			faden().start()
	except Exception:
		ui.messageBox("CNC One ließ sich nicht starten:\n" + traceback.format_exc(), "CNC One")


def stop(context):
	_stopp.set()
	try:
		_knopf_weg()
	except Exception:
		pass
	try:
		app.unregisterCustomEvent(EREIGNIS)
	except Exception:
		pass
	_handler.clear()
