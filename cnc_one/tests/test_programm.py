"""CNC-Programme je Arbeitsgang: Versionen, Bauteil <-> Fertigung, Revisionen, Rechte, nie per Mail."""

import hashlib
import os
from email.message import EmailMessage

import frappe
from frappe.core.doctype.file.utils import find_file_by_url
from frappe.tests import IntegrationTestCase

from cnc_one.api import angebot, auftrag, bauteil, fertigung, programm
from cnc_one.logic import mail, zeichnungsschutz
from cnc_one.logic import programm as regel
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen
from cnc_one.tests.test_angebot import teil
from cnc_one.tests.test_zeichnungsschutz import BUERO, FERTIGUNG, _benutzer

# Heidenhain mit Umlaut in Windows-1252 und CRLF: muss Byte für Byte erhalten bleiben
HAUPT = "0 BEGIN PGM ZZ MM\r\n1 ; Spannung für Fläche A\r\n2 TOOL CALL 12 Z S8000\r\n3 END PGM ZZ MM\r\n".encode("cp1252")
NEU = HAUPT.replace(b"S8000", b"S9000")
UNTER = b"%\nO0002\nM99\n%\n"
PNG = b"\x89PNG\r\n\x1a\nzz-bild"
PLAN = [
	{"id": "zz-b1", "name": "Fräsen", "typ": "intern", "ruestMin": 30, "stueckMin": 2},
	{"id": "zz-b2", "name": "Fräsen", "typ": "intern", "ruestMin": 30, "stueckMin": 2},
	{"id": "zz-b3", "name": "Entgraten", "typ": "intern"},
]


class TestProgrammRegeln(IntegrationTestCase):
	def test_endungen(self):
		self.assertEqual(regel.endungen_bereinigt(".H, *.nc;mpf  h"), (["h", "nc", "mpf"], []))
		self.assertEqual(regel.endungen_bereinigt("nc pdf .STEP exe")[1], ["pdf", "step", "exe"])

	def test_datei_pruefen(self):
		e = ["h", "txt"]
		self.assertEqual(regel.datei_pruefen("a.H", b"x", e, 1), "")
		self.assertIn("nicht erlaubt", regel.datei_pruefen("a.nc", b"x", e, 1))
		self.assertIn("leer", regel.datei_pruefen("a.h", b"", e, 1))
		self.assertIn("zu groß", regel.datei_pruefen("a.h", b"x" * (1024 * 1024 + 1), e, 1))
		self.assertIn("kein CNC-Programm", regel.datei_pruefen("zeichnung.txt", b"%PDF-1.7 ...", e, 1))
		# auch wenn jemand die Endung am Server vorbei erlaubt hätte
		self.assertIn("nicht erlaubt", regel.datei_pruefen("a.pdf", b"x", ["pdf"], 1))
		self.assertEqual(regel.dateiname_sauber("C:\\CAM\\..\\4711 V2.h"), "4711 V2.h")

	def test_arbeitsgaenge_zuordnen(self):
		self.assertEqual(regel.ags_zuordnen([("a", "Fräsen"), ("b", "Fräsen")], [("x", "Fräsen"), ("y", "fräsen ")]), {"a": "x", "b": "y"})
		# gleicher Name verschieden oft: nicht raten
		self.assertEqual(regel.ags_zuordnen([("a", "Fräsen")], [("x", "Fräsen"), ("y", "Fräsen")]), {})
		# dasselbe Programm ist ein sicherer Hinweis, auch bei getauschter Reihenfolge
		self.assertEqual(regel.ags_zuordnen([("a", "Fräsen"), ("b", "Fräsen")], [("x", "Fräsen"), ("y", "Fräsen")], [("a", "y")]), {"a": "y", "b": "x"})

	def test_wirksam_je_revision(self):
		a = {"revision": "A", "bis": None, "seit": "2026-01-01"}
		self.assertEqual(regel.wirksam([a], "a"), ([a], True))
		self.assertEqual(regel.wirksam([a], "B"), ([a], False))
		b = {"revision": "B", "bis": "2026-02-02", "seit": "2026-02-01"}
		self.assertEqual(regel.wirksam([a, b], "B"), ([], True))  # in B bewusst entfernt


