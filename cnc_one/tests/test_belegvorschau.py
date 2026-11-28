"""Belege in der Vorschau bearbeiten: formatierte Texte (Einleitung, Hinweis je Position, Bemerkung), Lieferscheine mit
Datum in der Rechnung, Unterschriften des Lieferscheins unten auf dem Blatt."""

import frappe
from frappe.tests import UnitTestCase
from frappe.utils import add_days, getdate, today

from cnc_one.api import belegdruck, erechnung, lieferschein, rechnung
from cnc_one.logic import richtext
from cnc_one.tests import test_rechnung as tr  # als Modul: sonst liefen dessen Tests hier ein zweites Mal


class TestRichtext(UnitTestCase):
	def test_erlaubt_ist_nur_formatierung(self):
		roh = '<b>Achtung</b> <span style="color: rgb(212, 36, 42); font-size: 12pt; position: fixed">rot</span><script>alert(1)</script><img src=x onerror=alert(1)><a href="javascript:x">Link</a>'
		self.assertEqual(richtext.bereinigen(roh), '<b>Achtung</b> <span style="color: rgb(212, 36, 42); font-size: 12pt">rot</span>Link')
		# <font> aus dem Editor wird zu <span style>
		self.assertEqual(richtext.bereinigen('<font size="6" color="#1d4ed8">groß</font>'), '<span style="color: #1d4ed8; font-size: 14pt">groß</span>')
		self.assertEqual(richtext.bereinigen('<div onclick="x()" class="y">Zeile</div><div><br></div>'), "<div>Zeile</div><div><br></div>")

	def test_reiner_text_und_leer(self):
		self.assertEqual(richtext.bereinigen("Zeile 1\nZeile <2> & mehr"), "Zeile 1<br>Zeile &lt;2&gt; &amp; mehr")
		for leer in ("", "  ", "<br>", "<div><br></div>", "&nbsp;"):
			self.assertEqual(richtext.bereinigen(leer), "", leer)

	def test_klartext(self):
		self.assertEqual(richtext.klartext("<b>Fett</b><br>Zeile&nbsp;2<div>Absatz</div>"), "Fett\nZeile 2Absatz")
		self.assertEqual(richtext.klartext("ohne HTML"), "ohne HTML")

	def test_vorlage_markiert_nur_beim_bearbeiten(self):
		self.assertEqual(richtext.vorlagen_kontext(False)["feld"]("einleitung", "x"), "")
		self.assertIn('data-feld="pos:2"', richtext.vorlagen_kontext(True)["feld"]("pos:2", "Hinweis"))

	def test_dateien_fuer_den_browser(self):
		h = richtext.fuer_browser('<html><head></head><body><img src="file:///home/x/sites/s/private/files/a.png"><img src="file:///home/x/sites/s/public/files/b.png">'
			'<style>@font-face { src: url("file:///home/x/apps/frappe/frappe/public/css/fonts/inter/Inter-Bold.woff2"); }</style></body></html>')
		self.assertIn('src="/private/files/a.png"', h)
		self.assertIn('src="/files/b.png"', h)
		self.assertIn('url("/assets/frappe/css/fonts/inter/Inter-Bold.woff2")', h)
		self.assertNotIn("file://", h)


