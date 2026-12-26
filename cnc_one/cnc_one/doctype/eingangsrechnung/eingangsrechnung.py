import frappe
from frappe import _
from frappe.model.document import Document


class Eingangsrechnung(Document):
	"""Einmal geprüft, bezahlt oder abgelehnt, bleibt eine Eingangsrechnung stehen (Aufbewahrungspflicht), auch für
	Administratoren und auch nach dem Wieder-Öffnen."""

	def on_trash(self):
		if self.status != "Neu" or self.erstmals_geprueft_am:
			frappe.throw(_("Eine geprüfte Eingangsrechnung lässt sich nicht löschen (Aufbewahrungspflicht)."))
