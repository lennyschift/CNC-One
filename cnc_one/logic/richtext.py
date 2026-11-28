"""Formatierte Texte in Belegen (Einleitung, Bemerkung, Hinweis je Position): fett, kursiv, unterstrichen, Schriftgröße
und Farbe. Geschrieben wird direkt in der Vorschau des Belegs (contenteditable); gespeichert wird bereinigtes HTML mit
wenigen erlaubten Tags und Stilangaben. Alte Texte ohne HTML gelten als reiner Text (Zeilenumbrüche bleiben).

Die Vorschau zum Bearbeiten ist dieselbe Vorlage wie das PDF, mit `bearbeiten=True`: die bearbeitbaren Stellen tragen
`data-feld`, und `fuer_browser` macht die Datei-Adressen (Schrift, Bauteilbilder) für den Browser lesbar.
"""

import html as _html
import re

from markupsafe import Markup

TAGS = {"b", "strong", "i", "em", "u", "s", "br", "p", "div", "span", "ul", "ol", "li"}
WEG_MIT_INHALT = {"script", "style", "iframe", "object", "embed", "template", "head", "title", "meta", "link", "svg", "math"}
# Stilangaben und was als Wert erlaubt ist
_FARBE = r"#[0-9a-fA-F]{3,8}|rgba?\(\s*[\d.]+%?\s*,\s*[\d.]+%?\s*,\s*[\d.]+%?\s*(?:,\s*[\d.]+\s*)?\)|[a-zA-Z]{3,20}"
STILE = {
	"color": re.compile(rf"^(?:{_FARBE})$"),
	"font-size": re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})?(?:pt|px|em|rem|%)|x{0,3}-?(?:small|large)|medium|smaller|larger)$"),
	"font-weight": re.compile(r"^(?:bold|bolder|normal|[1-9]00)$"),
	"font-style": re.compile(r"^(?:italic|normal)$"),
	"text-decoration": re.compile(r"^(?:underline|line-through|none)$"),
	"text-decoration-line": re.compile(r"^(?:underline|line-through|none)$"),
	"text-align": re.compile(r"^(?:left|right|center|justify)$"),
}
# <font size="1..7"> (execCommand) in Punkt
FONT_GROESSE = {"1": "7pt", "2": "8pt", "3": "8.6pt", "4": "10pt", "5": "12pt", "6": "14pt", "7": "18pt"}
_TAG = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
MAX_LAENGE = 20000


_ENTITAET = re.compile(r"&(?:#\d{1,6}|#x[0-9a-fA-F]{1,6}|[a-zA-Z]{2,8});")


def ist_html(text):
	"""Aus dem Editor (Tags oder &nbsp; o. Ä.) oder reiner Text von früher?"""
	return bool(text and (_TAG.search(text) or _ENTITAET.search(text)))


def _stil(wert):
	out = []
	for teil in (wert or "").split(";"):
		if ":" not in teil:
			continue
		k, v = (x.strip() for x in teil.split(":", 1))
		k = k.lower()
		v = re.sub(r"\s*!important$", "", v, flags=re.I)
		if k in STILE and STILE[k].match(v):
			out.append(f"{k}: {v}")
	return "; ".join(out)


def bereinigen(text):
	"""HTML aus dem Editor auf die erlaubten Tags und Stile beschränken. Reiner Text wird zu HTML (Zeilenumbrüche als <br>).
	Leer (nur Leerzeichen, <br>) ergibt ""."""
	if not text or not str(text).strip():
		return ""
	text = str(text)
	if not ist_html(text):
		return _html.escape(text.strip()).replace("\n", "<br>")
	from lxml import etree
	from lxml import html as lh

	try:
		wurzel = lh.fragment_fromstring(text, create_parent="div")
	except (etree.ParserError, ValueError):
		return _html.escape(re.sub(r"<[^>]*>", "", text)).strip()
	for e in list(wurzel.iterdescendants()):
		if not isinstance(e.tag, str):  # Kommentare, Verarbeitungsanweisungen
			e.drop_tree() if e.getparent() is not None else None
			continue
		tag = e.tag.lower()
		if tag in WEG_MIT_INHALT:
			e.drop_tree()
			continue
		stil = _stil(e.get("style"))
		if tag == "font":  # <font color size> aus execCommand als <span style>
			teile = [stil] if stil else []
			if e.get("color") and STILE["color"].match(e.get("color").strip()):
				teile.append(f"color: {e.get('color').strip()}")
			if e.get("size") in FONT_GROESSE:
				teile.append(f"font-size: {FONT_GROESSE[e.get('size')]}")
			stil = "; ".join(teile)
			e.tag = tag = "span"
		if tag not in TAGS:
			e.drop_tag()
			continue
		for a in list(e.attrib):
			del e.attrib[a]
		if stil and tag != "br":
			e.set("style", stil)
	inhalt = (_html.escape(wurzel.text) if wurzel.text else "") + "".join(lh.tostring(c, encoding="unicode") for c in wurzel)
	inhalt = inhalt.replace("\n", "").strip()
	# nichts Sichtbares (nur <br>, leere Tags, &nbsp;) gilt als leer
	if not re.sub(r"<[^>]*>|&nbsp;|\s| ", "", inhalt):
		return ""
	return inhalt[:MAX_LAENGE]


