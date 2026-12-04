"""QS: Maßtyp an den Standard-Arten setzen, vorhandene Maße in Nennmaß/Toleranz/Gewinde/Messbereich zerlegen und
Lieferanten, die es in den Stammdaten nicht gibt, in die Info verschieben (Lieferant ist jetzt eine Verknüpfung)."""

import frappe

from cnc_one.logic import qs


def execute():
	if not frappe.db.table_exists("Pruefmittelart"):
		return
	typen = {name: typ for name, _b, typ in qs.STANDARD_ARTEN}
	for a in frappe.get_all("Pruefmittelart", fields=["name", "masstyp"]):
		if (not a.masstyp or a.masstyp == "Frei") and a.name in typen:
			frappe.db.set_value("Pruefmittelart", a.name, "masstyp", typen[a.name], update_modified=False)
	arten = {a.name: a.masstyp or "Frei" for a in frappe.get_all("Pruefmittelart", fields=["name", "masstyp"])}
	lieferanten = {n.lower(): n for n in frappe.get_all("Lieferant", pluck="name")}
	for p in frappe.get_all("Pruefmittel", fields=["name", "art", "mass", "nennmass", "lieferant", "info"]):
		werte = {}
		typ = arten.get(p.art, "Frei")
		if p.mass and not p.nennmass and typ != "Frei":
			t = qs.mass_deuten(p.mass, typ)
			if not t["rest"]:
				werte.update(nennmass=t["nennmass"], toleranz=t["toleranz"] if typ != "Messbereich" else "", steigung=t["steigung"], mass_bis=t["bis"],
					gewinde=t["gewinde"] if typ.startswith("Gewinde") else "")
				werte["mass"] = qs.mass_text(typ, werte["nennmass"], werte["toleranz"], werte["steigung"], werte["mass_bis"], werte["gewinde"])
		if p.lieferant and p.lieferant not in lieferanten.values():
			gefunden = lieferanten.get(p.lieferant.lower())
			werte["lieferant"] = gefunden or None
			if not gefunden:
				werte["info"] = "\n".join(x for x in (p.info, f"Lieferant laut alter Angabe: {p.lieferant}") if x)
		if werte:
			frappe.db.set_value("Pruefmittel", p.name, werte, update_modified=False)
