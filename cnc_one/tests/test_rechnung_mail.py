"""Rechnung per Mail an die Rechnungs-E-Mail des Kunden, Liste der ausgelieferten, aber nicht berechneten Aufträge,
Angebotsfrist aus der Anfrage-Mail und die schnelle Kalkulation mit reinen Beträgen."""

from datetime import date, datetime
from unittest.mock import patch

import frappe
from frappe.tests import UnitTestCase

from cnc_one.api import lieferschein, mail as mail_api, rechnung
from cnc_one.logic import angebotsfrist, kalkulation, mail
from cnc_one.tests import test_rechnung as tr  # als Modul: sonst liefen dessen Tests hier ein zweites Mal
from cnc_one.tests.dateischutz import dateien_vorher, eigene_dateien_loeschen


class TestAngebotsfrist(UnitTestCase):
	EINGANG = date(2026, 11, 20)

	def test_datum_hinter_einem_stichwort(self):
		for text, erwartet in [
			("Bitte senden Sie uns Ihr Angebot bis zum 05.12.2026 zu.", date(2026, 12, 5)),
			("Angebotsabgabe: 3.12.", date(2026, 12, 3)),
			("Wir benötigen Ihr Angebot bis spätestens 4. Dezember 2026, Lieferung KW 3/2027.", date(2026, 12, 4)),
			("Please submit your quotation by 2026-12-01.", date(2026, 12, 1)),
			("Rückmeldung bis KW 49 wäre super.", date(2026, 12, 4)),
		]:
			self.assertEqual(angebotsfrist.erkennen(text, self.EINGANG), erwartet, text)

	def test_liefertermine_und_fremde_zahlen_zaehlen_nicht(self):
		for text in [
			"Bitte um Ihr Angebot. Liefertermin 05.12.2026",
			"Angebot mit Liefertermin 10.01.2027",
			"Teile werden ab 01.12. benötigt",
			"Gruß, Tel. 07431 12.34.56",
			"Angebot bis 01.10.2026",  # liegt vor dem Eingang der Mail
			"",
		]:
			self.assertIsNone(angebotsfrist.erkennen(text, self.EINGANG), text)

	def test_jahreswechsel_und_frueheste(self):
		self.assertEqual(angebotsfrist.erkennen("Angebot bis 08.01.", datetime(2026, 12, 20, 9, 0)), date(2027, 1, 8))
		self.assertEqual(angebotsfrist.erkennen("Angebot bis 10.12.2026. Rückmeldung spätestens 07.12.2026", self.EINGANG), date(2026, 12, 7))

	def test_kalkulation_mit_reinen_betraegen(self):
		p = {"menge": 10, "ruestBetrag": 80, "stueckBetrag": 4.5, "messkosten": 0, "inStueckpreis": {}, "staffel": {"aktiv": False}}
		self.assertEqual((kalkulation.ruest_kosten(p), kalkulation.stueck_kosten(p)), (80, 4.5))
		# ältere Kalkulation mit Zeit × Satz zählt weiter mit
		p.update(ruestMin=30, satzRuest=100)
		self.assertEqual(kalkulation.ruest_kosten(p), 130)


