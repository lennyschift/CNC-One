"""„Strangguss“ und „gegossen“ sind keine Zustände (Wärmebehandlung), sondern die Herstellung: sie gehören in die
Ausführung der Form. Die beiden Zustände werden deaktiviert (alte Chargen und Angebote behalten den Text) und aus den
Werkstoffen genommen; die passenden Ausführungen gibt es (falls sie fehlen, kommen sie dazu)."""

import frappe

HERSTELLUNG = ("Strangguss", "gegossen")
AUSFUEHRUNGEN = [("Rund", "stranggegossen", "K"), ("Flach", "stranggegossen", "K"), ("Platte", "gegossen, feingefräst", "N")]


def execute():
	for code in HERSTELLUNG:
		if frappe.db.exists("Werkstoffzustand", code):
			frappe.db.set_value("Werkstoffzustand", code, "aktiv", 0, update_modified=False)
	for m in frappe.get_all("Material", fields=["name", "zustaende"]):
		zeilen = [z.strip() for z in (m.zustaende or "").splitlines() if z.strip()]
		rest = [z for z in zeilen if z not in HERSTELLUNG]
		if rest != zeilen:
			frappe.db.set_value("Material", m.name, "zustaende", "\n".join(rest), update_modified=False)
	for form, name, iso in AUSFUEHRUNGEN:
		if not frappe.db.exists("Rohmaterial Ausfuehrung", {"form": form, "bezeichnung": name}):
			frappe.get_doc({"doctype": "Rohmaterial Ausfuehrung", "form": form, "bezeichnung": name, "iso_gruppen": iso, "aktiv": 1}).insert(ignore_permissions=True)
