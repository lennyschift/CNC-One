import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import stammdaten


class TestKundenKontakte(IntegrationTestCase):
	"""Ansprechpartner des Kunden in Bereichen (Einkauf, Konstruktion, QS, eigene); Konstrukteur aus der Zeichnung."""

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def anlegen(self, kontakte, bereiche=None):
		d = {"name": "ZZ Kontaktkunde", "kontakte": kontakte}
		if bereiche is not None:
			d["kontaktBereiche"] = bereiche
		return stammdaten.speichern("kunde", d)

	def test_bereiche_und_abteilung(self):
		k = self.anlegen([
			{"nachname": "Einkauf", "email": "ek@zz.de"},
			{"vorname": "Max", "nachname": "Muster", "bereich": "Konstruktion", "abteilung": "TE-3", "telefonnummern": [{"art": "Arbeit", "nummer": "0711 123"}]},
			{"nachname": "Prüfer", "bereich": "Messraum"},
		], ["Messraum", "einkauf", " ", "Messraum"])
		self.assertEqual([(c["nachname"], c["bereich"], c["abteilung"]) for c in k["kontakte"]], [("Einkauf", "Einkauf", ""), ("Muster", "Konstruktion", "TE-3"), ("Prüfer", "Messraum", "")])
		self.assertEqual(k["kontaktBereiche"], ["Messraum"])  # Standardbereiche und doppelte nicht noch einmal

	def test_konstrukteur_aus_der_zeichnung(self):
		k = self.anlegen([{"vorname": "Max", "nachname": "Muster", "bereich": "Konstruktion"}])
		r = stammdaten.kontakt_aus_zeichnung(k["id"], "M. Muster", telefon="0711 4711", abteilung="TE-3")
		self.assertEqual((r["neu"], r["ergaenzt"]), (False, ["Telefon", "Abteilung"]))
		r = stammdaten.kontakt_aus_zeichnung(k["id"], "Schmidt, Erika", telefon="0711 99")
		self.assertTrue(r["neu"])
		d = frappe.get_doc("Kunde", k["id"])
		self.assertEqual([(c.vorname, c.nachname, c.telefon, c.bereich, c.abteilung or "") for c in d.kontakte], [
			("Max", "Muster", "0711 4711", "Konstruktion", "TE-3"), ("Erika", "Schmidt", "0711 99", "Konstruktion", ""),
		])
		# noch einmal: nichts Neues
		self.assertEqual(stammdaten.kontakt_aus_zeichnung(k["id"], "Erika Schmidt"), {"neu": False, "ergaenzt": [], "name": "Erika Schmidt"})
		with self.assertRaises(frappe.ValidationError):
			stammdaten.kontakt_aus_zeichnung(k["id"], "12.03.26")
