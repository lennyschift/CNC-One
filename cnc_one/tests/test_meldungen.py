import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from cnc_one.api import meldungen as m


class TestMeldungen(IntegrationTestCase):
	def setUp(self):
		self.alt = frappe.defaults.get_user_default(m.SCHLUESSEL)
		frappe.defaults.clear_user_default(m.SCHLUESSEL)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		if self.alt:
			frappe.defaults.set_user_default(m.SCHLUESSEL, self.alt)
		else:
			frappe.defaults.clear_user_default(m.SCHLUESSEL)

	def _keys(self, r, teil="offen"):
		return [x["key"] for x in r[teil]]

	def test_erinnerung_erst_ab_datum_und_abhaken_loescht(self):
		r = m.erinnerung_speichern({"text": "ZZ Messmittel bestellen", "datum": add_days(nowdate(), 3)})
		e = r["erinnerungen"][-1]
		self.assertNotIn(f"erinnerung:{e['id']}", self._keys(r))  # erst in 3 Tagen
		r = m.erinnerung_speichern({**e, "datum": nowdate()})
		self.assertIn(f"erinnerung:{e['id']}", self._keys(r))
		r = m.erledigen([f"erinnerung:{e['id']}"])
		self.assertFalse([x for x in r["erinnerungen"] if x["id"] == e["id"]])
		with self.assertRaises(frappe.ValidationError):
			m.erinnerung_speichern({"text": "ZZ", "link": "https://example.com"})

	def test_abhaken_merkt_stand_spaeter_und_arten(self):
		frappe.db.set_single_value("Mail Einstellungen", "letzter_fehler", "ZZ Anmeldung fehlgeschlagen")
		r = m.liste()
		key = "mailfehler:Mail Einstellungen"
		self.assertIn(key, self._keys(r))
		self.assertGreaterEqual(r["wichtig"], 1)
		r = m.erledigen([key])
		self.assertIn(key, self._keys(r, "erledigt"))
		self.assertNotIn(key, self._keys(r))
		# neuer Fehler = neuer Stand → Meldung kommt wieder
		frappe.db.set_single_value("Mail Einstellungen", "letzter_fehler", "ZZ anderer Fehler")
		self.assertIn(key, self._keys(m.liste()))
		r = m.spaeter(key, add_days(nowdate(), 7))
		self.assertIn(key, self._keys(r, "spaeter"))
		r = m.zurueckholen(key)
		self.assertIn(key, self._keys(r))
		r = m.arten_setzen(["mailfehler", "gibtsnicht"])
		self.assertNotIn(key, self._keys(r))
		self.assertFalse(next(a for a in r["arten"] if a["id"] == "mailfehler")["aktiv"])
		with self.assertRaises(frappe.ValidationError):
			m.spaeter(key, nowdate())

	def test_pruefmittel_faellig(self):
		from cnc_one.api import qs as qs_api

		qs_api.standard_arten()
		p = qs_api.speichern({"art": "Grenzlehrdorn", "mass": "ZZ Ø10 H7", "naechstePruefung": add_days(nowdate(), -1)})[0]
		r = m.liste()
		x = next(x for x in r["offen"] if x["key"] == f"pruefmittel:{p['id']}")
		self.assertEqual(x["stufe"], "wichtig")
		self.assertIn("überfällig", x["titel"])
