"""Werkzeuge aus CNC-Programmen: Heidenhain, Fanuc (NTX), was sich nicht sicher lesen lässt, und der Stand am Arbeitsgang.

Alle Programme hier sind erfunden, es sind keine Kundenprogramme."""

import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import bauteil, programm, stammdaten
from cnc_one.logic import programm as regel
from cnc_one.logic import werkzeuge as leser
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen

HH = '''0 BEGIN PGM ZZ100 MM
1 ; T5 D=10 CR=0 - SCHAFTFRAESER
2 ; TOOL CALL 99 Z S1
3 TOOL DEF 8
4 TOOL CALL 5 Z S3000 F500 ; schruppen
5 TOOL CALL Z S5000
6 TOOL CALL DL+0.1
7 TOOL CALL "FRAESER D10 (LANG); NEU" Z S1
8 TOOL CALL 12.1 Z S900
9 TOOL CALL 0
10 CALL PGM TNC:\\ZZ\\UP1.H
11 END PGM ZZ100 MM
'''
NTX = '''%
O00077001( ZZ TEST )
( T5021 H1 = 21.BOHREN, D21,8 )
( T1053 H4 = SCHRUPPEN )
( T1053 H2 = SCHLICHTEN )
( T0777 H1 = STEHT NUR IM KOPF )
N0G99G18
G0T5021
G361B-90.T0.3
G43H1.
T1053
G0T1053
G361B0.D0.T3
G43H4.
T0104
G28H0.
G0T1053
G43H2.
G0T0104
(KOMMENTAR)G1X10.T12.5
G65P9010T44
M98P77002
M30
%
'''


def _l(text, endung=""):
	return leser.lesen(text.replace("\n", "\r\n").encode("cp1252"), endung)


def _nr(p):
	return [w["nr"] or w["name"] for w in p["werkzeuge"]]


class TestLeser(IntegrationTestCase):
	def test_heidenhain(self):
		p = _l(HH, "h")
		self.assertEqual((p["dialekt"], p["gelesen"], p["hinweise"]), ("Heidenhain", True, []))
		# nicht dabei: auskommentiert (99), nur vorgewählt (8), neue Drehzahl, Aufmaß, Werkzeug 0
		self.assertEqual(_nr(p), ["5", "FRAESER D10 (LANG); NEU", "12.1"])
		self.assertEqual(p["werkzeuge"][0]["text"], "schruppen")
		self.assertEqual((p["heisst"], p["ruft"]), (["zz100"], ["up1"]))

	def test_heidenhain_variable_wird_gemeldet(self):
		p = _l("0 BEGIN PGM A MM\n1 TOOL CALL Q5 Z S1\n2 CALL PGM QS3\n3 END PGM A MM")
		self.assertEqual(p["werkzeuge"], [])
		self.assertEqual(len(p["hinweise"]), 2)
		self.assertFalse(leser.zusammenfassen([("a.h", p)])["vollstaendig"])

	def test_fanuc_ntx(self):
		p = _l(NTX, "p-1")
		self.assertEqual(p["dialekt"], "Fanuc")
		# T0.3, T3 (G361), T12.5 und T44 (Makro) sind keine Werkzeuge, T0777 steht nur im Kopf, T0104 = T104
		self.assertEqual(_nr(p), ["5021", "1053", "104"])
		self.assertEqual(p["werkzeuge"][0]["text"], "21.BOHREN, D21,8")
		# mehrere Schneiden desselben Werkzeugs; das vorgewählte T0104 bekommt die Korrektur nicht
		self.assertEqual(p["werkzeuge"][1]["schneiden"], [{"nr": "2", "text": "SCHLICHTEN"}, {"nr": "4", "text": "SCHRUPPEN"}])
		self.assertEqual(p["werkzeuge"][2]["schneiden"], [])
		self.assertEqual((p["heisst"], p["ruft"]), (["77001"], ["77002"]))

	def test_fanuc_wechsel_mit_m6(self):
		p = _l("O0001\nT5\nM6\nT7\nG43H5\nM06T7\nG43 Z5. H07\nT#100\nM30")
		self.assertEqual([(w["nr"], [s["nr"] for s in w["schneiden"]]) for w in p["werkzeuge"]], [("5", ["5"]), ("7", ["7"])])
		self.assertIn("Variable", p["hinweise"][0])

	def test_unbekannte_steuerung_gilt_nicht_als_leer(self):
		for text, endung, dialekt in [("N10 T5 D1\nM30", "mpf", "Siemens"), ('N10 T="FR10"\nM6', "nc", "Siemens"), ("%ZZ G71 *\nN10 T5 G17 S1 *", "i", "Heidenhain DIN/ISO"), ("nur Text", "txt", "")]:
			p = _l(text, endung)
			self.assertEqual((p["dialekt"], p["gelesen"], len(p["hinweise"])), (dialekt, False, 1), text)
			self.assertFalse(leser.zusammenfassen([("a", p)])["vollstaendig"])
		p = _l("G0X0\nT5M6\nG1X1", "nc")  # ohne Kennzeichen: lesen, aber zum Prüfen auffordern
		self.assertEqual((p["dialekt"], _nr(p), len(p["hinweise"])), ("ISO", ["5"], 1))

	def test_zusammenfassen(self):
		haupt, unter = _l(NTX, "p-1"), _l("O77002\nG0T9\nG0T5021\nG43H3\nM99")
		allein = leser.zusammenfassen([("77001.P-1", haupt)])
		self.assertFalse(allein["vollstaendig"])
		self.assertIn("77002", allein["hinweise"][0]["text"])
		beide = leser.zusammenfassen([("77001.P-1", haupt), ("up.P-1", unter)])
		self.assertTrue(beide["vollstaendig"])
		self.assertEqual(_nr(beide), ["5021", "1053", "104", "9"])
		self.assertEqual(beide["werkzeuge"][0]["in"], ["77001.P-1", "up.P-1"])
		self.assertEqual([s["nr"] for s in beide["werkzeuge"][0]["schneiden"]], ["1", "3"])
		# Unterprogramm über den Dateinamen gefunden
		self.assertTrue(leser.zusammenfassen([("a.h", _l(HH, "h")), ("UP1.H", _l("0 BEGIN PGM X MM\n"))])["vollstaendig"])
		self.assertFalse(leser.zusammenfassen([])["vollstaendig"])

	def test_endung_der_ntx(self):
		self.assertIn("p-1", regel.STANDARD_ENDUNGEN)
		self.assertEqual(regel.endungen_bereinigt(".P-1 -x"), (["p-1"], ["-x"]))
		self.assertEqual(regel.datei_pruefen("77001.P-1", b"%", ["p-1"], 1), "")


