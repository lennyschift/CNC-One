from email.message import EmailMessage
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase

from cnc_one.logic import fertigung as regel
from cnc_one.logic import mail
from cnc_one.logic import terminabfrage as ta
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen

KOPF = ["Bestellung", "Pos.", "Materialnummer", "Bezeichnung", "Bestellmenge", "Mengeneinheit", "Bedarfsdatum", "Liefermenge", "Avisiertes Lieferdatum"]


def zz_tabelle(zeilen):
	gelb = ' style="background-color:#ffff99"'
	kopf = "".join(f"<th>{k}</th>" for k in KOPF)
	rumpf = "".join(
		"<tr>" + "".join(f"<td>{w}</td>" for w in z[:7]) + "".join(f"<td{gelb}>{w}</td>" for w in z[7:]) + "</tr>"
		for z in zeilen
	)
	return f"<table><tr>{kopf}</tr>{rumpf}</table>"


ZEILEN = [
	["ZZ6000026121", "00010", "ZZF31103141AB", "COVER_D8,7X11", "100", "ST", "13.10.2026", "32", "27.11.2026"],
	["ZZ6000026537", "00010", "ZZP28109164C", "ROLLER_PRD_D12_62", "24", "ST", "06.11.2026", "24", "01.12.2026"],
	["ZZ6000099999", "00020", "ZZX1", "FREMD", "5", "ST", "01.12.2026", "", ""],
]


def zz_html(zeilen=ZEILEN):
	return (
		"<p>Sehr geehrte Damen und Herren,</p><p>anbei finden Sie unsere aktuelle Übersicht der offenen Bestellungen.</p>"
		"<p>Bitte befüllen Sie nur die gelb markierten Felder der unteren Tabelle.</p>" + zz_tabelle(zeilen)
	)


def zz_mail(mid="<zz-lt-1@zz-kunde.de>", html=None):
	m = EmailMessage()
	m["Subject"] = "Übersicht offene Bestellungen KW 49"
	m["From"] = "Einkauf ZZ <einkauf@zz-kunde.de>"
	m["To"] = "info@zz-cnc.de"
	m["Date"] = "Mon, 30 Nov 2026 07:00:00 +0000"
	m["Message-ID"] = mid
	m.set_content("Bitte Liefertermine eintragen.")
	m.add_alternative(html or zz_html(), subtype="html")
	return m.as_bytes()


