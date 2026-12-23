"""Anhänge, die der Mail-Abruf nicht übernommen hat, von Hand holen: noch einmal aus dem Postfach oder vom Computer.

Der Abruf entscheidet vorsichtig und ohne Rückfrage. Hier entscheidet ein Mensch, und zwar je Datei:

    da        schon an der Mail
    ok        geprüft und in Ordnung (z. B. weil 7z inzwischen gelesen werden kann)
    frage     nicht freigegebener oder nicht prüfbarer Typ, PDF mit Formular-Skript …: erst nach ausdrücklicher Bestätigung
    inhalt    Archiv mit einem Programm darin: nur die Zeichnungen und Modelle daraus, das Archiv selbst nicht
    gesperrt  Programm, Skript, Office-Makros, Webseite: nie, auch nicht mit Bestätigung

Die Mail im Postfach bleibt unverändert (nur lesend geöffnet). Was von Hand übernommen wurde und von wem, steht an der Nachricht.
"""

import email
import hashlib
import json

import frappe
from frappe import _
from frappe.utils import format_datetime, now_datetime

from cnc_one.logic import mail

# Dateien, die der Browser als Seite mit Skripten öffnen würde (sie liefen dann mit der Anmeldung des Benutzers)
WEBSEITEN = {"html", "htm", "xhtml", "xht", "shtml", "mht", "mhtml", "svg", "svgz", "xsl", "xslt", "swf"}
MAX_ORDNER = 60


def einstufen(name, daten, endungen=None, erlaubt=None):
	"""(Stufe, Grund) für eine Datei, siehe oben (ohne „da“)."""
	endungen = endungen or mail.gesperrte_endungen()
	erlaubt = erlaubt or mail.erlaubte_endungen()
	grund = mail.gesperrt(name, daten, endungen, erlaubt)
	endung = mail._endung(name)
	if not grund:
		return "ok", ""
	if endung in endungen or mail.ist_programm(daten):
		return "gesperrt", grund
	if endung in WEBSEITEN:
		return "gesperrt", _("Webseite, kann Skripte enthalten")
	if endung in ("docx", "xlsx", "pptx") and mail._office_makros(daten):
		return "gesperrt", grund
	if endung in mail.ARCHIVE:
		try:
			if mail.gesperrt_im_archiv(name, daten, endungen):
				return "inhalt", grund
		except mail.ArchivFehler:
			pass
	# steht die Endung nicht auf der Liste, zählt auch, was am Inhalt auffällt
	weitere = mail.gesperrt(name, daten, endungen, None)
	return "frage", grund if not weitere or weitere == grund else f"{grund}; {weitere}"


# ----------------------------------------------------------------- Mail im Postfach finden
def aus_postfach(message_id):
	"""(rohe Mail, aus dem Rechnungspostfach?) zur Message-ID. Gesucht wird erst im eingestellten Ordner, dann in allen
	anderen (verschobene Mails); None, wenn es sie nicht mehr gibt."""
	if not message_id or message_id.startswith("<ohne-id-"):
		return None, False
	fehler = None
	for rechnung, s in ((False, mail.einstellungen()), (True, mail.rechnungspostfach())):
		if not (s.imap_server and s.benutzer):
			continue
		try:
			roh = _suchen(s, message_id)
		except Exception as e:
			frappe.clear_messages()
			fehler = fehler or e
			continue
		if roh:
			return roh, rechnung
	if fehler:
		frappe.throw(_("Das Postfach ist nicht erreichbar: {0}").format(frappe.utils.strip_html(str(fehler))[:300]))
	return None, False


def _suchen(s, message_id):
	m = mail.imap_verbinden(s)
	try:
		erster = s.postfach_ordner or "INBOX"
		roh = _im_ordner(m, erster, message_id)
		if roh:
			return roh
		for o in [o["name"] for o in mail.ordner_liste(m) if o["name"] != erster][:MAX_ORDNER]:
			roh = _im_ordner(m, o, message_id)
			if roh:
				return roh
	finally:
		try:
			m.logout()
		except Exception:
			pass
	return None


def _im_ordner(m, ordner, message_id):
	if m.select(mail.ordnername(ordner), readonly=True)[0] != "OK":
		return None
	typ, daten = m.uid("SEARCH", "HEADER", "Message-ID", '"' + message_id.replace("\\", "\\\\").replace('"', '\\"') + '"')
	if typ != "OK":
		return None
	for uid in ((daten or [b""])[0] or b"").split():
		roh = mail.laden(m, int(uid))
		# die Suche des Servers findet auch Teiltreffer
		if roh and (email.message_from_bytes(roh, policy=mail.POLICY).get("Message-ID") or "").strip()[:1000] == message_id:
			return roh
	return None