class TestWerkzeugeAmArbeitsgang(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		programm.einstellungen_speichern("h, nc, p-1", 5)
		kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Werkzeugkunde"}).insert().name
		self.bt = bauteil.plan_setzen(kunde, "ZZ-WZ1", [{"id": "zz-w1", "name": "Fräsen", "typ": "intern"}, {"id": "zz-w2", "name": "Entgraten", "typ": "intern"}], "ZZ Halter").name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def hoch(self, name, text):
		return programm.ablegen(programm._ziel(self.bt, "", schreiben=True), "zz-w1", name, text.encode("cp1252"))

	def ag(self, ag="zz-w1"):
		return programm.fuer(bauteil=self.bt)["ags"][ag]

	def test_stand_liefert_werkzeuge_der_geltenden_version(self):
		self.assertEqual(self.ag()["werkzeuge"], {"werkzeuge": [], "hinweise": [], "vollstaendig": False})
		self.hoch("77001.P-1", NTX)
		self.assertEqual((self.ag()["programme"][0]["dialekt"], _nr(self.ag()["werkzeuge"])), ("Fanuc", ["5021", "1053", "104"]))
		self.hoch("77001.P-1", "O77001\nG0T8\nM30")
		self.assertEqual(_nr(self.ag()["werkzeuge"]), ["8"])
		self.assertTrue(self.ag()["werkzeuge"]["vollstaendig"])

	def test_aeltere_ergebnisse_werden_neu_gelesen(self):
		self.hoch("a.nc", "O1\nG0T8\nM30")
		pid = self.ag()["programme"][0]["programm"]
		for alt in (None, '{"leser": 0, "dialekt": "", "werkzeuge": []}'):
			frappe.db.set_value("CNC Programm", pid, "werkzeuge", alt)
			self.assertEqual(_nr(self.ag()["werkzeuge"]), ["8"])
		self.assertEqual(frappe.parse_json(frappe.db.get_value("CNC Programm", pid, "werkzeuge"))["leser"], leser.LESER)

	def test_fehlende_datei_macht_die_liste_unbekannt(self):
		self.hoch("a.nc", "O1\nG0T8\nM30")
		pid = self.ag()["programme"][0]["programm"]
		frappe.db.set_value("CNC Programm", pid, {"werkzeuge": None, "sha256": "x"})
		w = self.ag()["werkzeuge"]
		self.assertEqual((w["werkzeuge"], w["vollstaendig"]), ([], False))
		self.assertIn("beschädigt", w["hinweise"][0]["text"])

	def test_maschine_steuerung(self):
		d = stammdaten.maschine_ui(frappe.get_doc({"doctype": "Maschine", "maschinenname": "ZZ Fräse", "satz": 1}).insert())
		self.assertEqual((d["steuerung"], d["magazinPlaetze"]), ("", 0))
		doc = frappe.get_doc("Maschine", "ZZ Fräse")
		stammdaten.maschine_setzen(doc, {**d, "steuerung": "Heidenhain", "steuerungTyp": "TNC 640", "magazinPlaetze": 93})
		doc.save()
		d = stammdaten.maschine_ui(frappe.get_doc("Maschine", "ZZ Fräse"))
		self.assertEqual((d["steuerung"], d["steuerungTyp"], d["magazinPlaetze"]), ("Heidenhain", "TNC 640", 93))
