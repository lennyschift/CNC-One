import frappe


def execute():
	"""Versandvorlauf 2 Arbeitstage (neues Feld, bei vorhandenen Einstellungen sonst 0) und „Fertig bis“ für die
	vorhandenen Fertigungsbauteile aus dem Liefertermin."""
	from cnc_one.logic.fertigung import arbeitstage_zurueck, versand_vorlauf

	if not frappe.db.get_single_value("Fertigung Einstellungen", "versand_vorlauf"):
		frappe.db.set_single_value("Fertigung Einstellungen", "versand_vorlauf", 2)
	vorlauf = versand_vorlauf()
	for d in frappe.get_all("Fertigungsbauteil", filters={"termin": ["is", "set"]}, fields=["name", "termin", "fertig_bis_fest", "fertig_bis"]):
		if d.fertig_bis_fest and d.fertig_bis:
			continue
		frappe.db.set_value("Fertigungsbauteil", d.name, "fertig_bis", arbeitstage_zurueck(d.termin, vorlauf), update_modified=False)
