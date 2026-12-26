"""STEP-Modelle in Fusion öffnen: PC einrichten (eigener Schlüssel), bereitstellen, vom Add-in abholen, Datei laden, sperren."""

import importlib.util
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from io import BytesIO
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from werkzeug.datastructures import FileStorage

from cnc_one.api import fusion
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen

BENUTZER = "zz-fusion-test@example.com"


class TestFusion(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.vorher = dateien_vorher()
		if not frappe.db.exists("User", BENUTZER):
			frappe.get_doc({"doctype": "User", "email": BENUTZER, "first_name": "ZZ Fusion", "send_welcome_email": 0, "roles": [{"role": "CNC Vertrieb"}]}).insert(ignore_permissions=True)
		self.datei = frappe.get_doc({"doctype": "File", "file_name": "ZZ-Fusion-Teil.step", "is_private": 0, "content": b"ISO-10303-21;\nEND-ISO-10303-21;\n"}).insert()
		self.anderes = frappe.get_doc({"doctype": "File", "file_name": "ZZ-Fusion-Anderes.step", "is_private": 0, "content": b"ISO-10303-21;\n"}).insert()
		self._cache_leeren()
		frappe.set_user(BENUTZER)

	def tearDown(self):
		frappe.set_user("Administrator")
		self._cache_leeren()
		eigene_dateien_loeschen(self.vorher)
		frappe.db.rollback()

	def _cache_leeren(self):
		for art in ("auftraege", "gesehen", "frei"):
			frappe.cache.delete_value(fusion._schluessel(art, BENUTZER))

	@contextmanager
	def addin(self, schluessel):
		"""Aufruf wie vom Add-in: ohne Anmeldung, nur mit dem Schlüssel im Kopf."""
		frappe.set_user("Guest")
		try:
			with patch.object(frappe, "get_request_header", lambda k, d=None: schluessel if k == fusion.KOPF else d):
				yield
		finally:
			frappe.set_user(BENUTZER)

	def _befehl_schluessel(self, befehl):
		return json.loads(befehl.split("'")[-4])["schluessel"]

	def test_einrichten_abholen_laden_sperren(self):
		r = fusion.einrichten("CAM-PC Halle")
		key = self._befehl_schluessel(r["befehl"])
		self.assertTrue(key.startswith("cnc1_"))
		z = frappe.get_doc("Fusion Zugang", r["zugang"]["id"])
		self.assertEqual((z.benutzer, z.bezeichnung), (BENUTZER, "CAM-PC Halle"))
		self.assertEqual(z.schluessel_hash, fusion.fingerabdruck(key))
		self.assertNotIn(key, json.dumps(z.as_dict(), default=str))  # nur der Fingerabdruck

		self.assertFalse(fusion.oeffnen(self.datei.file_url, "ZZ-100 Flansch")["verbunden"])
		with self.addin(key):
			auftraege = fusion.abholen()
			self.assertEqual(frappe.session.user, BENUTZER)
		self.assertEqual([a["name"] for a in auftraege], ["ZZ-100 Flansch"])
		self.assertTrue(fusion.zugaenge()["zugaenge"][0]["verbunden"])
		with self.addin(key):
			self.assertEqual(fusion.abholen(), [])  # abgeholt ist abgeholt
			fusion.datei(self.datei.file_url)
			self.assertEqual(frappe.local.response.filecontent, b"ISO-10303-21;\nEND-ISO-10303-21;\n")
			# nur Modelle, die gerade an Fusion geschickt wurden
			with self.assertRaises(frappe.PermissionError):
				fusion.datei(self.anderes.file_url)

		fusion.sperren(z.name)
		with self.addin(key), self.assertRaises(frappe.AuthenticationError):
			fusion.abholen()

	def test_ohne_oder_mit_falschem_schluessel(self):
		for falsch in ("", "irgendwas", "cnc1_falsch"):
			with self.addin(falsch), self.assertRaises(frappe.AuthenticationError):
				fusion.abholen()
			with self.addin(falsch), self.assertRaises(frappe.AuthenticationError):
				fusion.datei(self.datei.file_url)

	def test_jeder_pc_eigener_schluessel_fremde_nicht_sperrbar(self):
		a = fusion.einrichten("PC A")
		b = fusion.einrichten("PC B")
		self.assertNotEqual(self._befehl_schluessel(a["befehl"]), self._befehl_schluessel(b["befehl"]))
		self.assertEqual([z["bezeichnung"] for z in fusion.zugaenge()["zugaenge"]], ["PC A", "PC B"])
		fusion.sperren(a["zugang"]["id"])
		with self.addin(self._befehl_schluessel(b["befehl"])):
			self.assertEqual(fusion.abholen(), [])  # B läuft weiter
		frappe.set_user("Administrator")
		fremd = frappe.get_doc({"doctype": "Fusion Zugang", "benutzer": "Administrator", "bezeichnung": "Fremd", "schluessel_hash": "x" * 64}).insert()
		frappe.set_user(BENUTZER)
		with self.assertRaises(frappe.PermissionError):
			fusion.sperren(fremd.name)
		with self.assertRaises(frappe.ValidationError):
			fusion.einrichten("  ")

	def test_nur_step_und_vorhandene_dateien(self):
		with self.assertRaises(frappe.ValidationError):
			fusion.oeffnen("/private/files/zeichnung.pdf")
		with self.assertRaises(frappe.PermissionError):
			fusion.oeffnen("/private/files/gibt-es-nicht-zz.step")

	def test_alte_auftraege_verfallen(self):
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		fusion.oeffnen(self.datei.file_url)
		roh = json.loads(frappe.cache.get_value(fusion._schluessel("auftraege")))
		roh[0]["zeit"] -= fusion.WARTEN_SEK + 1
		frappe.cache.set_value(fusion._schluessel("auftraege"), json.dumps(roh))
		with self.addin(key):
			self.assertEqual(fusion.abholen(), [])

	def test_einrichtungsbefehl(self):
		b = fusion.einrichtungsbefehl("http://192.0.2.1", "cnc1_abc")
		self.assertIn("AddIns\\CNCOne", b)
		self.assertIn("http://192.0.2.1/assets/cnc_one/fusion/CNCOne/$f", b)
		self.assertIn('{"server": "http://192.0.2.1", "schluessel": "cnc1_abc"}', b)
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			fusion.einrichten("PC")  # nicht als Administrator

	def test_rohteil_wird_mitgegeben_und_geprueft(self):
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		quader = {"art": "Quader", "mitte": [25, 20, 11], "richtungX": [1, 0, 0], "richtungY": [0, 1, 0], "masse": [52, 40, 22], "text": "Quader 52 × 40 × 22"}
		fusion.oeffnen(self.datei.file_url, "ZZ-100", json.dumps(quader))
		rund = {"art": "Rund", "von": [0, 0, 0], "bis": [0, 0, 60], "durchmesser": 50, "text": "Rund ⌀50 × 60"}
		fusion.oeffnen(self.datei.file_url, "ZZ-100", json.dumps(rund))
		fusion.oeffnen(self.datei.file_url, "ZZ-100")
		with self.addin(key):
			a = fusion.abholen()
		self.assertEqual([x["rohteil"] for x in a], [quader, rund, None])
		self.assertEqual(a[0]["datei"], "ZZ-Fusion-Teil.step")  # Dateiname fürs Add-in
		for kaputt in ('{"art": "Quader"}', '{"art": "Rund", "von": [0,0,0], "bis": [0,0,0], "durchmesser": 5}', '{"art": "Rund", "von": [0,0,0], "bis": [0,0,1], "durchmesser": -5}', "kein json", '{"art": "Kugel"}'):
			with self.assertRaises(frappe.ValidationError):
				fusion.oeffnen(self.datei.file_url, "ZZ", kaputt)

	def test_aktualisierungsbefehl_ohne_schluessel(self):
		b = fusion.aktualisierungsbefehl("http://192.0.2.1")
		self.assertIn("http://192.0.2.1/assets/cnc_one/fusion/CNCOne/$f", b)
		self.assertNotIn("config.json", b)

	def test_verknuepfung_ziele_und_senden(self):
		from cnc_one.api import bauteil

		frappe.set_user("Administrator")
		kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Fusionkunde"}).insert().name
		bt = bauteil.plan_setzen(kunde, "ZZ-FUS_77", [{"id": "zz-f1", "name": "Fräsen", "typ": "intern"}, {"id": "zz-f2", "name": "Eloxieren", "typ": "fremd"}], "ZZ Platte").name
		frappe.set_user(BENUTZER)
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		fusion.oeffnen(self.datei.file_url, "ZZ", bauteil=bt, revision="")
		fusion.oeffnen(self.datei.file_url, "ZZ", bauteil="BT-gibt-es-nicht")
		with self.addin(key):
			a, ohne = fusion.abholen()
			self.assertIsNone(ohne["ziel"])
			self.assertEqual((a["ziel"]["bauteil"], a["ziel"]["fb"], a["ziel"]["teilenummer"]), (bt, "", "ZZ-FUS_77"))
			z = fusion.ziele(bauteil=bt)[0]
			self.assertEqual([(x["nr"], x["name"]) for x in z["ags"]], [(1, "Fräsen")])  # nur eigene Arbeitsgänge
			self.assertEqual([x["bauteil"] for x in fusion.ziele("FUS_77")], [bt])
			self.assertEqual(fusion.ziele("FUS%77"), [])  # Platzhalter gelten als Zeichen
			self.assertEqual(fusion.ziele("ZZ"), [])
			datei = FileStorage(BytesIO(b"\x89PNG\r\n\x1a\nzz"), filename="Rüstblatt Setup1.png")
			angaben = json.dumps({"setup": "Setup1", "werkzeuge": [{"nr": 12, "text": "Schaftfräser", "durchmesser": "10 mm", "auskragung": "35 mm", "x": 1}, "quatsch"]})
			with patch.object(frappe.local, "request", frappe._dict(files={"file": datei}), create=True):
				r = fusion.senden("zz-f1", bauteil=bt, angaben=angaben)
			self.assertEqual(r["orte"], ["Bauteil"])
		e = fusion.programm.fuer(bauteil=bt)["ags"]["zz-f1"]["programme"][0]
		self.assertEqual((e["name"], e["bemerkung"]), ("Rüstblatt Setup1.png", "aus Fusion"))
		self.assertEqual(e["angaben"], {"setup": "Setup1", "werkzeuge": [{"nr": "12", "text": "Schaftfräser", "durchmesser": "10 mm", "auskragung": "35 mm"}]})
		for aufruf in (lambda: fusion.ziele("FUS_77"), lambda: fusion.senden("zz-f1", bauteil=bt), fusion.fassung):
			with self.addin("cnc1_falsch"), self.assertRaises(frappe.AuthenticationError):
				aufruf()
		with self.addin(key):
			self.assertEqual({len(x) for x in fusion.fassung().values()}, {64})

	# ------------------------------------------------------------- Bauteil ohne Arbeitsplan
	def _bauteil(self, nr, plan=()):
		from cnc_one.api import bauteil

		frappe.set_user("Administrator")
		kunde = frappe.db.get_value("Kunde", {"kundenname": "ZZ Fusionkunde"}) or frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Fusionkunde"}).insert().name
		for art in ("Fräsen", "Drehen"):
			if not frappe.db.exists("Arbeitsgangart", {"bezeichnung": art}):
				frappe.get_doc({"doctype": "Arbeitsgangart", "bezeichnung": art, "typ": "Intern", "aktiv": 1}).insert()
		name = bauteil.plan_setzen(kunde, nr, list(plan), "ZZ Platte").name
		frappe.set_user(BENUTZER)
		return name

	def _plan(self, bt):
		return [(a.bezeichnung, a.typ) for a in frappe.get_doc("Bauteil", bt).arbeitsplan]

	def test_plan_anlegen(self):
		bt = self._bauteil("ZZ-FUS-LEER", [{"id": "zz-e", "name": "Eloxieren", "typ": "fremd"}])
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		with self.addin("cnc1_falsch"), self.assertRaises(frappe.AuthenticationError):
			fusion.plan_anlegen(bt, '["Fräsen"]')
		with self.addin(key):
			z = fusion.ziele(bauteil=bt)[0]
			self.assertEqual(z["ags"], [])
			self.assertTrue({"Fräsen", "Drehen"} <= set(z["arten"]))
			self.assertNotIn("Eloxieren", z["arten"])  # nur eigene Arbeitsgänge
			with self.assertRaises(frappe.ValidationError):
				fusion.plan_anlegen(bt, '["ZZ gibt es nicht"]')
			ags = fusion.plan_anlegen(bt, '["Fräsen", "Fräsen"]')
			self.assertEqual([a["name"] for a in ags], ["Fräsen"])
			self.assertEqual(self._plan(bt), [("Fräsen", "Intern"), ("Eloxieren", "Fremd")])
			# noch einmal (Doppelklick, zweiter PC): derselbe Arbeitsgang, ein vorhandener Plan wächst nicht
			self.assertEqual(fusion.plan_anlegen(bt, '["Fräsen"]'), ags)
			for namen in ('["Drehen"]', ""):
				with self.assertRaises(frappe.ValidationError):
					fusion.plan_anlegen(bt, namen)
			self.assertEqual(len(self._plan(bt)), 2)
			self.assertNotIn("arten", fusion.ziele(bauteil=bt)[0])

	def test_plan_aus_angebot_hat_vorrang(self):
		bt = self._bauteil("ZZ-FUS-ANG")
		plan = [{"id": "zz-a1", "name": "Drehen", "typ": "intern", "ruestMin": 30, "stueckMin": 4}, {"id": "zz-a2", "name": "Eloxieren", "typ": "fremd"}, {"id": "zz-a3", "name": "Fräsen", "typ": "intern"}]
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		with patch.object(fusion, "_plan_aus_angebot", lambda b: plan if b == bt else []), self.addin(key):
			z = fusion.ziele(bauteil=bt)[0]
			self.assertTrue(z["ausAngebot"])
			self.assertEqual([(a["nr"], a["name"]) for a in z["ags"]], [(1, "Drehen"), (3, "Fräsen")])
			self.assertEqual([a["id"] for a in fusion.plan_anlegen(bt)], ["zz-a1", "zz-a3"])
		doc = frappe.get_doc("Bauteil", bt)
		self.assertEqual([(a.ag_id, a.ruest_min) for a in doc.arbeitsplan], [("zz-a1", 30), ("zz-a2", 0), ("zz-a3", 0)])

	def test_plan_aus_angebot_abfrage(self):
		self.assertEqual(fusion._plan_aus_angebot("BT-gibt-es-nicht"), [])
		roh = json.dumps({"arbeitsgaenge": [{"id": "x", "name": "Fräsen", "typ": "intern"}]})
		nur_fremd = json.dumps({"arbeitsgaenge": [{"id": "y", "name": "Eloxieren", "typ": "fremd"}]})
		with patch.object(frappe.db, "sql", lambda *a, **k: ((None,), (nur_fremd,), (roh,))):
			self.assertEqual([a["id"] for a in fusion._plan_aus_angebot("BT")], ["x"])

	# ------------------------------------------------------------- Add-in in einem nachgebauten Fusion
	def _addin_mit_server(self, dok, key):
		"""Das echte Add-in; seine Aufrufe gehen statt übers Netz direkt an die Funktionen dieses Servers."""
		a = addin_laden(dok)

		def fragen(methode, daten=None, datei=None, zeit=0):
			with self.addin(key), patch.object(frappe.local, "request", frappe._dict(files={"file": FileStorage(BytesIO(datei[1]), filename=datei[0])} if datei else {}), create=True):
				return getattr(fusion, methode)(**(daten or {}))

		a._fragen = fragen
		return a

	def _verschickt(self, a):
		"""Was der Versender schicken würde, wirklich ablegen: [(Datei, Orte)]."""
		out = []
		while not a._sendungen.empty():
			for d in a._sendungen.get()["dateien"]:
				out.append((d["name"], a._fragen("senden", d["felder"], (d["name"], d["inhalt"]))["orte"]))
		return out

	def test_addin_ohne_arbeitsplan_bis_abgelegt(self):
		"""Der gemeldete Fall: Bauteil ohne Arbeitsplan, 1001.h gepostet, und aus Fassung 2.0.1 ist „nicht senden“ gemerkt."""
		bt = self._bauteil("ZZ-FUS-E2E")
		key = self._befehl_schluessel(fusion.einrichten("PC")["befehl"])
		with tempfile.TemporaryDirectory() as ordner:
			dok = Dokument(ordner, [("Setup1", "fräsen")], {"1001": ["Setup1"]}, bt)
			dok.setups[0].attributes.add("CNCOne", "arbeitsgang", json.dumps({"ag": "", "agName": "", "bild": "auto"}))
			a = self._addin_mit_server(dok, key)
			dok.posten("1001")
			a._gepostet("1001")
			self.assertEqual(dok.befehle, 1)  # die alte leere Wahl blockiert nicht, es wird gefragt
			d = a.Dialog(dok.befehl())
			d.aufbauen()
			self.assertEqual(d.wahl(0), ("neu", "Fräsen"))
			self.assertIn("+ neu", d.ein.itemById("stand").formattedText)
			self.assertTrue(d.gueltig())
			a._dialog_fertig(json.loads(json.dumps(d.ergebnis())))
			self.assertEqual(self._verschickt(a), [("1001.h", ["Bauteil"]), ("Rüstblatt Setup1.png", ["Bauteil"])])
			self.assertEqual(self._plan(bt), [("Fräsen", "Intern")])
			# ab jetzt von selbst, ohne Dialog
			dok.posten("1001", b"BEGIN PGM 1001 MM ; neu")
			a._gepostet("1001")
			self.assertEqual(len(self._verschickt(a)), 2)
			self.assertEqual((dok.befehle, dok.meldungen), (1, []))
		ag = fusion.programm.fuer(bauteil=bt)["ags"].popitem()[1]
		self.assertEqual({p["name"]: p["version"] for p in ag["programme"]}["1001.h"], 2)

	def test_addin_offen_und_nicht_senden(self):
		ags = [{"id": "f1", "nr": 1, "name": "3-Achs-Fräsen"}, {"id": "f2", "nr": 2, "name": "5-Achs-Fräsen"}]
		with tempfile.TemporaryDirectory() as ordner:
			dok = Dokument(ordner, [("Setup1", "fräsen")], {"1001": ["Setup1"]}, "BT-ZZ")
			a = addin_laden(dok)
			a._fragen = lambda m, *x, **k: [{"bauteil": "BT-ZZ", "fb": "", "revision": "", "teilenummer": "ZZ-1", "bezeichnung": "", "ags": ags}]
			dok.posten("1001")
			d = a.Dialog(dok.befehl())
			d.aufbauen()
			self.assertEqual(d.wahl(0), ("offen",))  # zwei passen: nicht raten
			self.assertFalse(d.gueltig())
			self.assertIn("Setup1", d.ein.itemById("stand").formattedText)
			d.ein.itemById("auto").value = False
			self.assertTrue(d.gueltig())  # Automatik ausschalten geht auch ohne Wahl
			a._dialog_fertig(d.ergebnis())
			self.assertIn("Setup1: noch kein Arbeitsgang gewählt", dok.meldungen[-1])
			self.assertFalse(a._entschieden(a._gemerkt(dok.setups[0])))
			# bewusst „nicht senden“: gemerkt, und die Automatik fragt nicht mehr
			d.ein.itemById("auto").value = True
			d.ein.itemById("ag0").waehlen(a.NICHT)
			self.assertTrue(d.gueltig())
			a._dialog_fertig(d.ergebnis())
			self.assertIn("nicht senden", dok.meldungen[-1])
			a._gepostet("1001")
			self.assertEqual((dok.befehle, a._sendungen.empty()), (0, True))
			neu = a.Dialog(dok.befehl())
			neu.aufbauen()
			self.assertEqual(neu.wahl(0), ("nicht",))
			neu.ein.itemById("ag0").waehlen("2. 5-Achs-Fräsen")
			a._dialog_fertig(neu.ergebnis())
			self.assertEqual([x["felder"]["ag_id"] for x in a._sendungen.get()["dateien"]], ["f2", "f2"])

	def test_addin_anlegen_scheitert(self):
		"""Kann CNC One den Arbeitsgang nicht anlegen, wird nichts gesendet und nichts gemerkt."""
		with tempfile.TemporaryDirectory() as ordner:
			dok = Dokument(ordner, [("Setup1", "fräsen")], {"1001": ["Setup1"]}, "BT-ZZ")
			a = addin_laden(dok)
			dok.posten("1001")

			def kaputt(*_a, **_k):
				raise OSError

			a._fragen = kaputt
			a._dialog_fertig({"ziel": {"bauteil": "BT-ZZ"}, "auto": True, "ausAngebot": False, "setups": {"Setup1": {"ag": "", "agName": "Fräsen", "neu": True, "bild": "auto"}}})
			self.assertIn("nicht erreichbar", dok.meldungen[-1])
			self.assertTrue(a._sendungen.empty())
			self.assertIsNone(a._gemerkt(dok.setups[0]))

	def test_addin_vorschlaege(self):
		def vorschlag(setups, namen, arten=()):
			dok = Dokument("", setups, {}, "BT-ZZ")
			a = addin_laden(dok)
			a._fragen = lambda m, *x, **k: [{"bauteil": "BT-ZZ", "fb": "", "revision": "", "teilenummer": "ZZ-1", "bezeichnung": "", "ags": [{"id": str(n), "nr": n, "name": x} for n, x in enumerate(namen)], "arten": list(arten)}]
			d = a.Dialog(dok.befehl())
			d.aufbauen()
			return [w[1]["name"] if w[0] == "ag" else w[1] if w[0] == "neu" else w[0] for w in (d.wahl(i) for i in range(len(setups)))]

		f, t = "fräsen", "drehen"
		self.assertEqual(vorschlag([("Setup1", f)], ["Drehen", "Fräsen", "Entgraten"]), ["Fräsen"])
		self.assertEqual(vorschlag([("Setup1", f), ("Setup2", f)], ["Fräsen", "Entgraten"]), ["Fräsen", "Fräsen"])
		self.assertEqual(vorschlag([("A", t), ("B", f)], ["Fräsen", "Drehen"]), ["Drehen", "Fräsen"])
		self.assertEqual(vorschlag([("A", f), ("B", f)], ["Fräsen S1", "Entgraten", "Fräsen S2"]), ["Fräsen S1", "Fräsen S2"])
		self.assertEqual(vorschlag([("Fräsen S2", f)], ["Fräsen S1", "Fräsen S2"]), ["Fräsen S2"])
		self.assertEqual(vorschlag([("A", f)], ["Fräsen S1", "Fräsen S2"]), ["offen"])
		self.assertEqual(vorschlag([("A", f)], ["Drehen"]), ["offen"])
		self.assertEqual(vorschlag([("A", f)], ["BAZ"]), ["BAZ"])
		self.assertEqual(vorschlag([("A", f)], [], ["Fräsen", "Drehen", "Drehfräsen", "Entgraten"]), ["Fräsen"])
		self.assertEqual(vorschlag([("A", t)], [], ["Fräsen", "Drehen", "Drehfräsen", "Entgraten"]), ["offen"])
		self.assertEqual(vorschlag([("A", f)], []), ["offen"])


# ------------------------------------------------------------------ nachgebautes Fusion (nur was das Add-in benutzt)
class Sammlung(list):
	"""Wie in echtem Fusion: Was es nicht gibt, wirft einen RuntimeError statt None zu liefern."""

	count = property(len)

	def item(self, i):
		return self[i]

	def itemByName(self, *name):
		for x in self:
			if x.name == name[-1]:
				return x
		raise RuntimeError("2 : InternalValidationError : failed to find")


class Attribute(Sammlung):
	def add(self, gruppe, name, wert):
		self[:] = [x for x in self if x.name != name] + [SimpleNamespace(name=name, value=wert)]


class Auswahl(SimpleNamespace):
	def add(self, text, gewaehlt=False, *_symbol):
		self.texte.append(text)
		if gewaehlt:
			self.nr = len(self.texte) - 1

	def clear(self):
		self.texte, self.nr = [], None

	def waehlen(self, text):
		self.nr = self.texte.index(text)

	listItems = property(lambda self: self)
	selectedItem = property(lambda self: None if self.nr is None else SimpleNamespace(index=self.nr, name=self.texte[self.nr]))


class Eingaben(dict):
	itemById = dict.get

	def addStringValueInput(self, id, _name, wert=""):
		self[id] = SimpleNamespace(id=id, value=wert)

	def addBoolValueInput(self, id, _name, _haken, _symbole, wert):
		self[id] = SimpleNamespace(id=id, value=wert)

	def addTextBoxCommandInput(self, id, _name, text, _zeilen, _fest):
		self[id] = SimpleNamespace(id=id, formattedText=text)

	def addDropDownCommandInput(self, id, _name, _art):
		self[id] = Auswahl(id=id, texte=[], nr=None)
		return self[id]


def _parameter(**werte):
	return Sammlung(SimpleNamespace(name=k, value=SimpleNamespace(value=v)) for k, v in werte.items())


class Dokument:
	"""Offenes Dokument mit Aufspannungen [(Name, Art)] und NC-Programmen { Name: [Aufspannungen] }."""

	name = "ZZ-Teil v3"

	def __init__(self, ordner, setups, programme, bauteil):
		self.ordner, self.meldungen, self.befehle = ordner, [], 0
		self.design = SimpleNamespace(attributes=Attribute())
		self.design.attributes.add("CNCOne", "ziel", json.dumps({"bauteil": bauteil, "fb": "", "revision": ""}))
		self.design.attributes.add("CNCOne", "auto", "1")
		self.setups = Sammlung(SimpleNamespace(name=n, operationType=art, attributes=Attribute(), allOperations=Sammlung()) for n, art in setups)
		ops = {s.name: SimpleNamespace(parentSetup=s) for s in self.setups}
		self.ncPrograms = Sammlung(SimpleNamespace(name=n, filteredOperations=[ops[x] for x in s], parameters=_parameter(nc_program_filename=n, nc_program_output_folder=ordner, nc_program_nc_extension=".h")) for n, s in programme.items())

	products = property(lambda self: SimpleNamespace(itemByProductType=lambda t: self.design if t == "DesignProductType" else self))

	def posten(self, name, inhalt=b"BEGIN PGM 1001 MM"):
		with open(os.path.join(self.ordner, name + ".h"), "wb") as f:
			f.write(inhalt)

	def befehl(self):
		return SimpleNamespace(commandInputs=Eingaben())

	def execute(self):
		self.befehle += 1


def addin_laden(dok):
	"""CNCOne.py so laden, wie Fusion es täte, mit `dok` als offenem Dokument."""
	adsk, core, cam, fus = (ModuleType(n) for n in ("adsk", "adsk.core", "adsk.cam", "adsk.fusion"))
	adsk.core, adsk.cam, adsk.fusion = core, cam, fus
	core.CustomEventHandler = object
	core.DropDownStyles = SimpleNamespace(TextListDropDownStyle=0)
	cam.OperationTypes = SimpleNamespace(MillingOperation="fräsen", TurningOperation="drehen")
	cam.CAM = fus.Design = SimpleNamespace(cast=lambda x: x)
	spec = importlib.util.spec_from_file_location("zz_cncone_addin", frappe.get_app_path("cnc_one", "public", "fusion", "CNCOne", "CNCOne.py"))
	a = importlib.util.module_from_spec(spec)
	with patch.dict(sys.modules, {"adsk": adsk, "adsk.core": core, "adsk.cam": cam, "adsk.fusion": fus}), patch.object(sys, "dont_write_bytecode", True):
		spec.loader.exec_module(a)
	a.app = SimpleNamespace(activeDocument=dok, log=lambda _t: None)
	a.ui = SimpleNamespace(messageBox=lambda t, *_a: dok.meldungen.append(t), commandDefinitions=SimpleNamespace(itemById=lambda _i: dok))
	a._bild = lambda _setup, _modus: b"\x89PNG\r\n\x1a\nzz" + str(time.time()).encode()
	return a
