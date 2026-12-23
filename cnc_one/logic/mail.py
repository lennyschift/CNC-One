"""Mails aus dem gemeinsamen Postfach holen (IMAP) und im Posteingang einordnen.

Geholt werden Mails bekannter Absender (Kontakte der Kunden, Lieferanten und deren Domains, ohne Freemail-Anbieter) und
Mails mit einem Stichwort im Betreff (neue Kunden). Alles andere bleibt nur im Postfach: Für die übrigen Mails werden
nur die Kopfzeilen (Absender, Message-ID) gelesen. Das Postfach bleibt unverändert: Der Ordner wird nur lesend
geöffnet, Mails bleiben ungelesen. Antwortet ein Kunde im Verlauf, kommt seine Mail zur bestehenden Anfrage.

Eingeordnet wird nach Anfrage, Bestellung, Rechnung, Lieferant und Sonstiges (Stichwörter einstellbar); E-Rechnungen
werden immer erkannt und als Eingangsrechnung angelegt. Die Prüfung des Absenders durch das Postfach (SPF/DKIM/DMARC) wird
mitgelesen, ein fehlgeschlagener Absender nie automatisch zugeordnet.

Schutz vor Schadsoftware (`anhang_pruefen`): Übernommen werden nur freigegebene Dateitypen (Zeichnungen, CAD, Bilder,
Office ohne Makros …, einstellbar); der Inhalt muss zur Endung passen (eine „.pdf“ muss wirklich ein PDF sein), PDFs mit
aktiven Inhalten (JavaScript, Programmstart, eingebettete Dateien außer E-Rechnungs-XML) und Office-Dateien mit Makros
werden gesperrt. Gesperrte Anhänge bleiben nur im Postfach. Nichts wird ausgeführt oder geöffnet: Der Server liest
Dateien nur als Daten (XML ohne externe Verweise, ZIP im Speicher ohne Pfade), angezeigt wird im Browser (pdf.js).
"""

import base64
import email
import hashlib
import imaplib
import io
import json
import re
import smtplib
import ssl
import time
import zipfile
from email.policy import default as POLICY
from email.utils import getaddresses, parsedate_to_datetime
from zoneinfo import ZoneInfo

import frappe
from frappe import _
from frappe.utils import add_days, get_system_timezone, getdate, now_datetime

from cnc_one.logic import siebenz

# Bei diesen Anbietern sagt die Domain nichts über den Kunden
FREEMAIL = {
	"gmail.com", "googlemail.com", "web.de", "gmx.de", "gmx.net", "gmx.at", "t-online.de", "outlook.com", "outlook.de",
	"hotmail.com", "hotmail.de", "live.com", "live.de", "yahoo.com", "yahoo.de", "icloud.com", "me.com", "aol.com",
	"freenet.de", "posteo.de", "mailbox.org", "arcor.de", "online.de", "ionos.de",
}
# Diese Endungen werden nie übernommen (Programme, Skripte, Verknüpfungen, Office-Dateien mit Makros, Abbilder)
GESPERRT = (
	"exe", "com", "bat", "cmd", "scr", "pif", "msi", "msp", "msc", "cpl", "dll", "sys", "js", "jse", "vbs", "vbe", "wsf", "wsh",
	"ps1", "psm1", "hta", "jar", "lnk", "reg", "inf", "scf", "url", "iso", "img", "vhd", "vhdx", "appx", "msix",
	"docm", "dotm", "xlsm", "xltm", "xlam", "pptm", "potm", "ppam", "sldm",
)
# Nur diese Dateitypen werden übernommen (alles andere bleibt im Postfach); einstellbar unter „Erlaubte Dateiendungen“
ERLAUBT = (
	"pdf", "stp", "step", "igs", "iges", "dxf", "dwg", "x_t", "x_b", "sldprt", "sldasm", "slddrw", "stl", "3mf",
	"png", "jpg", "jpeg", "gif", "tif", "tiff", "bmp", "webp", "heic",
	"xml", "zip", "7z", "txt", "csv", "xlsx", "docx", "pptx", "odt", "ods", "msg", "eml",
)
KATEGORIEN = ("Anfrage", "Bestellung", "Liefertermine", "Rechnung", "Lieferant", "Sonstiges")
CAD = (".stp", ".step", ".igs", ".iges", ".dxf", ".dwg", ".x_t", ".sldprt")
MONATE = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
MAX_TEXT = 200_000
MAX_HTML = 500_000
# Aus ZIP- und 7z-Anhängen werden Zeichnungen und CAD-Dateien übernommen, der Rest bleibt im Archiv
AUS_ZIP = ("pdf", "stp", "step", "igs", "iges", "dxf", "dwg", "tif", "tiff")
TIF = ("tif", "tiff")
ZIP_MAX_DATEIEN = 500
ZIP_MAX_MB = 500
ARCHIVE = ("zip", "7z")
ZIP_BALLAST = (".ds_store", "thumbs.db", "desktop.ini")


def einstellungen():
	return frappe.get_single("Mail Einstellungen")


def stichwoerter(s):
	return [z.strip() for z in (s.stichwoerter or "").splitlines() if z.strip()]


def _zeilen(text):
	return [z.strip() for z in (text or "").splitlines() if z.strip()]


def freemail(s=None):
	"""Freemail-Domains aus den Einstellungen, sonst die Standardliste."""
	s = s or einstellungen()
	eigene = {z.lower().lstrip("@") for z in _zeilen(s.get("freemail_domains"))}
	return eigene or FREEMAIL


def gesperrte_absender(s=None):
	"""Adressen und Domains, deren Mails nie geholt werden (auch mit Stichwort im Betreff), klein geschrieben."""
	s = s or einstellungen()
	return {z.lower().strip().lstrip("@") for z in _zeilen(s.get("ignorierte_absender")) if z.strip()}


def absender_gesperrt(adresse, gesperrt):
	"""Steht die Adresse oder ihre Domain (auch eine übergeordnete: „kleinanzeigen.de“ sperrt „mail.kleinanzeigen.de“) auf der Liste?"""
	adresse = (adresse or "").lower()
	if not adresse or not gesperrt:
		return False
	if adresse in gesperrt:
		return True
	domain = adresse.rsplit("@", 1)[-1]
	teile = domain.split(".")
	return any(".".join(teile[i:]) in gesperrt for i in range(len(teile) - 1))


def gesperrte_endungen(s=None):
	s = s or einstellungen()
	eigene = {z.lower().lstrip(".") for z in re.split(r"[\s,;]+", s.get("gesperrte_endungen") or "") if z.strip()}
	return eigene or set(GESPERRT)


def erlaubte_endungen(s=None):
	s = s or einstellungen()
	eigene = {z.lower().lstrip(".") for z in re.split(r"[\s,;]+", s.get("erlaubte_endungen") or "") if z.strip()}
	# wer ZIP erlaubt, erlaubt auch 7z (beides wird gleich geprüft und ausgepackt); sperren geht über die gesperrten Endungen
	return (eigene | {"7z"} if "zip" in eigene else eigene) or set(ERLAUBT)


def _endung(name):
	n = (name or "").lower().strip().rstrip(". ")
	return n.rsplit(".", 1)[-1] if "." in n else ""


def _ist_text(daten):
	"""Reiner Text (z. B. STEP, IGES, DXF, CSV): keine Nullbytes am Anfang."""
	return b"\x00" not in daten[:8192]