# ----------------------------------------------------------------- Auswahl
def _anhaenge(z):
	return (json.loads(z.anhaenge) if isinstance(z.anhaenge, str) and z.anhaenge else z.anhaenge) or []


def _vorhanden(doc, z):
	"""{ Prüfwert: Name } der Dateien, die schon an der Nachricht hängen."""
	out = {}
	for a in _anhaenge(z):
		f = frappe.db.get_value("File", {"file_url": a.get("url"), "attached_to_doctype": doc.doctype, "attached_to_name": doc.name}, "name")
		try:
			with open(frappe.get_doc("File", f).get_full_path(), "rb") as d:
				out[hashlib.sha256(d.read()).hexdigest()] = a.get("name") or ""
		except Exception:  # Datei fehlt: dann gilt sie als nicht vorhanden
			frappe.clear_messages()
	return out


def kandidaten(doc, z, dateien):
	"""Je Datei { nr, name, groesse, stufe, grund, aus }, dazu intern { daten, ordner }. Bei einem Archiv, das schon da ist,
	auch die Dateien daraus, die noch fehlen."""
	endungen, erlaubt = mail.gesperrte_endungen(), mail.erlaubte_endungen()
	da = _vorhanden(doc, z)
	ausgepackt = {a.get("aus") for a in _anhaenge(z) if a.get("aus")}
	out = []
	for i, (name, daten) in enumerate(dateien):
		schon = hashlib.sha256(daten).hexdigest() in da
		stufe, grund = einstufen(name, daten, endungen, erlaubt)
		if schon or (stufe == "inhalt" and name in ausgepackt):
			stufe, grund = "da", ""
		out.append({"nr": str(i), "name": name, "groesse": len(daten), "stufe": stufe, "grund": grund, "aus": "", "ordner": "", "daten": daten})
		if stufe != "da" or mail._endung(name) not in mail.ARCHIVE:
			continue
		for k, (innen, ordner, inhalt) in enumerate(mail.zip_auspacken(name, daten)[0]):
			if hashlib.sha256(inhalt).hexdigest() in da:
				continue
			stufe, grund = einstufen(innen, inhalt, endungen, erlaubt)
			out.append({"nr": f"{i}.{k}", "name": innen, "groesse": len(inhalt), "stufe": stufe, "grund": grund, "aus": name, "ordner": ordner, "daten": inhalt})
	return out


def ui(liste):
	return [{k: x[k] for k in ("nr", "name", "groesse", "stufe", "grund", "aus")} for x in liste]


def uebernehmen(doc, z, liste, bestaetigt=()):
	"""Legt die Dateien an der Nachricht ab. „frage“ und „inhalt“ nur, wenn ihre Nummer in `bestaetigt` steht; „gesperrt“ nie.
	→ (neue Anhänge, Hinweise)"""
	endungen, erlaubt = mail.gesperrte_endungen(), mail.erlaubte_endungen()
	gesehen = _vorhanden(doc, z)
	neu, hinweise, erledigt, von_hand = [], [], [], []
	for x in liste:
		if x["stufe"] == "gesperrt":
			frappe.throw(_("{0} lässt sich nicht übernehmen: {1}").format(x["name"], x["grund"]))
		if x["stufe"] in ("frage", "inhalt") and x["nr"] not in bestaetigt:
			frappe.throw(_("{0}: Bitte ausdrücklich bestätigen ({1}).").format(x["name"], x["grund"]))
	for x in liste:
		if x["stufe"] == "da":
			continue
		vorher = len(neu)
		mail.anhang_ablegen(doc, x["name"], x["daten"], neu, hinweise, gesehen, endungen, erlaubt, nur_inhalt=x["stufe"] == "inhalt",
			herkunft={"aus": x["aus"], "ordner": x["ordner"]} if x["aus"] else None)
		if len(neu) > vorher:
			erledigt.append(f"{x['aus']}: {x['name']}" if x["aus"] else x["name"])
			von_hand.append(f"{x['name']} ({x['grund']})" if x["grund"] else x["name"])
	if von_hand:
		hinweise.append(_("Von Hand übernommen durch {0} am {1}: {2}").format(
			frappe.utils.get_fullname(), format_datetime(now_datetime(), "dd.MM.yyyy HH:mm"), ", ".join(von_hand)))
	# der alte Hinweis „… nicht übernommen“ gilt für diese Dateien nicht mehr
	alt = [h for h in (z.hinweis or "").splitlines() if h.strip() and not any(h.startswith(f"{n} nicht übernommen:") for n in erledigt)]
	z.db_set({"anhaenge": json.dumps(_anhaenge(z) + neu, ensure_ascii=False), "hinweis": "\n".join([*alt, *hinweise])}, update_modified=False)
	return neu, hinweise