class TestTerminabfrageRegeln(UnitTestCase):
	def test_spalten_aus_dem_kopf(self):
		sp = ta.spalten_erkennen(KOPF)
		self.assertEqual(sp, {"avisiert": 8, "liefermenge": 7, "bedarf": 6, "bestellung": 0, "position": 1, "material": 2, "bezeichnung": 3, "bestellmenge": 4, "einheit": 5})
		# andere Reihenfolge und Schreibweise
		sp = ta.spalten_erkennen(["Pos", "Bestell-Nr", "Teilenummer", "Menge", "Lieferdatum"])
		self.assertEqual((sp["position"], sp["bestellung"], sp["material"], sp["bestellmenge"], sp["bedarf"]), (0, 1, 2, 3, 4))

	def test_erkennen_nur_mit_antwortspalten(self):
		tab = [["Hallo"], KOPF, ZEILEN[0]]
		self.assertEqual(ta.erkennen([[["x", "y"]], tab])["tabelle"], 1)
		self.assertEqual(ta.erkennen([tab])["kopf"], 1)
		self.assertIsNone(ta.erkennen([[["Bestellung", "Pos.", "Materialnummer", "Menge"], ["1", "10", "A", "5"]]]))

	def test_zeilen_und_gruppen(self):
		tab = [KOPF, ZEILEN[0], ["ZZ6000026121", "10", "ZZF31103141AB", "COVER", "100", "ST", "13.10.2026", "20", "04.12.2026"], ZEILEN[1]]
		z = ta.zeilen(tab, ta.erkennen([tab]))
		self.assertEqual((z[0]["bestellmenge"], z[0]["liefermenge"], z[0]["avisiert"], z[0]["bedarf"]), (100, 32, "2026-11-27", "2026-10-13"))
		g = ta.gruppieren(z)
		self.assertEqual([len(x["zeilen"]) for x in g], [2, 1])  # 00010 und 10 sind dieselbe Position

	def test_zahlen_und_datum(self):
		self.assertEqual((ta.zahl("1.200"), ta.zahl("32,0"), ta.zahl(""), ta.zahl("x")), (1200, 32, None, None))
		self.assertEqual((ta.datum_iso("1.2.26"), ta.datum_iso("31.02.2026"), ta.datum_de("2026-12-01")), ("2026-02-01", "", "01.12.2026"))
		self.assertEqual((ta.nummer("00010"), ta.nummer(" 6000 026121 "), ta.teilenummer("f311-031.41 ab")), ("10", "6000026121", "F31103141AB"))

	def test_nummer_im_namen_der_position(self):
		from cnc_one.api.terminabfrage import _passt_position

		pos = lambda nr, name: frappe._dict(teilenummer=nr, bezeichnung=name)
		self.assertEqual(_passt_position(pos("", "P28 939 215 AA THREAD PLATE"), "P28939215AA"), 2)
		self.assertEqual(_passt_position(pos("", "BMW-00011-90-3-001"), "BMW-00011-90-3-001"), 2)
		self.assertEqual(_passt_position(pos("", "BMW-00011-90-3-0012"), "BMW-00011-90-3-001"), 0)  # andere Nummer
		self.assertEqual(_passt_position(pos("", "Halter P28 939 215 AA"), "P28939215AA"), 1)
		self.assertEqual(_passt_position(pos("", "Neues Bauteil"), "P28939215AA"), 0)
		self.assertEqual(_passt_position(pos("X-1", "P28 939 215 AA"), "P28939215AA"), 0)  # eigene Teilenummer gilt

	def test_ausfuellen_mit_teillieferung(self):
		html = zz_html()
		erkannt = {"tabelle": 0, "kopf": 0, "spalten": ta.spalten_erkennen(KOPF)}
		neu, anzahl = ta.tabelle_ausfuellen(html, erkannt, {1: [{"menge": 50, "datum": "2026-12-04"}, {"menge": 50, "datum": "2026-12-18"}], 2: [{"menge": 24, "datum": "2026-12-01"}]})
		self.assertEqual(anzahl, 3)
		from bs4 import BeautifulSoup

		trs = BeautifulSoup(neu, "html.parser").find_all("tr")
		self.assertEqual(len(trs), 5)
		texte = [[td.get_text() for td in tr.find_all("td")] for tr in trs[1:]]
		self.assertEqual(texte[0][:7], texte[1][:7])  # graue Zellen der kopierten Zeile gleich
		self.assertEqual((texte[0][7:], texte[1][7:], texte[2][7:]), (["50", "04.12.2026"], ["50", "18.12.2026"], ["24", "01.12.2026"]))
		self.assertIn("#ffff00", trs[1].find_all("td")[7]["style"])
		self.assertEqual(texte[3][7:], ["", ""])  # ohne Antwort unverändert
		# eine weitere Kundenzeile derselben Position ohne Antwort fällt weg
		neu, _n = ta.tabelle_ausfuellen(html, erkannt, {1: [{"menge": 100, "datum": "2026-12-04"}], 2: []})
		self.assertEqual(len(BeautifulSoup(neu, "html.parser").find_all("tr")), 3)

	def test_arbeitstage(self):
		self.assertEqual(str(regel.arbeitstage_zurueck("2026-12-03", 2)), "2026-12-01")  # Do → Di
		self.assertEqual(str(regel.arbeitstage_zurueck("2026-12-07", 2)), "2026-12-03")  # Mo → Do (Wochenende zählt nicht)
		self.assertEqual(str(regel.arbeitstage_zurueck("2026-12-06", 0)), "2026-12-04")  # Sonntag → Freitag
		self.assertEqual(str(regel.arbeitstage_vor("2026-12-03", 2)), "2026-12-07")