def als_html(text):
	"""Für die Vorlage: formatierter Text als Markup (bereinigt), reiner Text mit Zeilenumbrüchen."""
	return Markup(bereinigen(text))


def klartext(text):
	"""Ohne Formatierung, Zeilen erhalten (für E-Rechnung, Listen, Mails)."""
	if not text:
		return ""
	if not ist_html(text):
		return str(text).strip()
	t = re.sub(r"<\s*br\s*/?>", "\n", str(text), flags=re.I)
	t = re.sub(r"</\s*(p|div|li)\s*>", "\n", t, flags=re.I)
	t = _html.unescape(re.sub(r"<[^>]*>", "", t)).replace(" ", " ")
	return re.sub(r"\n{3,}", "\n\n", "\n".join(z.rstrip() for z in t.split("\n"))).strip()


def vorlagen_kontext(bearbeiten=False):
	"""`rt` (formatierter Text), `feld(name, platzhalter)` (Markierung der bearbeitbaren Stelle) und `bearbeiten` für die Vorlagen."""
	def feld(name, platzhalter=""):
		if not bearbeiten:
			return ""
		return Markup(f' data-feld="{_html.escape(name)}" data-platzhalter="{_html.escape(platzhalter)}"')

	return {"rt": als_html, "feld": feld, "bearbeiten": bool(bearbeiten)}


# Ansicht im Browser: Seite als Blatt, Fuß unten, bearbeitbare Stellen sichtbar
BILDSCHIRM_CSS = """
html { background: transparent; }
body { width: 210mm; min-height: 297mm; margin: 0; padding: 15mm 15mm 10mm; background: #fff; display: flex; flex-direction: column; position: relative; overflow-wrap: anywhere; }
body > * { flex: none; }
.fuss { position: static !important; order: 99; margin-top: auto; padding-top: 10mm; }
body:has(.unterschrift) .fuss { margin-top: 0; }
.unterschrift { position: static !important; order: 98; margin-top: auto !important; padding-top: 14mm; }
.unterschrift-platz { display: none; }
.seitenzahl { display: none; }
.stempel { position: absolute !important; pointer-events: none; user-select: none; }
[data-feld] { border-radius: 2px; outline: 1px dashed #d6d6d6; outline-offset: 1.5mm; cursor: text; min-height: 1.3em; transition: background .15s, outline-color .15s; }
[data-feld]:hover { outline-color: #b0b0b0; background: #fcfcfa; }
[data-feld]:focus { outline: 1.5px solid #d4242a; background: #fffdf8; }
[data-feld]:empty::before { content: attr(data-platzhalter); color: #a3a3a3; font-style: italic; font-weight: normal; }
"""


def fuer_browser(html):
	"""Das HTML der Vorlage im Browser zeigen: Datei-Adressen (Schrift, Bauteilbilder, Briefkopf) werden zu Web-Adressen
	dieser Site, dazu die Bildschirm-Ansicht (A4-Blatt, Fuß unten)."""
	html = re.sub(r"file://[^\"')\s]*?/private/files/", "/private/files/", html)
	html = re.sub(r"file://[^\"')\s]*?/public/files/", "/files/", html)
	html = re.sub(r"file://[^\"')\s]*?/css/fonts/inter/", "/assets/frappe/css/fonts/inter/", html)
	css = f"<style>{BILDSCHIRM_CSS}</style>"
	return html.replace("</head>", css + "</head>", 1) if "</head>" in html else css + html