# Woran der Inhalt eines Dateityps zu erkennen ist (Anfang der Datei); fehlt ein Typ, wird nur auf Programme geprüft
def _passt(endung, d):
	kopf = d[:16]
	ole = kopf[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
	pruef = {
		"pdf": lambda: b"%PDF-" in d[:1024],
		"png": lambda: kopf[:8] == b"\x89PNG\r\n\x1a\n",
		"jpg": lambda: kopf[:3] == b"\xff\xd8\xff",
		"gif": lambda: kopf[:6] in (b"GIF87a", b"GIF89a"),
		"tif": lambda: kopf[:4] in (b"II*\x00", b"MM\x00*"),
		"bmp": lambda: kopf[:2] == b"BM",
		"webp": lambda: kopf[:4] == b"RIFF" and d[8:12] == b"WEBP",
		"zip": lambda: kopf[:4] in (b"PK\x03\x04", b"PK\x05\x06"),
		"7z": lambda: kopf[:6] == siebenz.KENNUNG,
		"step": lambda: b"ISO-10303-21" in d[:2048].upper(),
		"igs": lambda: _ist_text(d),
		"dxf": lambda: _ist_text(d) or d[:22] == b"AutoCAD Binary DXF\r\n\x1a\x00",
		"dwg": lambda: kopf[:4] == b"AC10",
		"x_t": lambda: _ist_text(d),
		"xml": lambda: d[:1024].lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<"),
		"txt": lambda: _ist_text(d) or kopf[:2] in (b"\xff\xfe", b"\xfe\xff"),
		"msg": lambda: ole,
	}
	gleich = {"jpeg": "jpg", "tiff": "tif", "stp": "step", "iges": "igs", "csv": "txt", "eml": "txt",
		"xlsx": "zip", "docx": "zip", "pptx": "zip", "odt": "zip", "ods": "zip", "3mf": "zip"}
	f = pruef.get(gleich.get(endung, endung))
	return f() if f else True


_PDF_AKTIV = re.compile(rb"/(JavaScript|JS|Launch|RichMedia|ImportData|SubmitForm|GoToE)\b")
_AKTIONEN = {"/JavaScript", "/Launch", "/RichMedia", "/ImportData", "/SubmitForm", "/GoToE", "/Rendition"}


def pdf_aktiv(daten):
	"""Grund, wenn ein PDF aktive Inhalte hat (JavaScript, Programmstart, Formular senden, eingebettete Dateien außer
	der XML einer E-Rechnung), sonst "". Geprüft wird der Rohinhalt und — für gepackte Objekte — der Aufbau mit pypdf;
	ein PDF, das sich nicht lesen lässt, gilt als beschädigt."""
	m = _PDF_AKTIV.search(daten)
	if m:
		return _("PDF enthält aktive Inhalte ({0})").format(m.group(1).decode())
	try:
		from pypdf import PdfReader
		from pypdf.generic import DictionaryObject

		r = PdfReader(io.BytesIO(daten), strict=False)
		if r.is_encrypted:
			try:
				r.decrypt("")
			except Exception:
				return _("PDF ist mit Passwort geschützt")
		wurzel = r.trailer["/Root"].get_object()

		def aktion(a, tiefe=0):
			a = a.get_object() if a is not None else None
			if not isinstance(a, DictionaryObject) or tiefe > 5:
				return ""
			if str(a.get("/S", "")) in _AKTIONEN:
				return str(a.get("/S"))[1:]
			nxt = a.get("/Next")
			for x in (nxt if isinstance(nxt, list) else [nxt] if nxt is not None else []):
				g = aktion(x, tiefe + 1)
				if g:
					return g
			return ""

		namen = wurzel.get("/Names")
		namen = namen.get_object() if namen is not None else {}
		if "/JavaScript" in namen:
			return _("PDF enthält aktive Inhalte (JavaScript)")
		if "/EmbeddedFiles" in namen:
			for dateiname in _eingebettete(namen["/EmbeddedFiles"].get_object()):
				if not dateiname.lower().endswith(".xml"):
					return _("PDF enthält eine eingebettete Datei ({0})").format(dateiname[:60])
		g = aktion(wurzel.get("/OpenAction"))
		for a in (wurzel.get("/AA") or {}).values() if "/AA" in wurzel else []:
			g = g or aktion(a)
		if not g:
			for seite in r.pages:
				for a in (seite.get("/AA") or {}).values() if "/AA" in seite else []:
					g = g or aktion(a)
				for an in seite.get("/Annots") or []:
					an = an.get_object()
					g = g or aktion(an.get("/A"))
					if str(an.get("/Subtype", "")) in ("/FileAttachment", "/RichMedia", "/Screen", "/Movie", "/Sound"):
						g = g or str(an.get("/Subtype"))[1:]
				if g:
					break
		if g:
			return _("PDF enthält aktive Inhalte ({0})").format(g)
	except Exception as e:
		return _("PDF ist beschädigt oder nicht lesbar ({0})").format(str(e)[:80])
	return ""


def _eingebettete(baum, tiefe=0):
	"""Dateinamen im Namensbaum /EmbeddedFiles."""
	out = []
	if tiefe > 6:
		return out
	feld = baum.get("/Names") or []
	for k in range(0, len(feld) - 1, 2):
		spec = feld[k + 1].get_object()
		out.append(str(spec.get("/UF") or spec.get("/F") or feld[k]))
	for kind in baum.get("/Kids") or []:
		out += _eingebettete(kind.get_object(), tiefe + 1)
	return out


def _office_makros(daten):
	"""Office-Datei (OOXML) mit Makros oder ActiveX-Steuerelementen?"""
	try:
		namen = [i.filename.lower() for i in zipfile.ZipFile(io.BytesIO(daten)).infolist()]
	except (zipfile.BadZipFile, ValueError):
		return True
	# Makros, ActiveX und eingebettete OLE-Objekte (darin kann ein Programm stecken)
	return any(n.endswith("vbaproject.bin") or "activex" in n or ("/embeddings/" in n and n.endswith(".bin")) for n in namen)


def ist_programm(daten):
	"""Ausführbares Programm (Windows, Linux, macOS) oder Skript mit Interpreter-Zeile, unabhängig vom Namen."""
	kopf = (daten or b"")[:4]
	return kopf[:2] == b"MZ" or kopf == b"\x7fELF" or kopf in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe") or kopf[:2] == b"#!"


def gesperrt(name, daten, endungen, erlaubt=None):
	"""Grund, warum ein Anhang nicht übernommen wird, oder "": gesperrte oder nicht freigegebene Endung, Inhalt passt
	nicht zur Endung, ausführbares Programm, PDF mit aktiven Inhalten, Office mit Makros, ZIP mit Programmen darin.
	`erlaubt` None = keine Freigabeliste (nur Sperrliste)."""
	endung = _endung(name)
	daten = daten or b""
	if endung in endungen:
		return _("Dateityp .{0} ist gesperrt").format(endung)
	if erlaubt is not None and endung not in erlaubt:
		return _("Dateityp {0} ist nicht freigegeben").format(f".{endung}" if endung else _("ohne Endung"))
	if ist_programm(daten):
		return _("ausführbares Programm")
	if not _passt(endung, daten):
		return _("Inhalt passt nicht zur Endung .{0} (getarnte Datei?)").format(endung)
	if endung == "pdf":
		return pdf_aktiv(daten)
	if endung in ("docx", "xlsx", "pptx") and _office_makros(daten):
		return _("Office-Datei mit Makros oder Steuerelementen")
	if endung in ARCHIVE:
		try:
			innen = gesperrt_im_archiv(name, daten, endungen)
		except ArchivFehler as e:
			return str(e)
		if innen:
			return _("enthält {0}").format(innen)
	return ""


class ArchivFehler(Exception):
	"""Archiv lässt sich nicht öffnen; der Text ist für den Benutzer."""


def _archiv(name, daten):
	"""Dateien in einem ZIP- oder 7z-Archiv (ohne Ordner): [(Pfad, Größe, verschlüsselt, lesen)]."""
	if _endung(name) == "7z":
		try:
			return [(e.pfad, e.groesse, e.verschluesselt, e.lesen) for e in siebenz.oeffnen(daten, ZIP_MAX_MB * 1024 * 1024) if not e.ordner]
		except siebenz.Verschluesselt:
			raise ArchivFehler(_("Archiv ist mit Passwort geschützt"))
		except siebenz.Fehler as e:
			raise ArchivFehler(_("7z-Archiv nicht lesbar: {0}").format(str(e)))
	try:
		z = zipfile.ZipFile(io.BytesIO(daten))
		return [(_zip_name(i), i.file_size, bool(i.flag_bits & 0x1), lambda i=i: z.read(i)) for i in z.infolist() if not i.is_dir()]
	except (zipfile.BadZipFile, ValueError):
		raise ArchivFehler(_("kein gültiges ZIP-Archiv"))


def gesperrt_im_archiv(name, daten, endungen):
	"""Name der ersten Datei im Archiv, deren Endung gesperrt ist (Programm, Skript …), sonst ""."""
	for pfad, _g, _v, _l in _archiv(name, daten):
		if _endung(pfad) in endungen:
			return pfad.replace("\\", "/").rsplit("/", 1)[-1]
	return ""


def lieferanten_adressen():
	"""{Lieferant: {alle Adressen}}: E-Mail, weitere Adressen und die Adressen der Ansprechpartner."""
	out = {}
	for l in frappe.get_all("Lieferant", fields=["name", "email", "weitere_emails"]):
		out[l.name] = {a for a in [(l.email or "").strip().lower(), *(z.lower() for z in _zeilen(l.weitere_emails))] if "@" in a}
	for k in frappe.get_all("Lieferant Kontakt", filters={"parenttype": "Lieferant", "email": ["is", "set"]}, fields=["parent", "email"]):
		if "@" in (k.email or ""):
			out.setdefault(k.parent, set()).add(k.email.strip().lower())
	return out


def bekannte_absender(fm=None):
	"""(Adressen, Domains) der Kunden-Kontakte und Lieferanten. Domains nur außerhalb der Freemail-Anbieter."""
	fm = fm if fm is not None else freemail()
	adressen = {(e or "").strip().lower() for e in frappe.get_all("Kunde Kontakt", filters={"parenttype": "Kunde", "email": ["is", "set"]}, pluck="email")}
	for a in lieferanten_adressen().values():
		adressen.update(a)
	adressen = {a for a in adressen if "@" in a}
	domains = {a.rsplit("@", 1)[1] for a in adressen} - set(fm)
	return adressen, domains


def ist_bekannt(adresse, adressen, domains):
	a = (adresse or "").lower()
	return bool(a) and (a in adressen or ("@" in a and a.rsplit("@", 1)[1] in domains))


def lieferant_zur_adresse(adresse, fm=None):
	"""Lieferant mit dieser Adresse (E-Mail oder weitere Adressen), sonst mit derselben Domain (nicht bei Freemail)."""
	a = (adresse or "").strip().lower()
	if "@" not in a:
		return None
	fm = fm if fm is not None else freemail()
	liste = sorted(lieferanten_adressen().items())
	for name, adressen in liste:
		if a in adressen:
			return name
	domain = a.rsplit("@", 1)[1]
	if domain in fm:
		return None
	for name, adressen in liste:
		if any(x.endswith("@" + domain) for x in adressen):
			return name
	return None


def absender_pruefung(msg):
	"""(Text, Warnung) aus der Prüfung des eigenen Postfachs (Authentication-Results, oberste Kopfzeile = unser Server)."""
	kopf = msg.get_all("Authentication-Results") or []
	if not kopf:
		return "", False
	text = str(kopf[0]).lower()
	ergebnis = {}
	for art in ("spf", "dkim", "dmarc"):
		t = re.search(art + r"\s*=\s*([a-z]+)", text)
		if t:
			ergebnis[art] = t.group(1)
	warnung = ergebnis.get("dmarc") == "fail" or (ergebnis.get("spf") in ("fail", "softfail") and ergebnis.get("dkim") != "pass")
	return " · ".join(f"{k.upper()} {v}" for k, v in ergebnis.items()), warnung


def _treffer(woerter, *texte):
	"""Kommt eines der Wörter am Wortanfang in einem der Texte vor (Groß-/Kleinschreibung egal; „Rechnung“ trifft auch „Rechnungen“)?"""
	for w in woerter:
		muster = re.compile(r"(?<![\w])" + re.escape(w.lower()), re.I)
		if any(muster.search(t or "") for t in texte):
			return True
	return False


def einordnen(s, betreff, dateinamen, kunde=None, lieferant=None, erechnung=False):
	"""Art der Mail: Anfrage, Bestellung, Rechnung, Lieferant oder Sonstiges.

	E-Rechnung → Rechnung. Rechnungs-Stichwort von einem Lieferanten oder Unbekannten → Rechnung. Lieferant → Lieferant.
	Bestell-Stichwort (Betreff oder Dateiname) → Bestellung. Anfrage-Stichwort → Anfrage. Ein bekannter Kunde mit
	Zeichnungen oder CAD-Dateien ohne Stichwort → Anfrage (so fallen auch Anfragen ohne passendes Wort nicht durch).
	Sonst Sonstiges. Umsortieren geht im Posteingang mit einem Klick."""
	namen = " ".join(dateinamen or [])
	if erechnung:
		return "Rechnung"
	if (lieferant or not kunde) and _treffer(_zeilen(s.get("woerter_rechnung")) or ["Rechnung", "Invoice"], betreff, namen):
		return "Rechnung"
	if lieferant and not kunde:
		return "Lieferant"
	if _treffer(_zeilen(s.get("woerter_bestellung")) or ["Bestellung", "Order"], betreff, namen):
		return "Bestellung"
	if _treffer(stichwoerter(s), betreff):
		return "Anfrage"
	if kunde and any((n or "").lower().endswith(CAD + (".pdf",)) for n in dateinamen or []):
		return "Anfrage"
	return "Sonstiges"


# ----------------------------------------------------------------- Verbindung
def _ssl():
	return ssl.create_default_context()


def imap_verbinden(s):
	"""Angemeldete IMAP-Verbindung mit den Einstellungen."""
	from cnc_one.logic import mailfehler

	if not (s.imap_server and s.benutzer):
		frappe.throw(_("Bitte zuerst Server und Benutzer des Postfachs eintragen."))
	passwort = s.get_password("passwort", raise_exception=False)
	if not passwort:
		frappe.throw(_("Bitte zuerst das Passwort des Postfachs eintragen."))
	port = int(s.imap_port or (993 if s.verschluesselung == "SSL/TLS" else 143))
	with mailfehler.klartext(s.imap_server, port, s.benutzer):
		if s.verschluesselung == "SSL/TLS":
			m = imaplib.IMAP4_SSL(s.imap_server, port, ssl_context=_ssl(), timeout=30)
		else:
			m = imaplib.IMAP4(s.imap_server, port, timeout=30)
			if s.verschluesselung == "STARTTLS":
				m.starttls(_ssl())
		with mailfehler.anmeldung(s.imap_server, s.benutzer):
			m.login(s.benutzer, passwort)
	return m


def ordnername(name):
	"""Ordnername für IMAP: in Anführungszeichen, Umlaute als modifiziertes UTF-7 (RFC 3501)."""
	out, puffer = [], ""

	def leeren():
		nonlocal puffer
		if puffer:
			b = base64.b64encode(puffer.encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
			out.append(f"&{b}-")
			puffer = ""

	for z in name or "INBOX":
		if 0x20 <= ord(z) <= 0x7E:
			leeren()
			out.append("&-" if z == "&" else z)
		else:
			puffer += z
	leeren()
	return '"' + "".join(out).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _imap_datum(d):
	"""Datum für IMAP SINCE („01-Nov-2026“). Frappe liefert gespeicherte Datumsfelder auch als Text („2026-11-01“)."""
	d = getdate(d)
	return f"{d.day:02d}-{MONATE[d.month - 1]}-{d.year}"


def suchen(m, woerter, ab=None):
	"""UIDs der Mails, deren Betreff eines der Stichwörter enthält (Suche auf dem Server)."""
	uids = set()
	datum = ["SINCE", _imap_datum(ab)] if ab else []
	for w in woerter:
		if w.isascii():
			_typ, daten = m.uid("SEARCH", *datum, "SUBJECT", '"' + w.replace("\\", "\\\\").replace('"', '\\"') + '"')
		else:
			m.literal = w.encode("utf-8")
			_typ, daten = m.uid("SEARCH", "CHARSET", "UTF-8", *datum, "SUBJECT")
		for u in (daten[0] or b"").split():
			uids.add(int(u))
	return sorted(uids)


def kopfzeilen(m, uids):
	"""{ uid: (message_id, absender) } aus den Kopfzeilen, ohne die Mails zu laden."""
	out = {}
	if not uids:
		return out
	_typ, daten = m.uid("FETCH", ",".join(str(u) for u in uids), "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM)])")
	for teil in daten:
		if not isinstance(teil, tuple):
			continue
		treffer = re.search(rb"UID (\d+)", teil[0])
		if not treffer:
			continue
		kopf = email.message_from_bytes(teil[1], policy=POLICY)
		out[int(treffer.group(1))] = ((kopf.get("Message-ID") or "").strip(), absender(kopf.get("From"))[1])
	return out


def absender(wert):
	"""(Name, Adresse) des Absenders; die erste Angabe mit @, auch bei einem Komma im Namen ohne Anführungszeichen."""
	paare = getaddresses([str(wert or "")])
	for i, (name, adresse) in enumerate(paare):
		if "@" in adresse:
			vorher = [n or a for n, a in paare[:i] if "@" not in a]
			return (", ".join([*vorher, name]) if vorher and name else name or ", ".join(vorher)).strip(), adresse.lower()
	return "", ""


def laden(m, uid):
	_typ, daten = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
	for teil in daten:
		if isinstance(teil, tuple):
			return teil[1]
	return None


def smtp_senden(s, msg, empfaenger, bezug=None):
	"""Verschickt die Mail über den SMTP-Server des Postfachs und legt den Eintrag im Versandprotokoll an (Antwort des
	Servers, abgelehnte Empfänger). `bezug` = (Doctype, Name) des Belegs, zu dem die Mail gehört."""
	from cnc_one.logic import mailfehler, programm, versand

	programm.mail_pruefen(msg)
	if not (s.smtp_server and s.benutzer):
		frappe.throw(_("Bitte zuerst den SMTP-Server und den Benutzer des Postfachs eintragen."))
	passwort = s.get_password("passwort", raise_exception=False)
	if not passwort:
		frappe.throw(_("Bitte zuerst das Passwort des Postfachs eintragen."))
	port = int(s.smtp_port or (465 if s.verschluesselung == "SSL/TLS" else 587))
	antwort = {}

	def stand():
		# bricht die Verbindung nach Beginn der Übertragung ab, kann die Mail trotzdem angekommen sein
		if antwort.get("begonnen"):
			return _("Es ist unklar, ob die Mail verschickt wurde. Bitte vor dem erneuten Senden beim Empfänger nachfragen.")
		return _("Die Mail wurde nicht verschickt.")

	with mailfehler.klartext(s.smtp_server, port, s.benutzer, stand):
		if s.verschluesselung == "SSL/TLS":
			k = smtplib.SMTP_SSL(s.smtp_server, port, context=_ssl(), timeout=30)
		else:
			k = smtplib.SMTP(s.smtp_server, port, timeout=30)
			if s.verschluesselung == "STARTTLS":
				k.starttls(context=_ssl())
		try:
			k.login(s.benutzer, passwort)
			# smtplib gibt die Antwort auf DATA („250 OK queued as …“) nicht zurück: mitschreiben
			daten = getattr(k, "data", None)
			if daten:
				def _data(m):
					antwort["begonnen"] = True
					antwort["r"] = daten(m)
					antwort["begonnen"] = False
					return antwort["r"]

				k.data = _data
			abgelehnt = k.send_message(msg, from_addr=s.benutzer, to_addrs=empfaenger)
		finally:
			try:
				k.quit()
			except Exception:
				pass
	versand.merken(msg, empfaenger, antwort.get("r"), abgelehnt if isinstance(abgelehnt, dict) else None, bezug)


def gesendet_ablegen(s, msg):
	"""Legt eine Kopie in den Gesendet-Ordner (gelesen). Liefert "" oder einen Hinweis; verschickt ist die Mail so oder so.
	Das Ergebnis steht auch im Versandprotokoll, dazu im Hinweis die Empfänger, die der Server abgelehnt hat."""
	from cnc_one.logic import versand

	ordner, hinweis = _kopie_ablegen(s, msg)
	return versand.kopie_merken(msg, ordner, hinweis)


def _anhaengen(m, ordner, msg):
	"""Mail in einen Ordner legen (gelesen). Liefert "" oder die Antwort des Servers."""
	try:
		typ, daten = m.append(ordnername(ordner), r"(\Seen)", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
	except Exception as e:
		return str(e)[:200] or type(e).__name__
	return "" if typ == "OK" else ((daten or [b""])[0] or b"").decode(errors="replace")[:200] or typ


def _kopie_ablegen(s, msg):
	"""Kopie in den eingestellten Gesendet-Ordner. Fehlt der Ordner (oder ist keiner eingestellt), nimmt CNC One den
	Ordner, den der Mailserver als „Gesendet“ markiert, und merkt ihn sich in den Einstellungen. → (Ordner, Hinweis)"""
	ordner = (s.gesendet_ordner or "").strip()
	try:
		m = imap_verbinden(s)
		try:
			fehler = _anhaengen(m, ordner, msg) if ordner else "kein Ordner eingestellt"
			if fehler:
				gefunden = gesendet_erkennen(ordner_liste(m))
				if gefunden and gefunden != ordner and not _anhaengen(m, gefunden, msg):
					frappe.db.set_single_value("Mail Einstellungen", "gesendet_ordner", gefunden)
					return gefunden, ""
		finally:
			try:
				m.logout()
			except Exception:
				pass
		if fehler:
			return ordner, _("Die Kopie liegt nicht im Ordner „{0}“: {1}").format(ordner or "Gesendet", fehler)
	except Exception as e:
		frappe.clear_messages()
		return ordner, _("Die Kopie liegt nicht im Ordner „{0}“: {1}").format(ordner or "Gesendet", str(e)[:500])
	return ordner, ""


# ----------------------------------------------------------------- Ordner des Postfachs
LIST_ZEILE = re.compile(r'^\((?P<flags>[^)]*)\)\s+(?:NIL|"(?:[^"\\]|\\.)*")\s+(?P<name>.+)$')
# übliche Namen, falls der Server keine Markierung (RFC 6154) mitschickt
GESENDET_NAMEN = ("sent", "sent items", "sent messages", "sent mail", "gesendet", "gesendete objekte", "gesendete elemente", "gesendete nachrichten")


def ordner_dekodieren(name):
	"""Ordnername vom Server (modifiziertes UTF-7, RFC 3501) lesbar machen, z. B. "Entw&APw-rfe" → "Entwürfe"."""
	def ersetzen(t):
		inhalt = t.group(1)
		if not inhalt:
			return "&"
		b = inhalt.replace(",", "/")
		try:
			return base64.b64decode(b + "=" * (-len(b) % 4)).decode("utf-16-be")
		except Exception:
			return t.group(0)

	return re.sub(r"&([^-]*)-", ersetzen, name)


def ordner_liste(m):
	"""Alle Ordner des Postfachs: [{name, flags}] mit lesbaren Namen; flags z. B. {"\\sent", "\\hasnochildren"}."""
	typ, daten = m.list()
	if typ != "OK":
		return []
	out = []
	teile = list(daten or [])
	i = 0
	while i < len(teile):
		x = teile[i]
		i += 1
		if isinstance(x, tuple):  # Name als Literal: (Kopf mit {n}, Name)
			kopf, name = x[0].decode(errors="replace"), x[1].decode(errors="replace")
			z = LIST_ZEILE.match(kopf.rsplit("{", 1)[0].strip() + ' "x"')
			if z:
				out.append({"name": ordner_dekodieren(name), "flags": {f.lower() for f in z.group("flags").split()}})
			continue
		if not x:
			continue
		z = LIST_ZEILE.match(x.decode(errors="replace").strip())
		if not z:
			continue
		name = z.group("name").strip()
		if name.startswith('"') and name.endswith('"'):
			name = name[1:-1].replace('\\"', '"').replace("\\\\", "\\")
		out.append({"name": ordner_dekodieren(name), "flags": {f.lower() for f in z.group("flags").split()}})
	return [o for o in out if "\\noselect" not in o["flags"] and "\\nonexistent" not in o["flags"]]


def ordner_anzahl(m, name):
	"""Anzahl der Mails in einem Ordner (IMAP STATUS), None wenn der Server sie nicht liefert."""
	try:
		typ, daten = m.status(ordnername(name), "(MESSAGES)")
		t = re.search(rb"MESSAGES\s+(\d+)", (daten or [b""])[0] or b"") if typ == "OK" else None
		return int(t.group(1)) if t else None
	except Exception:
		return None


def gesendet_erkennen(liste):
	"""Gesendet-Ordner: den der Server als \\Sent markiert, sonst einen mit üblichem Namen (auch als Unterordner, INBOX.Sent)."""
	for o in liste or []:
		if "\\sent" in o["flags"]:
			return o["name"]
	for wunsch in GESENDET_NAMEN:
		for o in liste or []:
			if re.split(r"[./]", o["name"])[-1].strip().lower() == wunsch:
				return o["name"]
	return ""


# ----------------------------------------------------------------- Abholen
def abholen(s=None):
	"""Holt neue Anfragen. Liefert die Anzahl der neu angelegten Anfragen und Antworten im Verlauf."""
	from frappe.utils.synchronization import filelock

	from cnc_one.logic import versand

	s = s or einstellungen()
	woerter = stichwoerter(s)
	if not woerter and not s.bekannte_absender:
		frappe.throw(_("Bitte mindestens ein Stichwort für den Betreff eintragen oder Mails bekannter Absender abholen."))
	neu = 0
	fehler = []
	with filelock("cnc_one_mail_abruf", timeout=60):
		m = imap_verbinden(s)
		try:
			typ, _antwort = m.select(ordnername(s.postfach_ordner or "INBOX"), readonly=True)
			if typ != "OK":
				frappe.throw(_("Den Ordner {0} gibt es im Postfach nicht.").format(s.postfach_ordner or "INBOX"))
			# dazu Antworten der Lieferanten auf unsere Anfragen (Anfragenummer LA-… im Betreff)
			kandidaten = kopfzeilen(m, suchen(m, [*woerter, "LA-"], s.abholen_ab))
			if s.bekannte_absender:
				# Kopfzeilen der Mails seit dem letzten Abruf (3 Tage Puffer), nur bekannte Absender werden geladen
				adressen, domains = bekannte_absender(freemail(s))
				ab = max(d for d in (getdate(s.abholen_ab) if s.abholen_ab else None, getdate(add_days(s.letzter_abruf, -3)) if s.letzter_abruf else None, getdate(add_days(now_datetime(), -30))) if d)
				_typ, daten = m.uid("SEARCH", "SINCE", _imap_datum(ab))
				alle = [int(u) for u in (daten[0] or b"").split()]
				for uid, kopf in kopfzeilen(m, [u for u in alle if u not in kandidaten]).items():
					if ist_bekannt(kopf[1], adressen, domains):
						kandidaten[uid] = kopf
			# Rückläufer zu Mails, die wir gesendet haben (Unzustellbar …), werden zugeordnet und nicht als Anfrage angelegt
			if versand.offen():
				ab_r = max(d for d in (getdate(add_days(s.letzter_abruf, -3)) if s.letzter_abruf else None, getdate(add_days(now_datetime(), -versand.TAGE_RUECKLAEUFER))) if d)
				kandidaten.update(kopfzeilen(m, [u for u in versand.suchen(m, ab_r) if u not in kandidaten]))
			mids = [mid for mid, _v in kandidaten.values() if mid] or [""]
			bekannt = set(frappe.get_all("Mail Nachricht", filters={"message_id": ["in", mids]}, pluck="message_id"))
			bekannt |= set(frappe.get_all("Mail Versand", filters={"rueckmeldung_id": ["in", mids]}, pluck="rueckmeldung_id"))
			eigene = (s.benutzer or "").lower()
			gesperrt = gesperrte_absender(s)
			for uid, (mid, von) in kandidaten.items():
				if (mid and mid in bekannt) or von == eigene or absender_gesperrt(von, gesperrt):
					continue
				roh = laden(m, uid)
				try:
					if roh and not versand.rueckmeldung(roh) and verarbeiten(roh):
						neu += 1
					frappe.db.commit()
				except Exception as e:
					# eine fehlerhafte Mail hält die anderen nicht auf; sie wird beim nächsten Abruf erneut versucht
					frappe.db.rollback()
					fehler.append(f"{_betreff_kurz(roh)}: {e}")
		finally:
			try:
				m.logout()
			except Exception:
				pass
	text = ("Nicht übernommen: " + " | ".join(fehler))[:1000] if fehler else ""
	if text and text != (s.get("letzter_fehler") or ""):
		frappe.log_error(title="CNC One: Mail nicht übernommen", message=text)  # nur bei neuem Fehler, nicht alle 5 Minuten
	frappe.db.set_single_value("Mail Einstellungen", {"letzter_abruf": now_datetime(), "letzter_fehler": text})
	frappe.db.commit()
	return neu


def _betreff_kurz(roh):
	try:
		return "„" + str(email.message_from_bytes(roh or b"", policy=POLICY).get("Subject") or "ohne Betreff")[:80] + "“"
	except Exception:
		return "eine Mail"



def geplant():
	"""Alle 5 Minuten (Scheduler), nur wenn eingeschaltet. Fehler landen in den Einstellungen und im Fehlerprotokoll.
	Danach das Rechnungspostfach, wenn es eingeschaltet ist."""
	s = einstellungen()
	if s.aktiv:
		try:
			abholen(s)
		except Exception as e:
			frappe.db.rollback()
			frappe.db.set_single_value("Mail Einstellungen", {"letzter_abruf": now_datetime(), "letzter_fehler": str(e)[:1000]})
			frappe.db.commit()
			frappe.log_error(title="CNC One: Mail-Abruf")
	rechnungen_geplant()


# ----------------------------------------------------------------- Rechnungspostfach
def rechnungspostfach():
	return frappe.get_single("Rechnungspostfach")


def rechnungen_abholen(s=None):
	"""Holt alle neuen Mails des Rechnungspostfachs (ohne Stichwörter, jede Mail ist eine Rechnung): Mail im Posteingang
	(Kategorie Rechnung) und je E-Rechnung oder PDF eine Eingangsrechnung. Das Postfach bleibt unverändert (nur lesend).
	Liefert die Anzahl der neuen Mails."""
	from frappe.utils.synchronization import filelock

	s = s or rechnungspostfach()
	neu = 0
	with filelock("cnc_one_rechnung_abruf", timeout=60):
		m = imap_verbinden(s)
		try:
			typ, _antwort = m.select(ordnername(s.postfach_ordner or "INBOX"), readonly=True)
			if typ != "OK":
				frappe.throw(_("Den Ordner {0} gibt es im Postfach nicht.").format(s.postfach_ordner or "INBOX"))
			ab = max(d for d in (getdate(s.abholen_ab) if s.abholen_ab else None, getdate(add_days(s.letzter_abruf, -3)) if s.letzter_abruf else None, getdate(add_days(now_datetime(), -60))) if d)
			_typ, daten = m.uid("SEARCH", "SINCE", _imap_datum(ab))
			kandidaten = kopfzeilen(m, [int(u) for u in (daten[0] or b"").split()])
			bekannt = set(frappe.get_all("Mail Nachricht", filters={"message_id": ["in", [mid for mid, _v in kandidaten.values() if mid] or [""]]}, pluck="message_id"))
			eigene = (s.benutzer or "").lower()
			for uid, (mid, von) in kandidaten.items():
				if (mid and mid in bekannt) or von == eigene:
					continue
				roh = laden(m, uid)
				if roh and verarbeiten(roh, nur_rechnung=True):
					neu += 1
				frappe.db.commit()
		finally:
			try:
				m.logout()
			except Exception:
				pass
	frappe.db.set_single_value("Rechnungspostfach", {"letzter_abruf": now_datetime(), "letzter_fehler": ""})
	frappe.db.commit()
	return neu


def rechnungen_geplant():
	s = rechnungspostfach()
	if not s.aktiv:
		return
	try:
		rechnungen_abholen(s)
	except Exception as e:
		frappe.db.rollback()
		frappe.db.set_single_value("Rechnungspostfach", {"letzter_abruf": now_datetime(), "letzter_fehler": str(e)[:1000]})
		frappe.db.commit()
		frappe.log_error(title="CNC One: Rechnungspostfach")


# ----------------------------------------------------------------- Eine Mail verarbeiten
def _datum(msg):
	try:
		d = parsedate_to_datetime(str(msg.get("Date")))
	except (TypeError, ValueError):
		return now_datetime()
	if d.tzinfo:
		d = d.astimezone(ZoneInfo(get_system_timezone())).replace(tzinfo=None)
	return d


def _adressen(wert):
	return ", ".join(f"{n} <{a}>" if n else a for n, a in getaddresses([str(wert)]) if a) if wert else ""


def _inhalt(teil):
	try:
		return teil.get_content()
	except (LookupError, UnicodeDecodeError):
		return (teil.get_payload(decode=True) or b"").decode("utf-8", "replace")


def _roh_html(msg):
	teil = msg.get_body(preferencelist=("html",))
	return _inhalt(teil) if teil is not None else ""


def html_zu_text(html):
	"""Text aus HTML; jede Tabellenzeile bleibt eine Zeile (Zellen mit | getrennt), damit Teilenummer und Menge zusammenstehen."""
	from bs4 import BeautifulSoup
	from frappe.core.utils import html_to_plain_text

	soup = BeautifulSoup(html or "", "html.parser")
	for tr in soup.find_all("tr"):
		zellen = [" ".join(c.get_text(" ", strip=True).split()) for c in tr.find_all(["td", "th"])]
		neu = soup.new_tag("p")
		neu.string = " | ".join(zellen) if any(zellen) else ""
		tr.replace_with(neu)
	for t in soup.find_all(["table", "tbody", "thead"]):
		t.unwrap()
	return html_to_plain_text(str(soup))


def _text(msg):
	html = _roh_html(msg)
	if html:
		inhalt = html_zu_text(html)
	else:
		teil = msg.get_body(preferencelist=("plain",))
		inhalt = _inhalt(teil) if teil is not None else ""
	return re.sub(r"\n{3,}", "\n\n", inhalt.replace("\r\n", "\n")).strip()[:MAX_TEXT]


def html_bereinigen(html, bilder=None):
	"""HTML einer Mail sicher machen: ohne Skripte und Ereignisse (Frappe/nh3), ohne Stylesheets und Bilder fremder Server.
	Eingebettete Bilder (cid:) zeigen auf die gespeicherten Dateien in `bilder` { cid: url }. Liefert den Inhalt des body."""
	from bs4 import BeautifulSoup
	from frappe.utils.html_utils import sanitize_html

	soup = BeautifulSoup(sanitize_html(html or "", always_sanitize=True), "html.parser")
	for t in soup.find_all(["link", "meta", "base", "title", "head"]):
		t.decompose()
	for img in soup.find_all("img"):
		src = (img.get("src") or "").strip()
		url = (bilder or {}).get(src[4:].strip("<>")) if src.lower().startswith("cid:") else None
		if url:
			img["src"] = url
		elif not src.startswith("data:image/"):
			img.decompose()
	for t in soup.find_all(style=True):
		if "url(" in t["style"].lower():
			t["style"] = re.sub(r"url\([^)]*\)", "none", t["style"], flags=re.I)
	for t in soup.find_all(background=True):
		del t["background"]
	koerper = soup.body.decode_contents() if soup.body else str(soup)
	return koerper.strip()[:MAX_HTML]


def tabellen(html):
	"""Tabellen einer Mail als Zeilen mit Zellentexten (für Teilenummer und Menge). Äußere Layout-Tabellen fallen weg."""
	from bs4 import BeautifulSoup

	out = []
	for t in BeautifulSoup(html or "", "html.parser").find_all("table"):
		if t.find("table"):
			continue
		zeilen = [z for z in _raster(t) if any(z)]
		if len(zeilen) >= 2:
			out.append(zeilen)
	return out


def _spannweite(zelle, attr):
	try:
		return max(1, min(50, int(zelle.get(attr) or 1)))
	except ValueError:
		return 1


def _raster(tabelle):
	"""Zellentexte als gleichmäßiges Raster: eine über mehrere Spalten verbundene Zelle (colspan) belegt alle ihre
	Spalten (Text in der ersten, die übrigen leer), eine über Zeilen verbundene (rowspan) gilt auch in den Zeilen darunter."""
	zeilen, offen = [], {}  # offen: Spalte -> [verbleibende Zeilen, Text]
	for tr in tabelle.find_all("tr"):
		z, spalte = [], 0
		zellen = iter(tr.find_all(["td", "th"]))
		zelle = next(zellen, None)
		while zelle is not None or any(s >= spalte for s in offen):
			if spalte in offen:
				rest, text = offen[spalte]
				z.append(text)
				offen[spalte] = [rest - 1, text]
				if rest - 1 <= 0:
					del offen[spalte]
				spalte += 1
				continue
			if zelle is None:
				z.append("")
				spalte += 1
				continue
			text = " ".join(zelle.get_text(" ", strip=True).split())
			breit, hoch = _spannweite(zelle, "colspan"), _spannweite(zelle, "rowspan")
			for i in range(breit):
				z.append(text if i == 0 else "")
				if hoch > 1:
					offen[spalte + i] = [hoch - 1, text if i == 0 else ""]
			spalte += breit
			zelle = next(zellen, None)
		zeilen.append(z)
	breite = max((len(z) for z in zeilen), default=0)
	return [z + [""] * (breite - len(z)) for z in zeilen]


def _inline_bilder(msg):
	"""(cid, Dateiname, Inhalt) der eingebetteten Bilder (z. B. Screenshots im Text)."""
	out = []
	for teil in msg.walk():
		cid = (teil.get("Content-ID") or "").strip().strip("<>")
		if cid and teil.get_content_type().startswith("image/") and teil.get_content_disposition() != "attachment":
			inhalt = teil.get_payload(decode=True)
			if inhalt:
				endung = teil.get_content_subtype().replace("jpeg", "jpg")
				out.append((cid, teil.get_filename() or f"bild-{len(out) + 1}.{endung}", inhalt))
	return out


def _anhaenge(msg):
	"""(Dateiname, Inhalt) der Anhänge. Bilder aus der Signatur (eingebettet, ohne Anhang-Kennzeichen) bleiben weg."""
	out = []
	for teil in msg.iter_attachments():
		name = teil.get_filename()
		typ = teil.get_content_type()
		if not name or typ == "message/rfc822":
			continue
		if typ.startswith("image/") and teil.get("Content-ID") and teil.get_content_disposition() != "attachment":
			continue
		inhalt = teil.get_payload(decode=True)
		if inhalt:
			out.append((name, inhalt))
	return out


def _zip_name(info):
	"""Pfad im ZIP mit richtigen Umlauten: ohne UTF-8-Kennzeichen steht er im DOS-Zeichensatz (deutsches Windows: cp850)."""
	if info.flag_bits & 0x800:
		return info.filename
	roh = info.filename.encode("cp437")
	try:
		return roh.decode("utf-8")
	except UnicodeDecodeError:
		return roh.decode("cp850")


def zip_auspacken(name, inhalt, tiefe=0):
	"""Dateien aus einem ZIP- oder 7z-Anhang: ([(dateiname, ordner, inhalt)], [hinweise]).

	Pfade aus dem Archiv werden nie als Pfad benutzt: Es zählt nur der Dateiname, dazu der letzte Ordner (oft die
	Teilenummer, wenn die Dateien nur „Zeichnung.pdf“ und „Modell.stp“ heißen). Liegt alles in einem einzigen obersten
	Ordner (oft so benannt wie die ZIP), ist das nur ein Rahmen und zählt nicht. Eine ZIP in der ZIP wird eine Ebene
	tief mit ausgepackt; ihr Name gilt dann als Ordner."""
	try:
		infos = _archiv(name, inhalt)
	except ArchivFehler as e:
		return [], [_("{0}: {1}, nicht ausgepackt").format(name, str(e))]
	if len(infos) > ZIP_MAX_DATEIEN or sum(i[1] for i in infos) > ZIP_MAX_MB * 1024 * 1024:
		return [], [_("{0}: zu groß zum Auspacken (höchstens {1} Dateien und {2} MB)").format(name, ZIP_MAX_DATEIEN, ZIP_MAX_MB)]
	eintraege = []
	for i in infos:
		teile = [t for t in i[0].replace("\\", "/").split("/") if t not in ("", ".", "..")]
		if not teile or any(t.lower() == "__macosx" for t in teile) or teile[-1].startswith("._") or teile[-1].lower() in ZIP_BALLAST:
			continue
		eintraege.append((i, teile))
	# ein gemeinsamer oberster Ordner ist nur ein Rahmen
	if eintraege and all(len(t) > 1 for _i, t in eintraege) and len({t[0] for _i, t in eintraege}) == 1:
		eintraege = [(i, t[1:]) for i, t in eintraege]
	out, hinweise, rest = [], [], []
	for i, teile in eintraege:
		datei, ordner = teile[-1], teile[-2] if len(teile) > 1 else ""
		endung = datei.rsplit(".", 1)[-1].lower() if "." in datei else ""
		_pfad, _groesse, verschluesselt, lesen = i
		if verschluesselt:
			hinweise.append(_("{0}: {1} ist verschlüsselt, nicht ausgepackt").format(name, datei))
			continue
		try:
			if endung in ARCHIVE and tiefe == 0:
				innen, h = zip_auspacken(datei, lesen(), tiefe=1)
				out += [(n, o or datei.rsplit(".", 1)[0], x) for n, o, x in innen]
				hinweise += h
			elif endung in AUS_ZIP:
				out.append((datei, ordner, lesen()))
			else:
				rest.append(datei)
		except (zipfile.BadZipFile, siebenz.Fehler, NotImplementedError, OSError, EOFError, RuntimeError) as e:
			hinweise.append(_("{0}: {1} nicht lesbar ({2})").format(name, datei, str(e)[:100]))
	if rest:
		hinweise.append(_("{0}: im Archiv belassen: {1}").format(name, ", ".join(rest[:10]) + (" …" if len(rest) > 10 else "")))
	return out, hinweise


def ist_tif(name):
	return (name or "").rsplit(".", 1)[-1].lower() in TIF and "." in (name or "")


def tif_zu_pdf(daten):
	"""Gescannte TIF-Zeichnung (auch mehrseitig, auch Fax-Kompression) als PDF in Originalgröße: die Auflösung kommt aus
	der Datei, fehlt sie, gelten 200 dpi. So lässt sich die Zeichnung überall wie ein PDF ansehen, messen und schwärzen
	(Text zum Erkennen hat sie nicht, nur das Bild)."""
	from PIL import Image, ImageSequence

	bild = Image.open(io.BytesIO(daten))
	dpi = bild.info.get("dpi") or (0, 0)
	aufloesung = float(dpi[0]) if dpi and dpi[0] and float(dpi[0]) >= 50 else 200.0
	seiten = []
	for s in ImageSequence.Iterator(bild):
		s = s.copy()
		if s.mode not in ("1", "L", "RGB"):
			s = s.convert("L" if s.mode in ("I;16", "I", "F", "LA") else "RGB")
		seiten.append(s)
	if not seiten:
		raise ValueError(_("keine Seite im TIF"))
	out = io.BytesIO()
	seiten[0].save(out, "PDF", save_all=True, append_images=seiten[1:], resolution=aufloesung)
	return out.getvalue()


def tif_als_pdf_ablegen(doc, dateiname, daten, herkunft=None, ablage=None):
	"""Legt zur TIF-Zeichnung ein PDF gleichen Namens am Beleg ab; liefert den Anhang-Eintrag (mit `tif` = Originalname)."""
	pdf = tif_zu_pdf(daten)
	pdf_name = dateiname.rsplit(".", 1)[0] + ".pdf"
	ablage_pdf = (ablage or dateiname).rsplit(".", 1)[0] + ".pdf"
	f = frappe.get_doc({"doctype": "File", "file_name": ablage_pdf, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "is_private": 1, "content": pdf})
	f.insert(ignore_permissions=True)
	return {"name": pdf_name, "url": f.file_url, "groesse": len(pdf), **(herkunft or {}), "tif": dateiname}


def _ids(*werte):
	return [x for w in werte if w for x in re.findall(r"<[^>]+>", str(w))]


def kunde_zur_adresse(adresse):
	"""Kunde, bei dem diese Adresse als Kontakt hinterlegt ist."""
	if not adresse:
		return None
	r = frappe.db.sql("select parent from `tabKunde Kontakt` where parenttype = 'Kunde' and lower(email) = %s limit 1", adresse.lower())
	return r[0][0] if r else None


def kunde_vorschlag(adresse):
	"""Kunde mit einem Kontakt derselben Domain (nicht bei Freemail-Anbietern)."""
	domain = (adresse or "").rsplit("@", 1)[-1].lower()
	if not domain or "@" not in (adresse or "") or domain in FREEMAIL:
		return None
	r = frappe.db.sql("select parent from `tabKunde Kontakt` where parenttype = 'Kunde' and lower(email) like %s limit 1", "%@" + domain)
	return r[0][0] if r else None


def _verlauf(ids):
	"""Bestehende Anfrage, zu deren Verlauf eine der Message-IDs gehört."""
	if not ids:
		return None
	r = frappe.get_all("Mail Nachricht", filters={"message_id": ["in", ids], "parenttype": "Mail Anfrage"}, pluck="parent", limit=1)
	return r[0] if r else None


def verarbeiten(roh, nur_rechnung=False):
	"""Legt eine Mail als Anfrage an oder hängt sie an den Verlauf einer bestehenden. Liefert die Anfrage oder None (schon da).
	`nur_rechnung` (Rechnungspostfach): immer eine eigene Mail der Kategorie Rechnung, jedes PDF wird Eingangsrechnung."""
	msg = email.message_from_bytes(roh, policy=POLICY)
	# Längen wie in den Doctypes (Mail Nachricht/Mail Anfrage): eine einzelne lange Kopfzeile darf den Abruf nie stoppen
	mid = (msg.get("Message-ID") or "").strip()[:1000] or f"<ohne-id-{hashlib.sha1(roh).hexdigest()}@cnc-one>"
	if frappe.db.exists("Mail Nachricht", {"message_id": mid}):
		return None
	von_name, von = absender(msg.get("From"))
	von_name, von = (von_name or "")[:500], (von or "")[:320]
	betreff = str(msg.get("Subject") or "").strip()[:1000]
	datum = _datum(msg)
	in_reply_to = (msg.get("In-Reply-To") or "").strip()[:1000]
	referenzen = str(msg.get("References") or "").strip()
	zeile = {
		"richtung": "Eingang", "datum": datum, "von_email": von, "von_name": von_name, "an": _adressen(msg.get("To")),
		"cc": _adressen(msg.get("Cc")), "betreff": betreff, "message_id": mid, "in_reply_to": in_reply_to,
		"referenzen": referenzen, "text": _text(msg),
	}

	la = None if nur_rechnung else lieferantenanfrage_zur_mail(betreff, von, _ids(in_reply_to, referenzen))
	if la:
		la.neue_antwort = 1
		la.append("nachrichten", zeile)
		la.save(ignore_permissions=True)
		_dateien_ablegen(msg, la, mid)
		return la

	bestehend = None if nur_rechnung else _verlauf(_ids(in_reply_to, referenzen))
	if bestehend:
		doc = frappe.get_doc("Mail Anfrage", bestehend)
		if doc.status == "Keine Anfrage":
			# Verlauf wurde verworfen: nur merken, dass es die Mail gibt
			doc.append("nachrichten", {**zeile, "text": ""})
			doc.save(ignore_permissions=True)
			return None
		doc.neue_antwort = 1
		doc.letzte_nachricht = datum
		doc.append("nachrichten", zeile)
		doc.save(ignore_permissions=True)
	else:
		s = einstellungen()
		fm = freemail(s)
		pruefung, warnung = absender_pruefung(msg)
		# ein möglicherweise gefälschter Absender wird nie automatisch zugeordnet
		kunde = None if warnung else kunde_zur_adresse(von)
		lieferant = None if warnung else lieferant_zur_adresse(von, fm)
		namen = [n for n, _x in _anhaenge(msg)]
		erechnung = any(_ist_erechnung(n, x) for n, x in _anhaenge(msg) if n.lower().endswith((".pdf", ".xml")))
		doc = frappe.get_doc({
			"doctype": "Mail Anfrage", "status": "Neu", "betreff": betreff, "von_email": von, "von_name": von_name,
			"datum": datum, "letzte_nachricht": datum, "kunde": kunde, "kunde_vorschlag": None if kunde else kunde_vorschlag(von),
			"lieferant": lieferant, "kategorie": "Rechnung" if nur_rechnung else einordnen(s, betreff, namen, kunde, lieferant, erechnung),
			"absender_warnung": 1 if warnung else 0, "absender_pruefung": pruefung,
		})
		doc.append("nachrichten", zeile)
		doc.insert(ignore_permissions=True)

	anhaenge = _dateien_ablegen(msg, doc, mid)
	_eingangsrechnungen(msg, doc, anhaenge, alle_pdf=nur_rechnung)
	if not nur_rechnung:
		_liefertermine_einordnen(doc, mid)
	return doc


def _liefertermine_einordnen(doc, mid):
	"""Liste offener Bestellungen mit Spalten für Liefermenge/Lieferdatum (Terminabfrage des Kunden) → Art „Liefertermine“."""
	if doc.doctype != "Mail Anfrage" or doc.kategorie in ("Rechnung", "Liefertermine"):
		return
	html = frappe.db.get_value("Mail Nachricht", {"message_id": mid, "parent": doc.name}, "html")
	try:
		from cnc_one.api.terminabfrage import erkennen_html

		if erkennen_html(html):
			doc.db_set("kategorie", "Liefertermine", update_modified=False)
	except Exception:
		frappe.log_error(title="CNC One: Terminabfrage erkennen")


def _ist_erechnung(name, daten):
	from cnc_one.logic import eingangsrechnung

	return bool(eingangsrechnung.erkennen(name, daten)[0])


def ist_rechnungs_pdf(daten):
	"""Ein PDF aus dem Rechnungspostfach, das eine Rechnung sein kann: Text mit „Rechnung“, „Invoice“ oder „Gutschrift“
	oder gar kein Text (Scan). Lieferbedingungen, AGB und Ähnliches bleiben nur Anhang der Mail."""
	from cnc_one.logic import rechnungstext

	text = rechnungstext.pdf_text(daten, seiten=2)
	return len(text.strip()) < 40 or bool(re.search(r"rechnung|invoice|gutschrift|credit note", text, re.I))


def _eingangsrechnungen(msg, doc, anhaenge, alle_pdf=False):
	"""E-Rechnungen im Anhang als Eingangsrechnung anlegen (ZUGFeRD-PDF oder XRechnung-XML); eine XML neben einem PDF
	derselben Rechnung zählt einmal. Mit `alle_pdf` (Rechnungspostfach) werden auch PDFs ohne XML angelegt, vorausgefüllt
	aus dem Text. Fehler halten den Abruf nicht auf, sie stehen als Hinweis an der Nachricht."""
	from cnc_one.logic import eingangsrechnung

	urls = {a["name"]: a["url"] for a in anhaenge or [] if not a.get("aus")}
	pdf_urls = [u for n, u in urls.items() if n.lower().endswith(".pdf")]
	benutzt = set()
	hinweise = []
	angelegt = False
	for name, daten in _anhaenge(msg):
		if name not in urls:
			continue
		try:
			fmt, xml = eingangsrechnung.erkennen(name, daten)
			if not fmt:
				continue
			pdf_url = urls[name] if fmt == "ZUGFeRD" else (pdf_urls[0] if len(pdf_urls) == 1 else "")
			r, hinweis = eingangsrechnung.anlegen(fmt, xml, pdf_url=pdf_url, xml_url=urls[name] if fmt == "XRechnung" else "", mail=doc.name, absender=doc.von_email, freemail=freemail(),
				pdf_daten=daten if fmt == "ZUGFeRD" else None)
			if r:
				angelegt = True
				benutzt.add(urls[name])
				if pdf_url:
					benutzt.add(pdf_url)
				hinweise.append(_("Eingangsrechnung {0} angelegt").format(r.name))
			elif hinweis:
				hinweise.append(hinweis)
		except Exception as e:
			frappe.clear_messages()
			hinweise.append(_("{0}: E-Rechnung nicht lesbar ({1})").format(name, frappe.utils.strip_html(str(e))[:150]))
	if alle_pdf:
		for name, daten in _anhaenge(msg):
			if name not in urls or urls[name] in benutzt or not name.lower().endswith(".pdf"):
				continue
			try:
				if not ist_rechnungs_pdf(daten):
					hinweise.append(_("{0}: keine Rechnung erkannt, nur als Anhang abgelegt").format(name))
					continue
				r, hinweis = eingangsrechnung.anlegen("PDF", None, pdf_url=urls[name], mail=doc.name, absender=doc.von_email, freemail=freemail(), pdf_daten=daten)
				if r:
					angelegt = True
					hinweise.append(_("Eingangsrechnung {0} angelegt (PDF)").format(r.name))
				elif hinweis:
					hinweise.append(hinweis)
			except Exception as e:
				frappe.clear_messages()
				hinweise.append(_("{0}: PDF-Rechnung nicht lesbar ({1})").format(name, frappe.utils.strip_html(str(e))[:150]))
	if hinweise:
		z = next(x for x in doc.nachrichten if x.message_id == (msg.get("Message-ID") or "").strip()) if any(x.message_id == (msg.get("Message-ID") or "").strip() for x in doc.nachrichten) else None
		if z:
			z.db_set("hinweis", "\n".join(x for x in [(z.hinweis or ""), *hinweise] if x), update_modified=False)
	if angelegt and doc.kategorie != "Rechnung" and doc.status == "Neu" and len(doc.nachrichten) == 1:
		doc.db_set("kategorie", "Rechnung", update_modified=False)


LA_NUMMER = re.compile(r"\bLA-\d{4}-\d{3,}(?:-\d{1,2})?\b", re.I)  # mit Fassung: LA-2026-0001-1


def lieferantenanfrage_zur_mail(betreff, von, ids):
	"""Lieferantenanfrage, zu der eine eingehende Mail gehört (oder None): Antwort auf unsere Anfrage-Mail (Message-ID im
	Verlauf) oder Anfragenummer LA-… im Betreff. Gingen mehrere Anfragen zusammen raus (Vorgang), entscheidet der Absender:
	gleiche Adresse wie beim Lieferanten, sonst gleiche Domain; passt keiner, die erste Anfrage des Vorgangs."""
	namen = []
	if ids:
		namen = frappe.get_all("Mail Nachricht", filters={"message_id": ["in", ids], "parenttype": "Lieferantenanfrage"}, pluck="parent")
	if not namen:
		nummern = [n.upper() for n in LA_NUMMER.findall(betreff or "")]
		if not nummern:
			return None
		namen = frappe.get_all("Lieferantenanfrage", filters={"vorgang": ["in", nummern]}, pluck="name") or frappe.get_all("Lieferantenanfrage", filters={"name": ["in", nummern]}, pluck="name")
	if not namen:
		return None
	vorgaenge = {frappe.db.get_value("Lieferantenanfrage", n, "vorgang") or n for n in namen}
	kandidaten = frappe.get_all("Lieferantenanfrage", filters={"vorgang": ["in", list(vorgaenge)]}, fields=["name", "lieferant"], order_by="name asc") or [frappe._dict(name=n, lieferant=frappe.db.get_value("Lieferantenanfrage", n, "lieferant")) for n in sorted(set(namen))]
	von = (von or "").lower()
	domain = von.rsplit("@", 1)[-1] if "@" in von else ""
	alle = lieferanten_adressen()
	adressen = {k.name: alle.get(k.lieferant, set()) for k in kandidaten}
	treffer = next((k.name for k in kandidaten if von and von in adressen[k.name]), None)
	if not treffer and domain and domain not in FREEMAIL:
		treffer = next((k.name for k in kandidaten if any(x.endswith("@" + domain) for x in adressen[k.name])), None)
	return frappe.get_doc("Lieferantenanfrage", treffer or kandidaten[0].name)


def anhang_ablegen(doc, name, inhalt, anhaenge, hinweise, gesehen, endungen, erlaubt, nur_inhalt=False, herkunft=None):
	"""Einen schon geprüften Anhang am Beleg ablegen, Archive dazu ausgepackt; ergänzt `anhaenge`, `hinweise` und
	`gesehen` (Prüfwert → Name). `nur_inhalt`: nur Zeichnungen und Modelle aus dem Archiv, das Archiv selbst nicht.
	`herkunft` ({ aus, ordner }): die Datei stammt aus einem Archiv, das schon da ist, und wurde einzeln freigegeben."""
	# Das Archiv bleibt als Original erhalten, seine Zeichnungen und Modelle kommen als eigene Anhänge dazu (mit Herkunft)
	einzeln = bool(herkunft)
	dateien = [] if nur_inhalt else [(name, inhalt, herkunft or {})]
	if _endung(name) in ARCHIVE and not einzeln:
		ausgepackt, h = zip_auspacken(name, inhalt)
		hinweise += h
		dateien += [(n, x, {"aus": name, "ordner": o}) for n, o, x in ausgepackt]
	namen = [n.lower() for n, _x, _h in dateien]
	for dateiname, daten, herkunft in dateien:
		if herkunft.get("aus") and not einzeln:
			grund = gesperrt(dateiname, daten, endungen, erlaubt)
			if grund:
				hinweise.append(_("{0}: {1} nicht übernommen: {2} (zum Schutz vor Schadsoftware)").format(herkunft["aus"], dateiname, grund))
				continue
		pruefwert = hashlib.sha256(daten).hexdigest()
		if pruefwert in gesehen:
			hinweise.append(_("{0} ist doppelt (gleicher Inhalt wie {1}), nur einmal übernommen").format(
				f"{herkunft['aus']}: {dateiname}" if herkunft.get("aus") else dateiname, gesehen[pruefwert]))
			continue
		gesehen[pruefwert] = f"{herkunft['aus']}: {dateiname}" if herkunft.get("aus") else dateiname
		# Originalname; nur bei gleichen Namen aus verschiedenen Ordnern mit dem Ordner davor ("4711-A Zeichnung.pdf"),
		# sonst hängt Frappe eine Zeichenfolge an
		ordner = herkunft.get("ordner") or ""
		ablage = f"{ordner} {dateiname}" if ordner and namen.count(dateiname.lower()) > 1 else dateiname
		try:
			f = frappe.get_doc({"doctype": "File", "file_name": ablage, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "is_private": 1, "content": daten})
			f.insert(ignore_permissions=True)
			anhaenge.append({"name": dateiname, "url": f.file_url, "groesse": len(daten), **herkunft})
		except Exception as e:  # zu groß, beschädigtes PDF usw.: die Anfrage kommt trotzdem
			frappe.clear_messages()
			hinweise.append(_("{0} nicht übernommen: {1}").format(dateiname, frappe.utils.strip_html(str(e))[:200]))
			continue
		# Gescannte TIF-Zeichnung: ein PDF daneben (außer es kam schon eines mit gleichem Namen mit)
		if ist_tif(dateiname) and dateiname.rsplit(".", 1)[0].lower() + ".pdf" not in namen:
			try:
				anhaenge.append(tif_als_pdf_ablegen(doc, dateiname, daten, herkunft, ablage))
			except Exception as e:
				frappe.clear_messages()
				hinweise.append(_("{0}: als PDF nicht lesbar ({1})").format(dateiname, frappe.utils.strip_html(str(e))[:150]))


def _dateien_ablegen(msg, doc, mid):
	"""Anhänge (ZIPs ausgepackt), eingebettete Bilder und das bereinigte HTML einer eingegangenen Mail am Beleg ablegen
	(Mail Anfrage oder Lieferantenanfrage); vermerkt an der Nachricht `mid`."""
	anhaenge, hinweise = [], []
	endungen = gesperrte_endungen()
	erlaubt = erlaubte_endungen()
	# Gleicher Inhalt kommt nur einmal (z. B. zwei ZIPs mit denselben Dateien): sonst entstehen doppelte Bauteile
	gesehen = {}
	for name, inhalt in _anhaenge(msg):
		grund = gesperrt(name, inhalt, endungen, erlaubt)
		if grund:
			hinweise.append(_("{0} nicht übernommen: {1} (zum Schutz vor Schadsoftware, bleibt nur im Postfach)").format(name, grund))
			continue
		anhang_ablegen(doc, name, inhalt, anhaenge, hinweise, gesehen, endungen, erlaubt)
	roh = _roh_html(msg)
	bilder = {}
	if roh:
		for cid, name, inhalt in _inline_bilder(msg):
			if f"cid:{cid}" not in roh or _endung(name) not in ("png", "jpg", "jpeg", "gif", "webp", "bmp") or not _passt(_endung(name), inhalt):
				continue
			try:
				f = frappe.get_doc({"doctype": "File", "file_name": name, "attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "is_private": 1, "content": inhalt})
				bilder[cid] = f.insert(ignore_permissions=True).file_url
			except Exception:
				frappe.clear_messages()
	html = html_bereinigen(roh, bilder) if roh else ""
	if anhaenge or hinweise or html:
		z = next(x for x in doc.nachrichten if x.message_id == mid)
		z.db_set({"anhaenge": json.dumps(anhaenge, ensure_ascii=False), "hinweis": "\n".join(hinweise), "html": html}, update_modified=False)
	return anhaenge
