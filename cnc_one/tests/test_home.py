import frappe
from frappe.tests import IntegrationTestCase

from cnc_one.api import home


class TestHome(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_anordnung_wird_bereinigt_und_je_benutzer_gespeichert(self):
		roh = [
			{"id": "a", "typ": "kennzahlen", "b": 40, "h": 0, "opt": {"kpis": ["anfragenNeu"]}, "r": 24},
			{"id": "a", "typ": "anfragen"},  # doppelte Id fällt weg
			{"id": "x", "typ": "unbekannt"},
			"kein Fenster",
			{"typ": "notiz", "b": 3, "h": 2, "opt": "falsch"},
		]
		sauber = home.layout_bereinigt(roh)
		# altes Raster (12 Spalten) wird auf 24 Spalten umgerechnet; Breite höchstens 24, Höhe 0 = Standard
		self.assertEqual([(f["typ"], f["b"], f["h"], f["r"]) for f in sauber], [("kennzahlen", 24, 8, 24), ("notiz", 6, 5, 24)])
		self.assertEqual(sauber[0]["opt"], {"kpis": ["anfragenNeu"]})
		self.assertEqual(sauber[1]["opt"], {})
		self.assertTrue(sauber[1]["id"])
		with self.assertRaises(frappe.ValidationError):
			home.layout_bereinigt([{"typ": "notiz", "opt": {"text": "x" * 9000}}])

		home.layout_speichern(sauber)
		self.assertEqual(home.layout(), sauber)
		home.layout_zuruecksetzen()
		self.assertIsNone(home.layout())

	def test_daten_je_fenster_und_beträge_nur_mit_preisrecht(self):
		d = home.daten(["kennzahlen", "anfragen", "checkliste", "liefertermine", "fertigung", "lieferanten", "rechnungen", "unbekannt"])
		self.assertTrue(d["preise"])
		for t in ("kennzahlen", "anfragen", "checkliste", "liefertermine", "fertigung", "lieferanten", "rechnungen"):
			self.assertIsInstance(d[t], (list, dict), t)
		self.assertNotIn("unbekannt", d)
		# Bauteile immer mit Vorschaubild und Material (für das ISO-Zeichen)
		for t in ("checkliste", "liefertermine", "fertigung"):
			for x in d[t][:3]:
				self.assertTrue({"vorschaubild", "material", "bauteilId"} <= set(x), t)
		self.assertIn("umsatzMonat", d["kennzahlen"])

		with self._als_fertigung():
			d = home.daten(["kennzahlen", "rechnungen"])
		self.assertFalse(d["preise"])
		self.assertNotIn("umsatzMonat", d["kennzahlen"])
		self.assertNotIn("auftragsbestand", d["kennzahlen"])
		self.assertIsNone(d["rechnungen"])

	def _als_fertigung(self):
		from contextlib import contextmanager

		@contextmanager
		def ctx():
			email = "zz-home-fertigung@zz.de"
			if not frappe.db.exists("User", email):
				u = frappe.get_doc({"doctype": "User", "email": email, "first_name": "ZZ", "send_welcome_email": 0, "user_type": "System User"}).insert(ignore_permissions=True)
				u.add_roles("CNC Fertigung")
			frappe.set_user(email)
			try:
				yield
			finally:
				frappe.set_user("Administrator")

		return ctx()


class TestAuswertung(IntegrationTestCase):
	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _mails(self):
		# eigene Testdaten: ein ZZ-Kunde und seine Mails im Posteingang mit festem Datum, zwei Kategorien
		kunde = frappe.get_doc({"doctype": "Kunde", "kundenname": "ZZ Auswertung Kunde"}).insert(ignore_permissions=True)
		for i, (tag, kat) in enumerate([("2026-11-02", "Anfrage"), ("2026-11-03", "Anfrage"), ("2026-11-10", "Bestellung"), ("2026-10-05", "Anfrage")]):
			frappe.get_doc({"doctype": "Mail Anfrage", "status": "Neu", "betreff": f"ZZ Auswertung {i}", "von_email": "zz@zz-auswertung.de", "datum": tag, "kategorie": kat, "kunde": kunde.name}).insert(ignore_permissions=True)
		return [{"feld": "kunde", "werte": ["ZZ Auswertung Kunde"]}]

	def test_zeitachse_kw_luecken_und_reihen(self):
		from cnc_one.logic import auswertung

		f = self._mails()
		r = auswertung.auswerten({"quelle": "anfrage", "datum": "datum", "zeitraum": {"art": "frei", "von": "2026-10-26", "bis": "2026-11-15"},
			"x": {"art": "zeit", "einheit": "kw"}, "reihe": "kategorie", "filter": f}, True)
		self.assertEqual([a["label"] for a in r["x"]], ["KW 44", "KW 45", "KW 46"])  # KW 44 ohne Daten bleibt drin
		self.assertEqual({x["name"]: x["werte"] for x in r["reihen"]}, {"Anfrage": [0, 2, 0], "Bestellung": [0, 0, 1]})
		self.assertEqual(r["summe"], 3)

	def test_merkmal_als_achse_top_und_sonstige(self):
		from cnc_one.logic import auswertung

		f = self._mails()
		r = auswertung.auswerten({"quelle": "anfrage", "datum": "datum", "zeitraum": {"art": "alle"}, "x": {"art": "gruppe", "feld": "kategorie"}, "filter": f, "top": 1}, True)
		self.assertEqual([a["label"] for a in r["x"]], ["Anfrage", "Sonstige (1)"])
		self.assertEqual(r["reihen"][0]["werte"], [3, 1])

	def test_nur_erlaubte_namen_und_betraege_nur_mit_preisrecht(self):
		from cnc_one.logic import auswertung

		for falsch in ({"quelle": "tabUser"}, {"quelle": "anfrage", "x": {"art": "gruppe", "feld": "t.name; drop"}}, {"quelle": "rechnung", "wert": "passwort"}, {"quelle": "anfrage", "datum": "creation"}):
			with self.assertRaises(frappe.ValidationError):
				auswertung.auswerten(falsch, True)
		with self.assertRaises(frappe.PermissionError):
			auswertung.auswerten({"quelle": "rechnung", "wert": "netto"}, False)
		self.assertNotIn("netto", auswertung.schema(False)["rechnung"]["werte"])
		r = auswertung.auswerten({"quelle": "rechnung", "wert": "netto", "zeitraum": {"art": "letzte", "n": 12, "einheit": "monat"}}, True)
		self.assertEqual(len(r["x"]), 12)
		self.assertTrue(r["geld"])
		with self.assertRaises(frappe.ValidationError):
			auswertung.auswerten({"quelle": "anfrage", "zeitraum": {"art": "letzte", "n": 520, "einheit": "kw"}, "x": {"art": "zeit", "einheit": "tag"}}, True)

	def test_zeitraum(self):
		from datetime import date

		from cnc_one.logic.auswertung import zeitraum

		h = "2026-12-03"
		self.assertEqual(zeitraum({"art": "letzte", "n": 3, "einheit": "monat"}, h), (date(2026, 10, 1), date(2026, 12, 3)))
		self.assertEqual(zeitraum({"art": "letzte", "n": 2, "einheit": "kw"}, h), (date(2026, 11, 23), date(2026, 12, 3)))
		self.assertEqual(zeitraum({"art": "naechste", "n": 2, "einheit": "kw"}, h), (date(2026, 12, 3), date(2026, 12, 17)))
		self.assertEqual(zeitraum({"art": "vorjahr"}, h), (date(2025, 1, 1), date(2025, 12, 31)))
		self.assertEqual(zeitraum({"art": "alle"}, h), (None, None))
