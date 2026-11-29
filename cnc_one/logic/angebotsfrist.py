"""Angebotsfrist aus dem Text einer Anfrage-Mail: bis wann der Kunde das Angebot haben möchte.

Gesucht werden Datumsangaben (05.12.2026, 5.12., 5. Dezember 2026, 2026-12-05, KW 49) im selben Satz hinter einem
Stichwort wie „Angebot“, „Abgabe“, „Rückmeldung“, „Frist“, „quotation“ oder „deadline“. Steht zwischen Stichwort und
Datum ein Hinweis auf die Lieferung („Liefertermin“, „delivery“), zählt das Datum nicht. Ergebnis ist das früheste
passende Datum ab dem Eingang der Mail, sonst None. Reine Funktionen, ohne Frappe."""

import re
from datetime import date, datetime, timedelta

STICHWORTE = (
	"angebot", "abgabe", "abgeben", "rückmeldung", "rueckmeldung", "rückantwort", "antwort", "preis", "frist", "spätestens",
	"spaetestens", "kalkulation", "quote", "quotation", "offer", "deadline", "submit", "submission", "reply", "response", "rfq",
)
LIEFERUNG = ("liefer", "delivery", "versand", "anlieferung", "wareneingang", "fertigstellung", "bedarf")

MONATE = {
	"jan": 1, "januar": 1, "january": 1, "feb": 2, "februar": 2, "february": 2, "mär": 3, "märz": 3, "maerz": 3, "mar": 3, "march": 3,
	"apr": 4, "april": 4, "mai": 5, "may": 5, "jun": 6, "juni": 6, "june": 6, "jul": 7, "juli": 7, "july": 7, "aug": 8, "august": 8,
	"sep": 9, "sept": 9, "september": 9, "okt": 10, "oktober": 10, "oct": 10, "october": 10, "nov": 11, "november": 11,
	"dez": 12, "dezember": 12, "dec": 12, "december": 12,
}
_MONAT = "|".join(sorted(MONATE, key=len, reverse=True))

MUSTER = [
	("iso", re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")),
	("punkt", re.compile(r"(?<![\d.])(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}|\d{2})(?!\d))?")),
	("monat", re.compile(r"(?<!\d)(\d{1,2})\.?\s+(" + _MONAT + r")\.?(?:\s+(\d{4}))?\b", re.I)),
	("kw", re.compile(r"\b(?:KW|Kalenderwoche|CW|week)\s?(\d{1,2})(?:\s?[/.-]\s?(\d{4}|\d{2}))?\b", re.I)),
]


def _jahr(j, bezug):
	if not j:
		return None
	j = int(j)
	return j + 2000 if j < 100 else j


def _datum(art, m, bezug):
	try:
		if art == "iso":
			return date(int(m.group(1)), int(m.group(2)), int(m.group(3))), True
		if art == "punkt":
			j = _jahr(m.group(3), bezug)
			return date(j or bezug.year, int(m.group(2)), int(m.group(1))), bool(j)
		if art == "monat":
			j = _jahr(m.group(3), bezug)
			return date(j or bezug.year, MONATE[m.group(2).lower()], int(m.group(1))), bool(j)
		if art == "kw":
			woche = int(m.group(1))
			j = _jahr(m.group(2), bezug)
			freitag = date.fromisocalendar(j or bezug.year, woche, 5)
			return freitag, bool(j)
	except (ValueError, KeyError):
		return None, False
	return None, False


def _satzanfang(text, pos):
	"""Beginn des Satzes bzw. der Zeile vor `pos` (höchstens 160 Zeichen zurück)."""
	start = max(0, pos - 160)
	stueck = text[start:pos]
	grenzen = [m.end() for m in re.finditer(r"[\n!?]|[.;:](?=\s+[A-ZÄÖÜ])", stueck)]
	return start + (grenzen[-1] if grenzen else 0)


def _passt(davor):
	"""Steht im Satz vor dem Datum ein Stichwort, und danach kein Hinweis auf die Lieferung?"""
	klein = davor.lower()
	stich = max((klein.rfind(s) for s in STICHWORTE), default=-1)
	if stich < 0:
		return False
	liefer = max((klein.rfind(s) for s in LIEFERUNG), default=-1)
	return liefer < stich


def erkennen(text, eingang=None):
	"""Frühestes passendes Datum (date) ab dem Eingang der Mail, sonst None."""
	if not text:
		return None
	bezug = eingang.date() if isinstance(eingang, datetime) else (eingang or date.today())
	if isinstance(bezug, str):
		bezug = date.fromisoformat(bezug[:10])
	kandidaten = []
	belegt = []
	for art, muster in MUSTER:
		for m in muster.finditer(text):
			if any(a <= m.start() < b for a, b in belegt):
				continue
			d, mit_jahr = _datum(art, m, bezug)
			if not d:
				continue
			if not mit_jahr and d < bezug - timedelta(days=30):
				d = d.replace(year=d.year + 1)
			belegt.append((m.start(), m.end()))
			if d < bezug or d > bezug + timedelta(days=366):
				continue
			if _passt(text[_satzanfang(text, m.start()):m.start()]):
				kandidaten.append(d)
	return min(kandidaten) if kandidaten else None
