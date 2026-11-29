"""CNC One für Fusion: öffnet STEP-Modelle aus CNC One direkt in Fusion.

Im 3D-Viewer von CNC One gibt es den Knopf „In Fusion öffnen“. Das Add-in fragt alle zwei Sekunden beim Server nach
(mit dem Schlüssel des Benutzers aus config.json), lädt wartende Modelle in einen Arbeitsordner und öffnet sie in Fusion
als neue Konstruktion: das Modell als Komponente mit seinem Dateinamen, dazu (wenn im Viewer eingeblendet) das Rohteil
als eigene Komponente „Rohteil …“ an der richtigen Stelle (im CAM-Setup als Rohteil aus Körper wählbar). Eingerichtet wird es aus CNC One unter „Meine Einstellungen → Fusion“.

config.json (liegt neben dieser Datei): {"server": "http://…", "schluessel": "cnc1_…"} – eigener Schlüssel dieses PCs,
gilt nur fürs Abholen der Modelle und lässt sich in CNC One je PC sperren.
Arbeitsordner der Modelle: %TEMP%\\CNC One (wird beim Start von älteren Dateien befreit)."""

import json
import os
import re
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request

import adsk.core
import adsk.fusion

EREIGNIS = "CNCOneModellOeffnen"
HIER = os.path.dirname(os.path.abspath(__file__))
ARBEITSORDNER = os.path.join(tempfile.gettempdir(), "CNC One")
TAKT = 2  # Sekunden zwischen zwei Abfragen
PAUSE_BEI_FEHLER = 15

app = None
ui = None
_handler = []
_stopp = threading.Event()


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


def _aufruf(cfg, methode, daten=None):
	url = cfg["server"].rstrip("/") + "/api/method/" + methode
	anfrage = urllib.request.Request(
		url, data=urllib.parse.urlencode(daten or {}).encode(),
		headers={"X-CNCOne-Key": cfg["schluessel"], "Accept": "application/json"},
	)
	with urllib.request.urlopen(anfrage, timeout=120) as antwort:
		return antwort.read()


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
					_melden(pfad=pfad, name=a.get("name") or "", rohteil=a.get("rohteil"))
			except urllib.error.HTTPError as e:
				warten = PAUSE_BEI_FEHLER
				if e.code == 401 and not gemeldet:
					gemeldet = True
					_melden(fehler="CNC One lehnt den Schlüssel dieses PCs ab (gesperrt oder ersetzt). Bitte in CNC One unter „Meine Einstellungen → Fusion“ den PC neu einrichten.")
				_log(f"Server antwortet mit {e.code}")
			except Exception:
				warten = PAUSE_BEI_FEHLER  # Server gerade nicht erreichbar: später weiter versuchen
				_log(traceback.format_exc())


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


class Oeffnen(adsk.core.CustomEventHandler):
	"""Läuft im Hauptfaden von Fusion: nur dort darf die Fusion-API benutzt werden."""

	def notify(self, args):
		try:
			d = json.loads(args.additionalInfo)
			if d.get("fehler"):
				ui.messageBox(d["fehler"], "CNC One")
				return
			try:
				_oeffnen(d)
			except Exception:
				# Notweg: wie bisher als eigene Konstruktion öffnen (ohne Rohteil)
				_log(traceback.format_exc())
				im = app.importManager
				im.importToNewDocument(im.createSTEPImportOptions(d["pfad"]))
			_log(f"geöffnet: {d.get('name') or d['pfad']}")
		except Exception:
			ui.messageBox("Das Modell ließ sich nicht öffnen:\n" + traceback.format_exc(), "CNC One")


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
		Abholer().start()
	except Exception:
		ui.messageBox("CNC One ließ sich nicht starten:\n" + traceback.format_exc(), "CNC One")


def stop(context):
	_stopp.set()
	try:
		app.unregisterCustomEvent(EREIGNIS)
	except Exception:
		pass
	_handler.clear()
