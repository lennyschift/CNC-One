import frappe


def execute():
	"""Kunden mit „Jedes Fertigungsbauteil“: offene Fertigungsbauteile, die vor der Einstellung angelegt wurden, kennzeichnen."""
	from cnc_one.api.qs import pruefbericht_nachziehen

	for kunde in frappe.get_all("Kunde", filters={"pruefbericht": "Jedes Fertigungsbauteil"}, pluck="name"):
		pruefbericht_nachziehen(kunde)