class TestRechnungMail(tr.TestRechnung):
	"""Nutzt die Hilfen von TestRechnung (Kunde, Auftrag, Lieferschein, Rechnung); deren Tests laufen dort, nicht hier."""

	def setUp(self):
		super().setUp()
		self.vorher = dateien_vorher()

	def tearDown(self):
		frappe.flags.erechnung_testen = False
		eigene_dateien_loeschen(self.vorher)
		super().tearDown()

	def _eintrag(self, auf):
		return next((x for x in rechnung.nicht_berechnet_ui() if x["auftragId"] == auf["id"]), None)

	def test_komplett_geliefert_aber_nicht_berechnet(self):
		auf = self.auftrag(10)
		self.assertIsNone(self._eintrag(auf))  # noch nichts geliefert
		self.liefern(auf, 10)
		e = self._eintrag(auf)
		self.assertEqual((e["bestellt"], e["geliefert"], e["offen"], e["betrag"], e["entwurf"]), (10, 10, 10, 260.0, ""))
		self.assertEqual(e["kundenbestellnr"], "PO-9")
		r = self.gesamt(auf)
		self.assertEqual(self._eintrag(auf)["entwurf"], r["id"])  # ein Entwurf ist noch keine Rechnung
		rechnung.festschreiben(r["id"])
		self.assertIsNone(self._eintrag(auf))

	def test_teillieferung_steht_nicht_in_der_liste(self):
		auf = self.auftrag(10, nr="ZZ-R3")
		self.liefern(auf, 4)
		self.assertIsNone(self._eintrag(auf))

	def test_rechnung_per_mail_an_die_rechnungsadresse(self):
		frappe.db.set_value("Kunde", self.kunde, "rechnung_email", "rechnung@zz-kunde.de")
		auf = self.auftrag(10)
		r = self.gesamt(auf)
		with self.assertRaises(frappe.ValidationError):
			mail_api.rechnung_vorschlag(r["id"])  # erst festschreiben
		frappe.flags.erechnung_testen = True
		r = rechnung.festschreiben(r["id"])
		v = mail_api.rechnung_vorschlag(r["id"])
		self.assertEqual(v["an"], "rechnung@zz-kunde.de")
		self.assertEqual(v["betreff"], f"Rechnung {r['nummer']} zu Bestellnummer PO-9")
		self.assertIn(f"Rechnung {r['nummer']} zu Bestellnummer PO-9", v["text"])
		self.assertEqual(v["gesendetAm"], "")

		gesendet = []
		with patch.object(mail, "smtp_senden", side_effect=lambda s, m, an, bezug=None: gesendet.append((m, an))), patch.object(mail, "gesendet_ablegen", return_value=""):
			res = mail_api.rechnung_senden(r["id"], v["an"], "", v["betreff"], v["text"])
		msg, an = gesendet[0]
		self.assertEqual(an, ["rechnung@zz-kunde.de"])
		self.assertEqual(msg["Subject"], v["betreff"])
		anhang = [t for t in msg.iter_attachments()]
		self.assertEqual([t.get_filename() for t in anhang], [f"{r['nummer']}.pdf"])
		self.assertTrue(anhang[0].get_content().startswith(b"%PDF"))
		self.assertTrue(res["rechnung"]["gesendetAm"])
		self.assertEqual(res["rechnung"]["gesendetAn"], "rechnung@zz-kunde.de")

	def test_angebotsfrist_am_angebot(self):
		from cnc_one.api import angebot

		a = angebot.entwurf_speichern({"id": None, "kopf": {"kundeId": self.kunde, "angebotsfrist": "2026-12-05"}, "teile": []})
		self.assertEqual(a["kopf"]["angebotsfrist"], "2026-12-05")
		a = angebot.entwurf_speichern({"id": a["id"], "kopf": {"kundeId": self.kunde, "angebotsfrist": ""}, "teile": []})
		self.assertEqual(a["kopf"]["angebotsfrist"], "")

	def test_ohne_rechnungsadresse_an_den_rechnungskontakt(self):
		k = frappe.get_doc("Kunde", self.kunde)
		k.append("kontakte", {"vorname": "Rita", "nachname": "Rechnung", "email": "rita@zz-kunde.de", "ist_rechnungskontakt": 1})
		k.save()
		auf = self.auftrag(5, nr="ZZ-R4")
		frappe.db.set_value("Auftrag", auf["id"], "kundenbestellnr", "")
		r = rechnung.festschreiben(self.gesamt(auf)["id"])
		v = mail_api.rechnung_vorschlag(r["id"])
		self.assertEqual(v["an"], "rita@zz-kunde.de")
		self.assertEqual(v["betreff"], f"Rechnung {r['nummer']} zu Auftrag {auf['id']}")


# die geerbten Tests von TestRechnung hier nicht noch einmal laufen lassen
for _name in [n for n in vars(tr.TestRechnung) if n.startswith("test_")]:
	setattr(TestRechnungMail, _name, None)
