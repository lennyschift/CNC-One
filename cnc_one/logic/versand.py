"""Versandprotokoll: Was ist mit einer gesendeten Mail passiert?

Jede Mail, die CNC One verschickt, bekommt einen Eintrag „Mail Versand“: wann, an wen, die Antwort des Mailservers
(„250 OK queued as …“), Empfänger, die der Server abgelehnt hat, und ob die Kopie im Gesendet-Ordner liegt.

Ob die Mail beim Empfänger ankam, sagt der eigene Server nicht. Kommt sie nicht an, schickt der Server des Empfängers
(oder unser eigener) einen Rückläufer („Unzustellbar“, „Undelivered Mail Returned to Sender“, „Delivery Status
Notification“). Den erkennt der Mail-Abruf: Absender MAILER-DAEMON/postmaster oder ein Zustellbericht
(multipart/report; report-type=delivery-status). Zugeordnet wird über die Message-ID unserer Mail, die im Rückläufer
steht; die betroffenen Empfänger und der Grund kommen aus dem Bericht. Ein Rückläufer wird nie als Anfrage angelegt.
"""

import json
import re

import frappe
from frappe import _
from frappe.utils import add_days, now_datetime

DOCTYPE = "Mail Versand"
FEHLER = ("Nicht zugestellt", "Teilweise abgelehnt", "Verzögert")
TAGE_RUECKLAEUFER = 14  # so lange nach dem Senden wird auf Rückläufer geachtet
DAEMON = re.compile(r"^(mailer-daemon|mail-daemon|maildaemon|postmaster|microsoftexchange[0-9a-f]*)@", re.I)
MESSAGE_ID = re.compile(r"<[^<>\s\"]{1,250}@[^<>\s\"]{1,250}>")
ADRESSE = re.compile(r"[A-Za-z0-9._%+\-']+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

# Wohin ein Bezug in CNC One führt
SEITEN = {
	"Angebot": "/angebote/{0}", "Mail Anfrage": "/posteingang/{0}", "Auftrag": "/auftraege/{0}", "Rechnung": "/rechnungen/{0}",
	"Lieferantenanfrage": "/anfragen/{0}", "Prueflauf": "/prueflauf/{0}",
}
BEZUG_NAMEN = {"Mail Anfrage": "Posteingang", "Lieferantenanfrage": "Lieferantenanfrage", "Prueflauf": "Prüfbericht"}


def _text(wert, n=1000):
	return " ".join(str(wert or "").split())[:n]


def _antwort(code, text):
	if isinstance(text, bytes):
		text = text.decode("utf-8", "replace")
	return _text(f"{code} {text}" if code else text, 500)


# ----------------------------------------------------------------- Beim Senden
def merken(msg, empfaenger, antwort=None, abgelehnt=None, bezug=None):
	"""Legt den Eintrag an, nachdem der Server die Mail angenommen hat. `abgelehnt` = Rückgabe von send_message
	({adresse: (code, text)}), `bezug` = (Doctype, Name)."""
	abgelehnt = [{"adresse": str(a).lower(), "grund": _antwort(*(g if isinstance(g, (tuple, list)) and len(g) == 2 else ("", g)))} for a, g in (abgelehnt or {}).items()]
	typ, name = bezug if bezug else ("", "")
	doc = frappe.get_doc({
		"doctype": DOCTYPE, "datum": now_datetime(), "benutzer": frappe.session.user,
		"status": "Teilweise abgelehnt" if abgelehnt else "Angenommen",
		"betreff": _text(msg.get("Subject"), 140), "message_id": (msg.get("Message-ID") or "").strip()[:250],
		"empfaenger": ", ".join(dict.fromkeys(str(e).lower() for e in empfaenger))[:2000],
		"server_antwort": _antwort(*(antwort or ("", ""))),
		"abgelehnt": json.dumps(abgelehnt, ensure_ascii=False) if abgelehnt else "",
		"bezug_doctype": typ or "", "bezug_name": str(name or "")[:140],
	})
	doc.insert(ignore_permissions=True)
	return doc.name


def kopie_merken(msg, ordner, hinweis):
	"""Ob die Kopie im Gesendet-Ordner liegt. Liefert einen Hinweis für den Benutzer (abgelehnte Empfänger zuerst)."""
	mid = (msg.get("Message-ID") or "").strip()
	name = frappe.db.get_value(DOCTYPE, {"message_id": mid}, "name") if mid else None
	if not name:
		return hinweis
	frappe.db.set_value(DOCTYPE, name, {"kopie_ordner": ordner, "kopie_ok": 0 if hinweis else 1, "kopie_hinweis": _text(hinweis, 500)}, update_modified=False)
	abgelehnt = json.loads(frappe.db.get_value(DOCTYPE, name, "abgelehnt") or "[]")
	if not abgelehnt:
		return hinweis
	text = _("Der Mailserver hat diese Empfänger abgelehnt: {0}").format("; ".join(f"{a['adresse']} ({a['grund']})" if a.get("grund") else a["adresse"] for a in abgelehnt))
	return "\n".join(x for x in (text, hinweis) if x)


# ----------------------------------------------------------------- Rückläufer
def offen():
	"""Gibt es Mails, auf deren Rückläufer noch geachtet werden muss?"""
	return bool(frappe.db.exists(DOCTYPE, {"datum": [">=", add_days(now_datetime(), -TAGE_RUECKLAEUFER)]}))


def suchen(m, ab):
	"""UIDs möglicher Rückläufer seit `ab` (Suche auf dem Server). Fehler der Suche brechen den Abruf nicht ab."""
	from cnc_one.logic.mail import _imap_datum

	try:
		_typ, daten = m.uid(
			"SEARCH", "SINCE", _imap_datum(ab), "OR", "OR", "FROM", '"mailer-daemon"', "FROM", '"postmaster"', "HEADER", "Content-Type", '"delivery-status"',
		)
		return [int(u) for u in (daten[0] or b"").split()]
	except Exception:
		return []


def ist_rueckmeldung(msg):
	"""Zustellbericht oder Mail eines Mail-Daemons (keine Lesebestätigung, keine normale Mail)."""
	from cnc_one.logic.mail import absender

	if msg.get_content_type() == "multipart/report":
		return (msg.get_param("report-type") or "").lower() == "delivery-status"
	return bool(DAEMON.match(absender(msg.get("From"))[1] or ""))


def _inhalt(msg, roh):
	"""Der ganze Text des Rückläufers (roh und dekodiert), dazu die Message-IDs eingebetteter Mails."""
	teile = [roh.decode("utf-8", "replace")[:2_000_000]]
	for i, teil in enumerate(msg.walk()):
		if i and teil.get("Message-ID"):
			teile.append(str(teil.get("Message-ID")))
		if teil.is_multipart() or teil.get_content_maintype() not in ("text", "message"):
			continue
		try:
			daten = teil.get_payload(decode=True)
		except Exception:
			daten = None
		if isinstance(daten, bytes):
			teile.append(daten.decode("utf-8", "replace")[:500_000])
	return "\n".join(teile)


def auswerten(msg, roh):
	"""(Message-IDs im Rückläufer, Empfänger aus dem Zustellbericht [{adresse, aktion, status, grund}], Text)."""
	text = _inhalt(msg, roh)
	ids = set(MESSAGE_ID.findall(text)) - {(msg.get("Message-ID") or "").strip()}
	empf = []
	for teil in msg.walk():
		if teil.get_content_type() != "message/delivery-status":
			continue
		bloecke = teil.get_payload()
		for b in bloecke if isinstance(bloecke, list) else []:
			adr = str(b.get("Final-Recipient") or b.get("Original-Recipient") or "")
			if not adr:
				continue
			empf.append({
				"adresse": adr.split(";", 1)[-1].strip().strip("<>").lower(), "aktion": _text(b.get("Action"), 20).lower(),
				"status": _text(b.get("Status"), 20), "grund": _text(b.get("Diagnostic-Code"), 300),
			})
	return ids, empf, text


def verbuchen(msg, roh):
	"""Ordnet einen Rückläufer unseren gesendeten Mails zu. Liefert die Namen der geänderten Einträge."""
	from cnc_one.logic.mail import _datum

	ids, empf, text = auswerten(msg, roh)
	if not ids:
		return []
	eintraege = frappe.get_all(DOCTYPE, filters={"message_id": ["in", list(ids)[:500]]}, fields=["name", "status", "empfaenger"])
	fehl = [e for e in empf if e["aktion"] == "failed"]
	spaeter = [e for e in empf if e["aktion"] == "delayed"]
	zugestellt = [e for e in empf if e["aktion"] in ("delivered", "relayed", "expanded")]
	if fehl or not empf:
		status, betroffen = "Nicht zugestellt", fehl
	elif spaeter:
		status, betroffen = "Verzögert", spaeter
	elif zugestellt:
		status, betroffen = "Zugestellt", zugestellt
	else:
		return []
	geaendert = []
	for v in eintraege:
		if status != "Nicht zugestellt" and v.status == "Nicht zugestellt":
			continue  # eine spätere Verzögerungs-/Erfolgsmeldung hebt „nicht zugestellt“ nicht auf
		if status == "Zugestellt" and v.status != "Angenommen":
			continue
		liste = betroffen
		if not liste:  # Rückläufer ohne Zustellbericht: unsere Empfänger, die im Text stehen
			im_text = {a.lower() for a in ADRESSE.findall(text)}
			liste = [{"adresse": a, "aktion": "failed", "status": "", "grund": ""} for a in (x.strip() for x in (v.empfaenger or "").split(",")) if a and a in im_text]
		frappe.db.set_value(DOCTYPE, v.name, {
			"status": status, "rueckmeldung_datum": _datum(msg), "rueckmeldung_id": (msg.get("Message-ID") or "").strip()[:250],
			"rueckmeldung_betreff": _text(msg.get("Subject"), 140), "rueckmeldung": json.dumps(liste, ensure_ascii=False),
		})
		geaendert.append(v.name)
	return geaendert


def rueckmeldung(roh):
	"""Beim Abruf: Ist die Mail ein Rückläufer? Dann zuordnen und True (die Mail wird nicht weiter verarbeitet)."""
	import email

	from cnc_one.logic.mail import POLICY

	try:
		msg = email.message_from_bytes(roh, policy=POLICY)
		if not ist_rueckmeldung(msg):
			return False
	except Exception:
		return False
	try:
		verbuchen(msg, roh)
	except Exception:
		frappe.log_error(title="CNC One: Rückläufer zuordnen")
	return True


# ----------------------------------------------------------------- Anzeige
def ui(v):
	abgelehnt = json.loads(v.abgelehnt or "[]") if v.get("abgelehnt") else []
	rueck = json.loads(v.rueckmeldung or "[]") if v.get("rueckmeldung") else []
	seite = SEITEN.get(v.bezug_doctype or "", "")
	erster = (v.bezug_name or "").split(",")[0].strip()
	return {
		"id": v.name, "datum": str(v.datum or "")[:19].replace(" ", "T"), "benutzer": v.benutzer or "", "status": v.status or "",
		"betreff": v.betreff or "", "messageId": v.message_id or "", "empfaenger": v.empfaenger or "",
		"serverAntwort": v.server_antwort or "", "abgelehnt": abgelehnt,
		"kopieOrdner": v.kopie_ordner or "", "kopieOk": bool(v.kopie_ok), "kopieHinweis": v.kopie_hinweis or "",
		"bezugTyp": v.bezug_doctype or "", "bezugName": v.bezug_name or "", "bezugTitel": BEZUG_NAMEN.get(v.bezug_doctype or "", v.bezug_doctype or ""),
		"bezugLink": seite.format(erster) if seite and erster else "",
		"rueckmeldungDatum": str(v.rueckmeldung_datum or "")[:19].replace(" ", "T"), "rueckmeldungBetreff": v.rueckmeldung_betreff or "",
		"rueckmeldung": rueck,
	}


FELDER = [
	"name", "datum", "benutzer", "status", "betreff", "message_id", "empfaenger", "server_antwort", "abgelehnt", "kopie_ordner",
	"kopie_ok", "kopie_hinweis", "bezug_doctype", "bezug_name", "rueckmeldung_datum", "rueckmeldung_betreff", "rueckmeldung",
]


def zu_ids(ids):
	"""{message_id: Versand-Eintrag (UI)} für den Verlauf; ohne Leserecht leer."""
	ids = [i for i in dict.fromkeys(ids) if i]
	if not ids or not frappe.has_permission(DOCTYPE, "read"):
		return {}
	return {v.message_id: ui(v) for v in frappe.get_all(DOCTYPE, filters={"message_id": ["in", ids]}, fields=FELDER)}
