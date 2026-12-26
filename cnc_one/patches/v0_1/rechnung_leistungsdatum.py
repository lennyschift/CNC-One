"""Leistungsdatum: Entwürfe ohne Lieferung trugen bisher das Rechnungsdatum als Leistungsdatum. Jetzt bleibt es leer, bis geliefert
ist, und der Liefertermin aus dem Auftrag steht als Text. Dazu: schon geprüfte Eingangsrechnungen sind ab sofort nicht mehr löschbar."""

import frappe


def execute():
	from cnc_one.api.rechnung import _refs, lieferungen_auffrischen

	frappe.db.sql("""update `tabEingangsrechnung` set erstmals_geprueft_am = ifnull(geprueft_am, modified)
		where status != 'Neu' and erstmals_geprueft_am is null""")
	for name in frappe.get_all("Rechnung", filters={"status": "Entwurf"}, pluck="name"):
		doc = frappe.get_doc("Rechnung", name)
		if any(_refs(p) for p in doc.positionen):
			continue
		doc.leistung_von = doc.leistung_bis = None
		lieferungen_auffrischen(doc)
		doc.save(ignore_permissions=True)
