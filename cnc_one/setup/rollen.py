import frappe

# Rollen der Anwendung. System Manager darf immer alles.
ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Fertigung", "CNC Buchhaltung")
# Zusatzrechte je Benutzer (Häkchen in der Benutzerverwaltung), technisch eigene Rollen ohne Zugang zum Desk
ZUSATZ = ("CNC Prüfbericht",)


def anlegen():
	"""Legt die Rollen an, falls sie fehlen. Mehrfaches Ausführen ist unkritisch."""
	for name in ROLLEN:
		if not frappe.db.exists("Role", name):
			frappe.get_doc({"doctype": "Role", "role_name": name, "desk_access": 1}).insert(ignore_permissions=True)
	for name in ZUSATZ:
		if not frappe.db.exists("Role", name):
			frappe.get_doc({"doctype": "Role", "role_name": name, "desk_access": 0}).insert(ignore_permissions=True)


def standard_waehrung():
	"""Euro als Standardwährung, damit Währungsfelder ohne ERPNext sinnvoll formatiert werden."""
	if frappe.db.exists("Currency", "EUR"):
		frappe.db.set_default("currency", "EUR")