class TestBelegVorschau(tr.TestRechnung):
	"""Nutzt die Hilfen von TestRechnung (Kunde, Auftrag, Lieferschein, Rechnung); deren Tests laufen dort, nicht hier."""

	def setUp(self):
		super().setUp()
		frappe.db.set_single_value("Firma", "briefkopf", None)

	def test_rechnung_texte_in_der_vorschau_bearbeiten(self):
		auf = self.auftrag(10)
		r = self.gesamt(auf)
		v = belegdruck.vorschau_html("Rechnung", r["id"])
		self.assertTrue(v["bearbeitbar"])
		self.assertIn('data-feld="einleitung"', v["html"])
		self.assertIn('data-feld="pos:1"', v["html"])
		self.assertIn('data-feld="bemerkung"', v["html"])
		self.assertNotIn('data-feld="pos:2"', v["html"])  # Sonderkosten-Zeile ohne eigenen Hinweis

		belegdruck.text_speichern("Rechnung", r["id"], "pos:1", "<b>Härte</b> geprüft<script>x</script>")
		belegdruck.text_speichern("Rechnung", r["id"], "bemerkung", '<span style="color: #d4242a; font-size: 12pt">Bitte beachten</span>')
		doc = frappe.get_doc("Rechnung", r["id"])
		self.assertEqual(rechnung.rechnung_ui(doc)["positionen"][0]["hinweis"], "<b>Härte</b> geprüft")
		# im PDF formatiert, im XML als Text an der Position
		html = erechnung._html(doc, erechnung._firma(doc))
		self.assertIn('<div class="hinweis"><b>Härte</b> geprüft</div>', html)
		self.assertIn('font-size: 12pt">Bitte beachten</span>', html)
		self.assertNotIn("data-feld", html)
		self.assertTrue(erechnung._zeilen(doc)[0]["hinweis"].endswith("Härte geprüft"))
		with self.assertRaises(frappe.ValidationError):
			belegdruck.text_speichern("Rechnung", r["id"], "kunde", "x")
		with self.assertRaises(frappe.ValidationError):
			belegdruck.text_speichern("Rechnung", r["id"], "pos:9", "x")

		# festgeschrieben: nicht mehr bearbeitbar, der Hinweis gehört zur Prüfsumme
		fest = rechnung.festschreiben(r["id"])
		self.assertFalse(belegdruck.vorschau_html("Rechnung", r["id"])["bearbeitbar"])
		with self.assertRaises(frappe.ValidationError):
			belegdruck.text_speichern("Rechnung", r["id"], "bemerkung", "x")
		self.assertEqual(fest["inhaltHash"], rechnung._hash_inhalt(frappe.get_doc("Rechnung", r["id"])))

	def test_rechnung_zeigt_lieferscheine_mit_datum_und_ordnet_spaetere_lieferungen_zu(self):
		auf = self.auftrag(10, serien=True, serienStart=1)
		r = self.gesamt(auf)
		self.assertEqual((r["positionen"][0]["lieferungenText"], r["lieferscheine"]), ("Noch nicht geliefert", []))
		# erst nach dem Entwurf geliefert: die Vorschau ordnet es zu
		l1 = self.liefern(auf, 4)
		frappe.db.set_value("Lieferschein", l1["id"], "lieferdatum", add_days(today(), 2))
		belegdruck.vorschau_html("Rechnung", r["id"])
		doc = frappe.get_doc("Rechnung", r["id"])
		ui = rechnung.rechnung_ui(doc)
		tag = getdate(add_days(today(), 2))
		de = tag.strftime("%d.%m.%Y")
		p = ui["positionen"][0]
		self.assertEqual(p["lieferungenText"], f"Geliefert mit {l1['id']} vom {de} (4 Stk) · noch nicht geliefert: 6 Stk")
		self.assertEqual((p["lieferungen"], p["serienText"]), ([{"lieferschein": l1["id"], "menge": 4}], "0001–0004"))
		self.assertEqual(ui["lieferscheine"], [{"id": l1["id"], "datum": str(tag)}])
		self.assertEqual((ui["leistungVon"], ui["leistungBis"]), (str(tag), str(tag)))
		self.assertIn(f"{l1['id']} vom {de}", erechnung._html(doc, erechnung._firma(doc)))
		# Speichern nimmt den Rest dazu, sobald er geliefert ist
		l2 = self.liefern(auf, 6)
		ui = rechnung.speichern(r["id"], {"bemerkung": "x"})
		self.assertEqual(ui["positionen"][0]["serienText"], "0001–0004, 0005–0010")
		self.assertEqual(ui["positionen"][0]["lieferungenText"], f"Geliefert mit {l1['id']} vom {de} (4 Stk), {l2['id']} vom {tr.HEUTE} (6 Stk)")

	def test_lieferschein_mit_einleitung_hinweisen_und_unterschrift_unten(self):
		auf = self.auftrag(10)
		ls = self.liefern(auf, 4)
		self.assertEqual(ls["einleitung"], lieferschein.EINLEITUNG)
		v = belegdruck.vorschau_html("Lieferschein", ls["id"])
		self.assertTrue(v["bearbeitbar"])
		self.assertIn('data-feld="pos:1"', v["html"])
		belegdruck.text_speichern("Lieferschein", ls["id"], "pos:1", "Bitte <u>gesondert</u> prüfen")
		belegdruck.text_speichern("Lieferschein", ls["id"], "einleitung", "")
		belegdruck.text_speichern("Lieferschein", ls["id"], "bemerkung", "Zeile 1\nZeile 2")
		doc = frappe.get_doc("Lieferschein", ls["id"])
		html, _f = belegdruck.lieferschein_html(doc)
		self.assertIn("Bitte <u>gesondert</u> prüfen", html)
		self.assertIn("Zeile 1<br>Zeile 2", html)
		self.assertNotIn('class="einleitung"', html)  # geleert: steht nicht mehr da
		self.assertIn('<div class="unterschrift-platz">', html)
		self.assertTrue(belegdruck.lieferschein_pdf_erzeugen(doc).startswith(b"%PDF"))
		lieferschein.geliefert_setzen(ls["id"])
		self.assertFalse(belegdruck.vorschau_html("Lieferschein", ls["id"])["bearbeitbar"])
		with self.assertRaises(frappe.ValidationError):
			belegdruck.text_speichern("Lieferschein", ls["id"], "bemerkung", "x")


# die geerbten Tests von TestRechnung hier nicht noch einmal laufen lassen
for _name in [n for n in vars(tr.TestRechnung) if n.startswith("test_")]:
	setattr(TestBelegVorschau, _name, None)
