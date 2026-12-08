"""Benutzerverwaltung in CNC One (nur für den Chef: Rolle CNC Admin bzw. System Manager).

Anlegen mit Name, Mail und CNC-Rollen; Frappe schickt eine Einladung, das Passwort setzt der Benutzer selbst.
Ändern, Sperren (meldet sofort überall ab), Abmelden erzwingen, Passwort-Mail, Löschen (nur wenn der Benutzer noch
nichts angelegt hat – sonst sperren, damit die Belege ihren Ersteller behalten).
Rollen außerhalb von CNC One (z. B. System Manager) bleiben unberührt; Administrator und Guest sind tabu.
"""

import json

import frappe
from frappe import _
from frappe.utils import validate_email_address

CHEF_ROLLEN = ("CNC Admin", "System Manager")
# Rollen, die hier vergeben werden, mit Erklärung für die Oberfläche
ROLLEN = [
	("CNC Admin", "Chef: alles, auch Stammdaten, Einstellungen und Benutzer"),
	("CNC Vertrieb", "Anfragen, Angebote, Aufträge, Lieferscheine, Rechnungen – mit Preisen"),
	("CNC Fertigung", "Fertigung, Lager, QS – ohne Preise"),
	("CNC Buchhaltung", "Rechnungen, Zahlungen, Mahnwesen, Eingangsrechnungen"),
]
ROLLEN_IDS = [r[0] for r in ROLLEN]
# Zusatzrechte je Benutzer (Häkchen), technisch eigene Rollen; wirken nur zusammen mit einer CNC-Rolle
ZUSATZ = [
	("CNC Prüfbericht", "Prüfbericht mit Original", "Prüfberichte öffnen, herunterladen, abschließen und senden – sie enthalten die Originalzeichnung des Kunden. Nur für Fertigung nötig; das Büro darf das immer."),
]
ZUSATZ_IDS = [z[0] for z in ZUSATZ]
EIGENE = ROLLEN_IDS + ZUSATZ_IDS
TABU = ("Administrator", "Guest")


def nur_chef():
	frappe.only_for(CHEF_ROLLEN)


def _ui(u, rollen, sitzungen):
	return {
		"id": u.name, "email": u.email or u.name, "vorname": u.first_name or "", "nachname": u.last_name or "", "name": u.full_name or u.name,
		"aktiv": bool(u.enabled), "rollen": [r for r in ROLLEN_IDS if r in rollen], "zusatz": [r for r in ZUSATZ_IDS if r in rollen],
		"andereRollen": sorted(r for r in rollen if r not in EIGENE and r not in ("All", "Guest", "Desk User")),
		"letzteAnmeldung": str(u.last_login or ""), "zuletztAktiv": str(u.last_active or ""), "angelegt": str(u.creation)[:10],
		"angemeldet": sitzungen.get(u.name, 0), "ich": u.name == frappe.session.user,
	}


def _sitzungen():
	return {r[0]: r[1] for r in frappe.db.sql("select user, count(*) from `tabSessions` group by user")}


def _einer(id):
	u = frappe.get_doc("User", id)
	return _ui(u, {r.role for r in u.roles}, _sitzungen())


@frappe.whitelist(methods=["POST"])
def liste():
	nur_chef()
	nutzer = frappe.get_all(
		"User", filters={"name": ["not in", TABU], "user_type": "System User"},
		fields=["name", "email", "first_name", "last_name", "full_name", "enabled", "last_login", "last_active", "creation"],
		order_by="enabled desc, full_name asc", limit=0,
	)
	rollen = {}
	for r in frappe.get_all("Has Role", filters={"parenttype": "User", "parent": ["in", [u.name for u in nutzer] or ["-"]]}, fields=["parent", "role"], limit=0):
		rollen.setdefault(r.parent, set()).add(r.role)
	s = _sitzungen()
	return {"benutzer": [_ui(u, rollen.get(u.name, set()), s) for u in nutzer], "rollen": [{"id": r, "text": t} for r, t in ROLLEN], "zusatzrechte": [{"id": r, "name": n, "text": t} for r, n, t in ZUSATZ]}


def _pruefen_nicht_tabu(id):
	if id in TABU or not frappe.db.exists("User", id):
		frappe.throw(_("Diesen Benutzer gibt es nicht oder er darf hier nicht geändert werden."))


def _bleibt_ein_chef(ohne):
	"""Es muss immer mindestens ein aktiver Benutzer mit CNC Admin übrig bleiben (sonst sperrt man sich aus)."""
	chefs = frappe.db.sql(
		"""select distinct u.name from `tabUser` u join `tabHas Role` r on r.parent = u.name and r.parenttype = 'User'
		where r.role = 'CNC Admin' and u.enabled = 1 and u.name not in %s""",
		[tuple(TABU) + (ohne,)],
	)
	if not chefs:
		frappe.throw(_("Es muss mindestens ein aktiver Benutzer mit der Rolle CNC Admin bleiben."))


