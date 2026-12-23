import frappe
from frappe import _
from frappe.model.document import Document


class Lieferschein(Document):
	def validate(self):
		self.kunde_name = frappe.db.get_value("Kunde", self.kunde, "kundenname") if self.kunde else ""
		if self.art == "Lieferant":
			if not self.lieferant:
				frappe.throw(_("Bitte den Lieferanten wählen."))
			# zählt nie als Lieferung an den Kunden: kein Kunde, kein Auftrag an der Position (der Bezug steht in bezug_auftrag)
			if self.kunde or any(p.auftrag for p in self.positionen):
				frappe.throw(_("Ein Lieferschein an einen Lieferanten hat keinen Kunden und keinen Auftrag als Lieferbezug."))
		elif not self.kunde:
			frappe.throw(_("Bitte den Kunden wählen."))
		if not self.positionen:
			frappe.throw(_("Der Lieferschein braucht mindestens eine Position."))
		for p in self.positionen:
			if (p.menge or 0) <= 0:
				frappe.throw(_("Die Liefermenge muss größer als null sein."))

	def on_trash(self):
		frappe.throw(_("Lieferscheine werden storniert, nicht gelöscht."))