class TestProgramm(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		fertigung.vorlage_checkliste_speichern([])
		programm.einstellungen_speichern("h, i, nc, txt", 5)
		self.fertigung = _benutzer(FERTIGUNG, "CNC Fertigung")
		self.buero = _benutzer(BUERO, "CNC Vertrieb")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Programmkunde"}).insert().name
		self.bt = bauteil.plan_setzen(self.kunde, "ZZ-NC1", PLAN, "ZZ Halter").name

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def hoch(self, ag, name="4711.h", daten=HAUPT, fb="", **kw):
		z = programm._ziel("" if fb else self.bt, fb, schreiben=True)
		return programm.ablegen(z, ag, name, daten, **kw)

	def am_bauteil(self, ag):
		return programm.fuer(bauteil=self.bt)["ags"][ag]["programme"]

	def start(self, plan=None):
		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde}, "teile": [teil("t1", teilenummer="ZZ-NC1")]})
		a = angebot.senden(a["id"])
		auf = auftrag.aus_angebot(a["id"], "", [{"angebotKey": a["positionen"][0]["key"], "menge": 5, "termin": "2026-12-01", "arbeitsgaenge": plan or []}])
		return fertigung.starten(auf["id"])["fertigung"][0]

	# ------------------------------------------------------------- Speichern
	def test_bytes_bleiben_und_versionen_zaehlen(self):
		self.assertEqual(self.hoch("zz-b1")["ergebnis"], "neu")
		p = self.am_bauteil("zz-b1")[0]
		self.assertEqual((p["version"], p["art"], p["name"], p["pruefen"]), (1, "Hauptprogramm", "4711.h", False))
		self.assertEqual(programm.inhalt(p["programm"])[1], HAUPT)
		self.assertEqual(self.hoch("zz-b1")["ergebnis"], "unveraendert")
		self.assertEqual(self.hoch("zz-b1", daten=NEU, bemerkung="ZZ schneller")["version"], 2)
		self.hoch("zz-b1", "up1.h", UNTER)
		ps = self.am_bauteil("zz-b1")
		self.assertEqual([(x["name"], x["version"], x["art"]) for x in ps], [("4711.h", 2, "Hauptprogramm"), ("up1.h", 1, "Unterprogramm")])
		v = [x for x in programm.verlauf("zz-b1", bauteil=self.bt) if x["name"] == "4711.h"]
		self.assertEqual([(x["version"], x["aktiv"]) for x in v], [(2, True), (1, False)])
		self.assertIn("ersetzt durch", v[1]["orte"][0]["grund"])
		# der alte Stand bleibt abrufbar und lässt sich wieder verwenden, ohne dass eine dritte Version entsteht
		self.assertEqual(programm.inhalt(v[1]["programm"])[1], HAUPT)
		programm.version_verwenden("zz-b1", v[1]["programm"], bauteil=self.bt)
		self.assertEqual(self.am_bauteil("zz-b1")[0]["version"], 1)
		self.assertEqual(self.hoch("zz-b1", daten=NEU)["version"], 2)

	def test_neue_version_mit_anderem_namen_ersetzt(self):
		self.hoch("zz-b1")
		r = self.hoch("zz-b1", "4711_neu.h", NEU, ersetzt=self.am_bauteil("zz-b1")[0]["id"])
		self.assertEqual((r["version"], r["ergebnis"]), (2, "version"))
		self.assertEqual([x["name"] for x in self.am_bauteil("zz-b1")], ["4711_neu.h"])

	def test_gleicher_inhalt_wie_kundenanhang_bleibt_getrennt(self):
		"""Hing dieselbe Datei schon an einer Kundenmail, ist sie dort weiter gesperrt, das Programm aber abrufbar."""
		ang = frappe.get_doc({"doctype": "Angebot", "kunde": self.kunde}).insert(ignore_mandatory=True).name
		vorher = frappe.get_doc({"doctype": "File", "file_name": "zz-kunde.txt", "is_private": 1, "content": UNTER, "attached_to_doctype": "Angebot", "attached_to_name": ang}).insert()
		self.hoch("zz-b1", "o2.nc", UNTER)
		danach = frappe.get_doc({"doctype": "File", "file_name": "zz-kunde2.txt", "is_private": 1, "content": UNTER, "attached_to_doctype": "Angebot", "attached_to_name": ang}).insert()
		pid = self.am_bauteil("zz-b1")[0]["programm"]
		url = frappe.db.get_value("CNC Programm", pid, "datei")
		self.assertNotIn(url, (vorher.file_url, danach.file_url))
		frappe.set_user(self.fertigung)
		self.assertIsNone(find_file_by_url(vorher.file_url))
		self.assertIsNotNone(find_file_by_url(url))
		self.assertEqual(programm.inhalt(pid)[1], UNTER)

	def test_veraenderte_datei_wird_nicht_ausgeliefert(self):
		self.hoch("zz-b1")
		pid = self.am_bauteil("zz-b1")[0]["programm"]
		pfad = frappe.get_doc("File", {"attached_to_doctype": "CNC Programm", "attached_to_name": pid}).get_full_path()
		with open(pfad, "ab") as f:
			f.write(b"X")
		with self.assertRaises(frappe.ValidationError):
			programm.inhalt(pid)

	def test_rollback_raeumt_die_datei_weg(self):
		frappe.db.savepoint("zz_nc")
		self.hoch("zz-b1")
		pid = self.am_bauteil("zz-b1")[0]["programm"]
		pfad = frappe.get_doc("File", {"attached_to_doctype": "CNC Programm", "attached_to_name": pid}).get_full_path()
		self.assertTrue(os.path.exists(pfad))
		frappe.db.rollback()
		self.assertFalse(os.path.exists(pfad))

	# ------------------------------------------------------------- Fertigung
	def test_fertigung_uebernimmt_und_gibt_zurueck(self):
		self.hoch("zz-b1", "op10.h", HAUPT)
		self.hoch("zz-b2", "op20.h", NEU)
		fb = self.start()
		a1, a2 = fb["arbeitsgaenge"][0]["id"], fb["arbeitsgaenge"][1]["id"]
		self.assertEqual(fb["programme"], {"anzahl": 2, "pruefen": 0})
		st = programm.fuer(fb=fb["id"])
		self.assertEqual([st["ags"][a]["programme"][0]["name"] for a in (a1, a2)], ["op10.h", "op20.h"])
		self.assertFalse(st["ags"][a1]["abweichend"])
		# Änderung an der Maschine: neue Version nur in der Fertigung, das Bauteil merkt davon nichts
		self.assertEqual(self.hoch(a1, "op10.h", UNTER, fb=fb["id"])["version"], 2)
		self.assertEqual(self.am_bauteil("zz-b1")[0]["version"], 1)
		e = programm.fuer(fb=fb["id"])["ags"][a1]
		self.assertEqual((e["abweichend"], e["programme"][0]["amBauteil"], e["programme"][0]["versionAmBauteil"]), (True, "anders", 1))
		# auf Wunsch zurück ans Bauteil
		st = programm.ans_bauteil(fb["id"], a1)["stand"]
		self.assertFalse(st["ags"][a1]["abweichend"])
		self.assertEqual([(x["name"], x["version"]) for x in self.am_bauteil("zz-b1")], [("op10.h", 2)])
		# im Verlauf steht, was in dieser Fertigung galt
		v = programm.verlauf("zz-b1", bauteil=self.bt)
		v1 = next(x for x in v if x["version"] == 1)
		ort = next(o for o in v1["orte"] if o["fb"] == fb["id"])
		self.assertTrue(ort["seit"] and ort["bis"])

	def test_neuer_stand_am_bauteil_wird_angezeigt_und_geholt(self):
		self.hoch("zz-b1")
		fb = self.start()
		a1 = fb["arbeitsgaenge"][0]["id"]
		self.hoch("zz-b1", daten=NEU)
		self.hoch("zz-b1", "up.h", UNTER)
		e = programm.fuer(fb=fb["id"])["ags"][a1]
		self.assertEqual((e["programme"][0]["version"], e["programme"][0]["versionAmBauteil"]), (1, 2))
		self.assertEqual([x["name"] for x in e["nurAmBauteil"]], ["up.h"])
		st = programm.vom_bauteil(fb["id"], a1)["stand"]
		self.assertEqual([(x["name"], x["version"]) for x in st["ags"][a1]["programme"]], [("4711.h", 2), ("up.h", 1)])

	def test_nicht_eindeutiger_arbeitsgang_wird_nicht_geraten(self):
		self.hoch("zz-b2", "op20.h", NEU)
		fb = self.start([{"id": "anders", "name": "Fräsen", "typ": "intern"}])
		a1 = fb["arbeitsgaenge"][0]["id"]
		st = programm.fuer(fb=fb["id"])
		self.assertEqual(st["ags"][a1]["programme"], [])
		self.assertEqual([(x["agId"], x["nr"]) for x in st["amBauteil"]], [("zz-b2", 2)])
		st = programm.vom_bauteil(fb["id"], a1, von_ag="zz-b2")["stand"]
		self.assertEqual(st["ags"][a1]["programme"][0]["name"], "op20.h")
		self.assertEqual(st["amBauteil"], [])

	def test_plan_speichern_behaelt_programme_am_richtigen_arbeitsgang(self):
		self.hoch("zz-b1", "op10.h", HAUPT)
		self.hoch("zz-b2", "op20.h", NEU)
		fb = self.start()
		a1, a2 = fb["arbeitsgaenge"][0]["id"], fb["arbeitsgaenge"][1]["id"]
		# zwei gleichnamige Arbeitsgänge getauscht und den Plan ans Bauteil gespeichert: die Ids am Bauteil sind jetzt neu
		fertigung.arbeitsgang_verschieben(fb["id"], a1, 1)
		fertigung.plan_am_bauteil_speichern(fb["id"])
		self.assertEqual([r.ag_id for r in frappe.get_doc("Bauteil", self.bt).arbeitsplan][:2], [a2, a1])
		self.assertEqual(self.am_bauteil(a1)[0]["name"], "op10.h")
		self.assertEqual(self.am_bauteil(a2)[0]["name"], "op20.h")

	def test_arbeitsgang_weg(self):
		self.hoch("zz-b3", "grat.nc", UNTER)
		# am Bauteil fällt der Arbeitsgang weg: das Programm bleibt sichtbar und lässt sich umhängen
		bauteil.plan_setzen(self.kunde, "ZZ-NC1", PLAN[:2])
		st = programm.fuer(bauteil=self.bt)
		self.assertEqual([(x["name"], x["arbeitsgang"]) for x in st["ohneArbeitsgang"]], [("grat.nc", "Entgraten")])
		st = programm.umhaengen(st["ohneArbeitsgang"][0]["id"], "zz-b1")["stand"]
		self.assertEqual((st["ohneArbeitsgang"], st["ags"]["zz-b1"]["programme"][0]["name"]), ([], "grat.nc"))
		fb = self.start()
		r = fertigung.arbeitsgang_weg(fb["id"], fb["arbeitsgaenge"][0]["id"])["fb"]
		self.assertIsNone(r["programme"])
		self.assertEqual(programm.fuer(fb=fb["id"])["ohneArbeitsgang"], [])

	def test_geloeschte_fertigung_vererbt_nichts(self):
		self.hoch("zz-b1")
		fb = self.start()
		frappe.delete_doc("Fertigungsbauteil", fb["id"], ignore_permissions=True, force=True)
		self.assertFalse(frappe.db.exists("CNC Programm Zuordnung", {"fertigungsbauteil": fb["id"]}))
		self.assertEqual(len(self.am_bauteil("zz-b1")), 1)

	# ------------------------------------------------------------- Revision
	def _revision(self, rev):
		doc = frappe.get_doc("Bauteil", self.bt)
		bauteil.revision_setzen(doc, rev)
		doc.save()

	def test_neue_revision(self):
		self._revision("A")
		self.hoch("zz-b1")
		self.hoch("zz-b1", "up.h", UNTER)
		self._revision("B")
		ps = self.am_bauteil("zz-b1")
		self.assertEqual([(x["pruefen"], x["ausRevision"]) for x in ps], [(True, "A"), (True, "A")])
		# ein Programm für B geändert, das andere für B bestätigt; der Stand für A bleibt
		self.hoch("zz-b1", daten=NEU)
		ps = self.am_bauteil("zz-b1")
		self.assertEqual([(x["name"], x["version"], x["pruefen"]) for x in ps], [("4711.h", 2, False), ("up.h", 1, True)])
		st = programm.geprueft(ps[1]["id"])["stand"]
		p = st["ags"]["zz-b1"]["programme"][1]
		self.assertFalse(p["pruefen"])
		self.assertTrue(p["geprueftVon"] and p["geprueftAm"])
		self._revision("A")
		self.assertEqual([(x["name"], x["version"], x["pruefen"]) for x in self.am_bauteil("zz-b1")], [("4711.h", 1, False), ("up.h", 1, False)])

	def test_entfernen_in_neuer_revision_kommt_nicht_zurueck(self):
		self._revision("A")
		self.hoch("zz-b1")
		self._revision("B")
		programm.entfernen(self.am_bauteil("zz-b1")[0]["id"])
		self.assertEqual(self.am_bauteil("zz-b1"), [])
		self._revision("A")
		self.assertEqual(len(self.am_bauteil("zz-b1")), 1)

	def test_fertigung_nach_revisionswechsel_warnt(self):
		self._revision("A")
		self.hoch("zz-b1")
		self._revision("B")
		fb = self.start()
		p = programm.fuer(fb=fb["id"])["ags"][fb["arbeitsgaenge"][0]["id"]]["programme"][0]
		self.assertEqual((p["pruefen"], p["ausRevision"]), (True, "A"))
		self.assertEqual(fb["programme"], {"anzahl": 1, "pruefen": 1})

	def test_laufende_fertigung_bleibt_bei_ihrer_revision(self):
		"""Unter A gestartet, danach wird das Bauteil auf B gesetzt: der Stand der Fertigung gehört weiter zu A."""
		self._revision("A")
		self.hoch("zz-b1")
		fb = self.start()
		frappe.db.set_value("Fertigungsbauteil", fb["id"], "revision", "")  # ältere Aufträge haben keine Revision
		self._revision("B")
		a1 = fb["arbeitsgaenge"][0]["id"]
		self.assertEqual(programm.fuer(fb=fb["id"])["revision"], "A")
		self.hoch(a1, daten=NEU, fb=fb["id"])
		programm.ans_bauteil(fb["id"], a1)
		p = self.am_bauteil("zz-b1")[0]
		self.assertEqual((p["version"], p["pruefen"], p["ausRevision"]), (2, True, "A"))
		self.assertFalse(frappe.db.exists("CNC Programm Zuordnung", {"bauteil": self.bt, "revision": "B"}))

	# ------------------------------------------------------------- Rechte, Schutz, Mail
	def test_rolle_fertigung_darf_alles_noetige(self):
		self.hoch("zz-b1")
		fb = self.start()
		a1 = fb["arbeitsgaenge"][0]["id"]
		frappe.set_user(self.fertigung)
		p = programm.fuer(fb=fb["id"])["ags"][a1]["programme"][0]
		self.assertEqual(programm.inhalt(p["programm"])[1], HAUPT)
		self.assertEqual(self.hoch(a1, daten=NEU, fb=fb["id"])["version"], 2)
		programm.ans_bauteil(fb["id"], a1)
		self.assertEqual(self.am_bauteil("zz-b1")[0]["version"], 2)
		# die Einstellung bleibt beim Administrator, gespeicherte Versionen lassen sich nicht ändern oder löschen
		with self.assertRaises(frappe.PermissionError):
			programm.einstellungen_speichern("h", 5)
		for recht in ("write", "create", "delete"):
			self.assertFalse(frappe.has_permission("CNC Programm", recht))
		datei = frappe.db.get_value("File", {"attached_to_doctype": "CNC Programm", "attached_to_name": p["programm"]})
		with self.assertRaises(frappe.PermissionError):
			frappe.delete_doc("File", datei)
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			frappe.delete_doc("File", datei)

	def test_ohne_cnc_rolle_kein_zugriff(self):
		self.hoch("zz-b1")
		url = frappe.db.get_value("CNC Programm", self.am_bauteil("zz-b1")[0]["programm"], "datei")
		fremd = _benutzer("zz-buchhaltung@zz-test.invalid", "CNC Buchhaltung")
		frappe.set_user(fremd)
		with self.assertRaises(frappe.PermissionError):
			programm.fuer(bauteil=self.bt)
		self.assertIsNone(find_file_by_url(url))

	def test_originalzeichnung_bleibt_gesperrt(self):
		from cnc_one.tests.test_schwaerzen import text_pdf

		pdf = text_pdf()
		orig = frappe.get_doc({"doctype": "File", "file_name": "zz-nc-zeichnung.pdf", "is_private": 1, "content": pdf, "attached_to_doctype": "Bauteil", "attached_to_name": self.bt}).insert()
		frappe.db.set_value("Bauteil", self.bt, "zeichnung", orig.file_url)
		self.hoch("zz-b1")
		frappe.set_user(self.fertigung)
		self.assertIsNone(find_file_by_url(orig.file_url))
		self.assertTrue(zeichnungsschutz.gesperrt(frappe.get_doc("File", orig.name)))
		# eine Zeichnung lässt sich nicht als „Programm“ ablegen, weder mit Endung pdf noch umbenannt
		for name in ("zeichnung.pdf", "zeichnung.txt"):
			with self.assertRaises(frappe.ValidationError):
				self.hoch("zz-b1", name, pdf)
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):
			programm.einstellungen_speichern("h, pdf", 5)

	def test_programme_gehen_nie_per_mail(self):
		self.hoch("zz-b1")
		msg = EmailMessage()
		msg["Subject"] = "ZZ"
		msg.set_content("ZZ Text")
		msg.add_attachment(b"harmlos", maintype="application", subtype="octet-stream", filename="zz.txt")
		regel.mail_pruefen(msg)
		# auch umbenannt: geprüft wird der Inhalt, und zwar bevor eine Verbindung zum Mailserver entsteht
		msg.add_attachment(HAUPT, maintype="text", subtype="plain", filename="umbenannt.txt")
		with self.assertRaises(frappe.ValidationError) as f:
			mail.smtp_senden(frappe._dict(), msg, ["zz@zz-test.invalid"])
		self.assertIn("CNC-Programm", str(f.exception))

	def test_pruefwert_gespeichert(self):
		self.hoch("zz-b1")
		p = frappe.get_doc("CNC Programm", self.am_bauteil("zz-b1")[0]["programm"])
		self.assertEqual((p.sha256, p.groesse), (hashlib.sha256(HAUPT).hexdigest(), len(HAUPT)))

	# ------------------------------------------------------------- Rüstblatt
	def test_ruestblatt_neben_dem_programm(self):
		self.hoch("zz-b1")
		self.assertEqual(self.hoch("zz-b1", "Spannung.PNG", PNG)["ergebnis"], "neu")
		p = self.am_bauteil("zz-b1")
		self.assertEqual([(x["name"], x["art"]) for x in p], [("4711.h", "Hauptprogramm"), ("Spannung.PNG", "Rüstblatt")])
		# Werkzeuge kommen nur aus dem Programm, und die Übersicht zählt nur Programme
		self.assertTrue(programm.fuer(bauteil=self.bt)["ags"]["zz-b1"]["werkzeuge"]["vollstaendig"])
		fb = self.start()
		a1 = fb["arbeitsgaenge"][0]["id"]
		self.assertEqual(len(programm.fuer(fb=fb["id"])["ags"][a1]["programme"]), 2)
		self.assertEqual(programm.zahl_je_fb()[fb["id"]]["anzahl"], 1)
		self.assertEqual(self.hoch("zz-b1", "Spannung.png", PNG + b"2")["version"], 2)
		# ein Programm nach dem Rüstblatt bleibt Hauptprogramm, die Art lässt sich nicht vertauschen
		self.hoch("zz-b2", "a.png", PNG)
		self.hoch("zz-b2", "a.h")
		self.assertEqual([x["art"] for x in self.am_bauteil("zz-b2")], ["Hauptprogramm", "Rüstblatt"])
		blatt = self.am_bauteil("zz-b2")[1]["id"]
		with self.assertRaises(frappe.ValidationError):
			programm.art_setzen(blatt, "Hauptprogramm")
		with self.assertRaises(frappe.ValidationError):
			self.hoch("zz-b2", "b.h", NEU, ersetzt=blatt)

	def test_ruestblatt_ansehen_nur_echte_bilder(self):
		for name, daten in (("a.png", b"<html>"), ("a.svg", b"<svg/>"), ("a.html", b"<html>"), ("a.pdf", PNG)):
			with self.assertRaises(frappe.ValidationError):
				self.hoch("zz-b1", name, daten)
		self.hoch("zz-b1", "a.png", PNG)
		self.hoch("zz-b1")
		nc, blatt = self.am_bauteil("zz-b1")
		frappe.set_user(self.fertigung)
		programm.ansehen(blatt["programm"])
		r = frappe.local.response
		self.assertEqual((r.filecontent, r.content_type, r.display_content_as), (PNG, "image/png", "inline"))
		with self.assertRaises(frappe.ValidationError):
			programm.ansehen(nc["programm"])

	def test_ruestblatt_nie_die_originalzeichnung(self):
		from cnc_one.tests.test_schwaerzen import text_pdf

		pdf = text_pdf()
		orig = frappe.get_doc({"doctype": "File", "file_name": "zz-rb.pdf", "is_private": 1, "content": pdf, "attached_to_doctype": "Bauteil", "attached_to_name": self.bt}).insert()
		frappe.db.set_value("Bauteil", self.bt, "zeichnung", orig.file_url)
		with self.assertRaises(frappe.ValidationError) as f:
			self.hoch("zz-b1", "spannung.pdf", pdf)
		self.assertIn("Originaldatei", str(f.exception))
		self.assertEqual(self.hoch("zz-b1", "eigenes.pdf", b"%PDF-1.7 zz eigenes")["ergebnis"], "neu")

	def test_ruestblatt_sperrt_keine_mail(self):
		self.hoch("zz-b1", "a.png", PNG)
		msg = EmailMessage()
		msg.set_content("ZZ")
		msg.add_attachment(PNG, maintype="image", subtype="png", filename="foto.png")
		regel.mail_pruefen(msg)

	# ------------------------------------------------------------- aus Fusion verteilen
	def test_verteilen_bauteil_und_offene_fertigung(self):
		fb = self.start()
		a1 = fb["arbeitsgaenge"][0]["id"]
		r = programm.verteilen("zz-b1", "4711.h", HAUPT, bauteil=self.bt, revision="")
		self.assertEqual(r["orte"], ["Bauteil", fb["id"]])
		s = programm.fuer(fb=fb["id"])["ags"][a1]
		self.assertEqual((len(s["programme"]), s["abweichend"]), (1, False))
		# läuft der Arbeitsgang, bleibt dort alles stehen, außer Fusion ist genau mit dieser Fertigung verknüpft
		zeile = frappe.db.get_value("Fertigungsarbeitsgang", {"parent": fb["id"], "ag_id": a1})
		frappe.db.set_value("Fertigungsarbeitsgang", zeile, "status", "Läuft")
		r = programm.verteilen("zz-b1", "4711.h", NEU, bauteil=self.bt, revision="")
		self.assertEqual((r["orte"], len(r["ausgelassen"])), (["Bauteil"], 1))
		self.assertEqual(programm.fuer(fb=fb["id"])["ags"][a1]["programme"][0]["version"], 1)
		r = programm.verteilen(a1, "4711.h", NEU, fb=fb["id"], revision="")
		self.assertEqual(r["orte"], ["Bauteil", fb["id"]])
		self.assertEqual(programm.fuer(fb=fb["id"])["ags"][a1]["programme"][0]["version"], 2)
		# fertig ist fertig: nur noch das Bauteil
		frappe.db.set_value("Fertigungsarbeitsgang", zeile, "status", "Fertig")
		r = programm.verteilen(a1, "4711.h", NEU + b";3\r\n", fb=fb["id"], revision="")
		self.assertEqual(r["orte"], ["Bauteil"])
		self.assertEqual(programm.fuer(fb=fb["id"])["ags"][a1]["programme"][0]["version"], 2)

	def test_verteilen_andere_revision_und_neue_ids(self):
		with self.assertRaises(frappe.ValidationError):
			programm.verteilen("zz-b1", "4711.h", HAUPT, bauteil=self.bt, revision="A")
		# Id aus einem früheren Stand des Plans: nur über einen eindeutigen Namen, „Fräsen“ gibt es zweimal
		self.assertEqual(programm.verteilen("alt", "e.h", HAUPT, bauteil=self.bt, revision="", ag_name="entgraten")["orte"], ["Bauteil"])
		self.assertEqual(self.am_bauteil("zz-b3")[0]["name"], "e.h")
		with self.assertRaises(frappe.ValidationError):
			programm.verteilen("alt", "f.h", HAUPT, bauteil=self.bt, revision="", ag_name="Fräsen")
