"""Schutz der Kundenzeichnungen: Wer nur in der Fertigung arbeitet (keine Büro-Rolle), bekommt Originalzeichnungen des
Kunden nie zu sehen, nur die geprüfte und freigegebene Fassung ohne Kundendaten (Schwärzung).

Die Sperre sitzt an der Stelle, über die jede private Datei ausgeliefert wird (`File.is_downloadable`, siehe
overrides/file.py): Ein Original lässt sich dann auch mit bekannter Adresse oder über die allgemeine Frappe-Schnittstelle
nicht herunterladen. Zusätzlich liefern die Fertigungs-Ansichten statt der Original-Adresse die geschwärzte
(`fuer_benutzer`).

Als Original gilt:
- die Zeichnung eines Bauteils oder einer seiner Revisionen, die Zeichnung eines Prüfplans und alles, was geschwärzt
  wurde (Schwärzung.original_url),
- jede Datei an einem Angebot oder einer Kundenmail (Mail Anfrage), außer 3D-Modellen.
Die geschwärzte Fassung selbst ist nie ein Original.
"""

import frappe

BUERO_ROLLEN = {"CNC Admin", "CNC Vertrieb", "CNC Buchhaltung", "System Manager"}
# Zusatzrecht je Benutzer: Prüfberichte (mit der Originalzeichnung des Kunden) öffnen, herunterladen, abschließen, senden
PRUEFBERICHT = "CNC Prüfbericht"
KUNDEN_DOCTYPES = ("Angebot", "Mail Anfrage")
MODELL_ENDUNGEN = (".step", ".stp", ".iges", ".igs", ".stl", ".x_t", ".sat")


def nur_fertigung(user=None):
	"""True für angemeldete Benutzer ohne Büro-Rolle (z. B. nur „CNC Fertigung“)."""
	user = user or frappe.session.user
	if user in ("Administrator",):
		return False
	if user == "Guest":
		return True
	return not (BUERO_ROLLEN & set(frappe.get_roles(user)))


def darf_pruefbericht(user=None):
	"""Büro immer; in der Fertigung nur mit dem Zusatzrecht „CNC Prüfbericht“."""
	user = user or frappe.session.user
	return not nur_fertigung(user) or PRUEFBERICHT in frappe.get_roles(user)


def pruefbericht_pruefen():
	if not darf_pruefbericht():
		frappe.throw(frappe._("Prüfberichte enthalten die Originalzeichnung des Kunden. Dafür fehlt dir das Recht „Prüfbericht mit Original“ (Benutzerverwaltung)."), frappe.PermissionError)


def gesperrt(datei, user=None):
	"""Darf dieser Benutzer die Datei (File-Datensatz) nicht herunterladen? Originale und Kundendokumente nur fürs Büro,
	Prüfberichte (Dateien am Prüflauf) nur mit dem Zusatzrecht."""
	if not nur_fertigung(user):
		return False
	if ist_original(datei.file_url, datei):
		return True
	am_lauf = datei.get("attached_to_doctype") == "Prueflauf" or frappe.db.exists("File", {"file_url": datei.file_url, "attached_to_doctype": "Prueflauf"})
	return bool(am_lauf) and not darf_pruefbericht(user)


def _geschwaerzt(url):
	return bool(url) and bool(frappe.db.exists("Schwaerzung", {"ergebnis_url": url}))


def ist_original(url, datei=None):
	"""Ist die Datei (Adresse, optional der File-Datensatz) eine Originalzeichnung bzw. ein Kundendokument?"""
	if not url or _geschwaerzt(url):
		return False
	if (
		frappe.db.exists("Bauteil", {"zeichnung": url})
		or frappe.db.exists("Bauteil Revision", {"zeichnung": url})
		or frappe.db.exists("Pruefplan", {"zeichnung": url})
		or frappe.db.exists("Schwaerzung", {"original_url": url})
	):
		return True
	if url.lower().endswith(MODELL_ENDUNGEN):
		return False
	zeilen = [datei] if datei is not None and datei.get("attached_to_doctype") else []
	zeilen += frappe.get_all("File", filters={"file_url": url}, fields=["attached_to_doctype"])
	return any(z.get("attached_to_doctype") in KUNDEN_DOCTYPES for z in zeilen)


def freigegeben(url):
	"""Adresse der freigegebenen Fassung ohne Kundendaten zu einer Originalzeichnung, sonst ''."""
	if not url:
		return ""
	return frappe.db.get_value("Schwaerzung", {"original_url": url, "status": "Freigegeben"}, "ergebnis_url", order_by="creation desc") or ""


def fuer_benutzer(url, user=None):
	"""Die Zeichnungs-Adresse, die dieser Benutzer bekommen darf: im Büro das Original, in der Fertigung nur die
	freigegebene geschwärzte Fassung (oder '' , wenn es sie noch nicht gibt)."""
	if not url or not nur_fertigung(user):
		return url or ""
	return freigegeben(url) if ist_original(url) else url


def nur_buero():
	"""Für Funktionen, die Kundendokumente nach außen geben (Mails mit Anhängen, Archiv-Export): nicht für die Fertigung."""
	if nur_fertigung():
		frappe.throw(frappe._("Das ist dem Büro vorbehalten (Kundendokumente)."), frappe.PermissionError)


@frappe.whitelist()
def zip_files(files):
	"""Ersatz für frappe.core.api.file.zip_files: Frappe prüft dort nur das allgemeine Leserecht; hier gilt dieselbe
	Prüfung wie beim Herunterladen einzelner Dateien (also auch die Sperre für Originalzeichnungen)."""
	import io
	import zipfile

	namen = frappe.parse_json(files) if isinstance(files, str) else (files or [])
	puffer = io.BytesIO()
	with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as zf:
		for n in namen:
			name = n.get("name") if isinstance(n, dict) else n
			if not name or not frappe.db.exists("File", name):
				continue
			datei = frappe.get_doc("File", name)
			if datei.is_folder or not datei.is_downloadable():
				continue
			zf.writestr(datei.file_name, datei.get_content())
	frappe.response["filename"] = "files.zip"
	frappe.response["filecontent"] = puffer.getvalue()
	frappe.response["type"] = "download"