@frappe.whitelist(methods=["POST"])
def speichern(daten):
	"""Neu (ohne id) oder ändern. daten: vorname, nachname, email (nur neu), aktiv, rollen, zusatz (Zusatzrechte),
	einladen (nur neu)."""
	nur_chef()
	if isinstance(daten, str):
		daten = json.loads(daten)
	vorname = str(daten.get("vorname") or "").strip()[:80]
	nachname = str(daten.get("nachname") or "").strip()[:80]
	if not vorname:
		frappe.throw(_("Bitte einen Vornamen eingeben."))
	rollen = [r for r in (daten.get("rollen") or []) if r in ROLLEN_IDS]
	if not rollen:
		frappe.throw(_("Bitte mindestens eine Rolle wählen – ohne Rolle kann der Benutzer CNC One nicht nutzen."))
	aktiv = 1 if daten.get("aktiv", True) else 0
	zusatz = [r for r in (daten.get("zusatz") or []) if r in ZUSATZ_IDS]

	if not daten.get("id"):
		email = str(daten.get("email") or "").strip().lower()
		if not validate_email_address(email):
			frappe.throw(_("Bitte eine gültige E-Mail-Adresse eingeben."))
		if frappe.db.exists("User", email):
			frappe.throw(_("Einen Benutzer mit {0} gibt es schon.").format(email))
		u = frappe.get_doc({
			"doctype": "User", "email": email, "first_name": vorname, "last_name": nachname, "enabled": aktiv,
			"user_type": "System User", "send_welcome_email": 1 if daten.get("einladen", True) else 0,
			"roles": [{"role": r} for r in rollen + zusatz],
		})
		u.insert(ignore_permissions=True)
		return _einer(u.name)

	id = daten["id"]
	_pruefen_nicht_tabu(id)
	u = frappe.get_doc("User", id)
	if id == frappe.session.user and (not aktiv or "CNC Admin" not in rollen) and "System Manager" not in frappe.get_roles():
		frappe.throw(_("Du kannst dich nicht selbst sperren oder dir die Rolle CNC Admin nehmen."))
	if ("CNC Admin" in [r.role for r in u.roles]) and (not aktiv or "CNC Admin" not in rollen):
		_bleibt_ein_chef(id)
	u.first_name, u.last_name, u.enabled = vorname, nachname, aktiv
	# nur CNC-Rollen und Zusatzrechte anfassen, andere (z. B. System Manager) bleiben
	u.set("roles", [r for r in u.roles if r.role not in EIGENE] + [frappe._dict(role=r) for r in rollen + zusatz])
	u.save(ignore_permissions=True)
	if not aktiv:
		_abmelden(id)
	return _einer(id)


def _abmelden(id):
	from frappe.sessions import clear_sessions

	clear_sessions(user=id, force=True)


@frappe.whitelist(methods=["POST"])
def abmelden(id):
	"""Benutzer auf allen Geräten abmelden (z. B. Rechner in der Halle vergessen)."""
	nur_chef()
	_pruefen_nicht_tabu(id)
	if id == frappe.session.user:
		frappe.throw(_("Dich selbst meldest du oben über das Menü ab."))
	_abmelden(id)
	return _einer(id)


@frappe.whitelist(methods=["POST"])
def passwort_mail(id):
	"""Mail mit Link zum Setzen eines neuen Passworts (das Passwort sieht hier niemand)."""
	nur_chef()
	_pruefen_nicht_tabu(id)
	u = frappe.get_doc("User", id)
	if not u.enabled:
		frappe.throw(_("Der Benutzer ist gesperrt – erst entsperren."))
	u.reset_password(send_email=True)
	return _einer(id)


@frappe.whitelist(methods=["POST"])
def loeschen(id):
	"""Nur wer noch nichts angelegt hat, wird gelöscht; sonst sperren (Belege behalten ihren Ersteller)."""
	nur_chef()
	_pruefen_nicht_tabu(id)
	if id == frappe.session.user:
		frappe.throw(_("Du kannst dich nicht selbst löschen."))
	if "CNC Admin" in frappe.get_roles(id):
		_bleibt_ein_chef(id)
	for dt in ("Angebot", "Auftrag", "Fertigungsbauteil", "Lieferschein", "Rechnung", "Mail Anfrage", "Lieferantenanfrage", "Eingangsrechnung"):
		if frappe.db.table_exists(dt) and frappe.db.exists(dt, {"owner": id}):
			frappe.throw(_("{0} hat schon Belege angelegt ({1}). Bitte sperren statt löschen – so bleibt nachvollziehbar, wer was gemacht hat.").format(id, _(dt)))
	_abmelden(id)
	try:
		frappe.delete_doc("User", id, ignore_permissions=True)
	except frappe.LinkExistsError:
		frappe.clear_messages()
		frappe.throw(_("{0} ist noch mit Daten verknüpft. Bitte sperren statt löschen.").format(id))
	return {"geloescht": id}