class TestTerminabfrage(IntegrationTestCase):
	def setUp(self):
		self._dateien = dateien_vorher()
		frappe.set_user("Administrator")
		self.kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Terminkunde", "kontakte": [{"anrede": "Frau", "nachname": "Einkauf", "email": "einkauf@zz-kunde.de"}]}).insert().name
		s = frappe.get_single("Mail Einstellungen")
		s.update({"benutzer": "info@zz-cnc.de", "absender_name": "ZZ CNC", "imap_server": "zz.invalid", "smtp_server": "smtp.zz.invalid", "smtp_port": 465, "verschluesselung": "SSL/TLS", "stichwoerter": "Anfrage", "gesendet_ordner": "Gesendete Objekte"})
		s.passwort = "zz-geheim"
		s.save()
		frappe.db.set_single_value("Fertigung Einstellungen", "versand_vorlauf", 2)
		self.a1 = self.auftrag("ZZ6000026121", [("ZZF31103141AB", "Cover", 100, "2026-12-10", "10")])
		self.a2 = self.auftrag("ZZ6000026537", [("ZZP28109164C", "Roller", 24, "2026-12-03", ""), ("ZZQ1", "Offen fehlt", 5, "2026-12-20", "20")])

	def tearDown(self):
		frappe.set_user("Administrator")
		eigene_dateien_loeschen(self._dateien)
		frappe.db.rollback()

	def auftrag(self, bnr, positionen):
		doc = frappe.get_doc({"doctype": "Auftrag", "kunde": self.kunde, "status": "Offen", "kundenbestellnr": bnr, "positionen": [
			{"position_key": f"zz-{i}", "teilenummer": t, "bezeichnung": b, "menge": m, "einzelpreis": 1, "liefertermin": lt, "bestellposition": bp}
			for i, (t, b, m, lt, bp) in enumerate(positionen)
		]}).insert()
		for p in doc.positionen:
			frappe.get_doc({"doctype": "Fertigungsbauteil", "auftrag": doc.name, "auftragsposition_key": p.position_key, "kunde": self.kunde, "teilenummer": p.teilenummer, "bezeichnung": p.bezeichnung, "menge": p.menge, "termin": p.liefertermin}).insert()
		return doc

	def test_erkennen_zuordnen_vorschlagen(self):
		from cnc_one.api import terminabfrage

		d = mail.verarbeiten(zz_mail())
		self.assertEqual(frappe.db.get_value("Mail Anfrage", d.name, "kategorie"), "Liefertermine")
		self.assertEqual(d.kunde, self.kunde)
		with patch("cnc_one.api.terminabfrage.today", return_value="2026-11-30"):
			r = terminabfrage.laden(d.name)
		g = {x["kunde"]["bestellung"]: x for x in r["gruppen"]}
		# über Bestellnummer + Position
		self.assertEqual((g["ZZ6000026121"]["auftrag"]["id"], g["ZZ6000026121"]["sicher"]), (self.a1.name, True))
		self.assertEqual(g["ZZ6000026121"]["vorschlag"], [{"menge": 100, "datum": "2026-12-10"}])
		self.assertEqual(g["ZZ6000026121"]["bisher"], [{"menge": 32, "datum": "2026-11-27"}])
		self.assertEqual(g["ZZ6000026121"]["auftrag"]["fertigung"]["fertigBis"], "2026-12-08")
		# ohne Positionsnummer bei uns: über die Teilenummer
		self.assertEqual(g["ZZ6000026537"]["auftrag"]["posKey"], "zz-0")
		self.assertFalse(g["ZZ6000099999"]["auftrag"])
		self.assertEqual([f["teil"]["teilenummer"] for f in r["fehlend"]], ["ZZQ1"])

	def test_termin_vorbei_neuer_vorschlag(self):
		from cnc_one.api import terminabfrage

		self.assertEqual(terminabfrage.vorschlag(10, 0, None, "2026-11-20", None, 2, heute="2026-11-30")[0], [{"menge": 10, "datum": "2026-12-02"}])
		self.assertEqual(terminabfrage.vorschlag(10, 4, 8, "2026-12-20", None, 2, heute="2026-11-30")[0], [{"menge": 6, "datum": "2026-12-20"}])
		self.assertEqual(terminabfrage.vorschlag(10, 10, None, "2026-12-20", None, 2, zuletzt="2026-11-25")[0], [{"menge": 10, "datum": "2026-11-25"}])

	def test_antwort_senden_und_termine_uebernehmen(self):
		from cnc_one.api import terminabfrage
		from cnc_one.tests.test_mail import FakeSmtp

		d = mail.verarbeiten(zz_mail())
		r = terminabfrage.laden(d.name)
		k1 = next(x["schluessel"] for x in r["gruppen"] if x["kunde"]["bestellung"] == "ZZ6000026121")
		zeilen = {k1: [{"menge": 60, "datum": "2026-12-07"}, {"menge": 40, "datum": "2026-12-21"}]}
		terminabfrage.speichern(d.name, zeilen)
		self.assertEqual(terminabfrage.laden(d.name)["gruppen"][0]["antwort"], zeilen[k1])
		v = terminabfrage.vorschau(d.name, zeilen)
		self.assertEqual((v["an"], v["betreff"], v["zeilen"]), ("einkauf@zz-kunde.de", "AW: Übersicht offene Bestellungen KW 49", 2))
		self.assertIn("Sehr geehrte Frau Einkauf", v["text"])
		self.assertIn("07.12.2026", v["html"])
		# die ausgefüllte Tabelle steht in unserer Antwort (vor dem Zitat), das Zitat bleibt wie gekommen
		self.assertLess(v["html"].index("07.12.2026"), v["html"].index("schrieb"))
		self.assertIn("[Tabelle]", v["text"])
		self.assertEqual(v["html"].count("<table"), 2)
		v2 = terminabfrage.vorschau(d.name, zeilen, "Hallo,\n\n[Tabelle]\n\nGruß")
		self.assertLess(v2["html"].index("Hallo"), v2["html"].index("07.12.2026"))
		self.assertLess(v2["html"].index("07.12.2026"), v2["html"].index("Gruß"))
		FakeSmtp.gesendet = []
		with patch.object(mail.smtplib, "SMTP_SSL", FakeSmtp), patch.object(mail, "gesendet_ablegen", return_value=""):
			e = terminabfrage.senden(d.name, v["an"], "", v["betreff"], v["text"], zeilen, 1)
		self.assertEqual(len(FakeSmtp.gesendet), 1)
		klartext = FakeSmtp.gesendet[0]["msg"].get_body(("plain",)).get_content()
		self.assertIn("ZZ6000026121 / 00010", klartext)
		self.assertNotIn("[Tabelle]", klartext)
		self.assertEqual(e["termineGeaendert"], 1)
		self.assertTrue(e["gesendetAm"])
		self.assertEqual(frappe.db.get_value("Mail Anfrage", d.name, "status"), "Beantwortet")
		# frühester Termin geht in Auftrag und Fertigung, Fertig bis rutscht mit
		self.assertEqual(str(frappe.db.get_value("Auftragsposition", {"parent": self.a1.name, "position_key": "zz-0"}, "liefertermin")), "2026-12-07")
		fb = frappe.get_doc("Fertigungsbauteil", {"auftrag": self.a1.name})
		self.assertEqual((str(fb.termin), str(fb.fertig_bis)), ("2026-12-07", "2026-12-03"))

	def test_fertig_bis_von_hand_und_nachziehen(self):
		from cnc_one.api import fertigung

		fb = frappe.get_doc("Fertigungsbauteil", {"auftrag": self.a1.name})
		self.assertEqual(str(fb.fertig_bis), "2026-12-08")
		r = fertigung.felder_speichern(fb.name, {"fertigBis": "2026-12-10"})
		self.assertEqual((r["fb"]["fertigBis"], r["fb"]["fertigBisFest"]), ("2026-12-10", True))
		# Kundentermin ändert sich: Fertig bis bleibt (von Hand)
		regel.termin_an_fertigung(self.a1.name, "zz-0", "2026-12-17")
		self.assertEqual(str(frappe.db.get_value("Fertigungsbauteil", fb.name, "fertig_bis")), "2026-12-10")
		# Fertig bis wieder automatisch
		r = fertigung.felder_speichern(fb.name, {"fertigBis": ""})
		self.assertEqual((r["fb"]["fertigBis"], r["fb"]["fertigBisFest"]), ("2026-12-15", False))
		# zu spät: Kundentermin nachziehen
		fertigung.felder_speichern(fb.name, {"fertigBis": "2026-12-18"})
		r = fertigung.kundentermin_nachziehen(fb.name)
		self.assertEqual((r["fb"]["termin"], r["fb"]["fertigBis"], r["fb"]["fertigBisFest"]), ("2026-12-22", "2026-12-18", False))
		self.assertEqual(str(frappe.db.get_value("Auftragsposition", {"parent": self.a1.name, "position_key": "zz-0"}, "liefertermin")), "2026-12-22")
