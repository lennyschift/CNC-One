"""Prüfpläne und Prüfläufe: Toleranzen nach ISO 2768-1 und ISO 286, Grenzen, i.O./n.i.O.

Dieselbe Rechnung steht in der Oberfläche (frontend/src/lib/pruefplan/toleranz.ts) für die Live-Anzeige; maßgeblich für
Bericht und Abschluss ist diese hier. Beide lesen die Normwerte aus normtabellen.json und laufen gegen dieselben
Testfälle (pruefplan_faelle.json), damit sie nie auseinanderlaufen.

Ein Merkmal ist ein dict wie in der Oberfläche: art, nenn (Zahl), toleranz (symmetrisch | asymmetrisch | allgemein |
passung | keine), oben/unten (mm, beim symmetrischen nur oben), passung (z. B. H7), schenkel (Winkel: kürzerer Schenkel
in mm), pruefung (messen | lehre).

Verglichen wird in Millionstel Millimetern als ganze Zahlen: 12,2 + 0,1 ergibt in Gleitkomma 12,299999…, ein Ist-Maß von
genau 12,3 läge sonst knapp außerhalb.
"""

import json
import math
import os
import re

with open(os.path.join(os.path.dirname(__file__), "normtabellen.json"), encoding="utf-8") as _f:
	NORM = json.load(_f)

ARTEN = ("Länge", "Durchmesser", "Radius", "Fase", "Winkel", "Gewinde", "Rauheit", "Form/Lage", "Sonstiges")
TOLERANZARTEN = ("symmetrisch", "asymmetrisch", "allgemein", "passung", "keine")
PRUEFUNGEN = ("messen", "lehre")
KLASSEN = ("f", "m", "c", "v")
KLASSE_TEXT = {"f": "fein", "m": "mittel", "c": "grob", "v": "sehr grob"}
# welche Tabelle der ISO 2768-1 für die Allgemeintoleranz gilt
ALLG_TABELLE = {"Länge": "laenge", "Durchmesser": "laenge", "Sonstiges": "laenge", "Radius": "radius_fase", "Fase": "radius_fase", "Winkel": "winkel"}

_PASSUNG = re.compile(r"^([A-Z]{1,2}|[a-z]{1,2})(\d{1,2})$")
_ZAHL = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")


def _bereich(bis, groesse, ab=0.0):
	"""Index des Größenbereichs (über … bis einschließlich) oder None außerhalb. `None` in bis = nach oben offen."""
	if groesse is None or groesse < ab or groesse <= 0 and ab <= 0:
		return None
	for i, grenze in enumerate(bis):
		if grenze is None or groesse <= grenze:
			return i
	return None


# ----------------------------------------------------------------- ISO 286
def _it(grad, i):
	werte = NORM["iso286"]["it"].get(str(grad))
	return werte[i] if werte else None


def _welle_grund(buchstabe, groesse, grad):
	"""Grundabmaß einer Welle in µm und ob es das obere (es) oder untere (ei) ist."""
	t = NORM["iso286"]["welle"].get(buchstabe)
	if not t:
		return None, None
	i = _bereich(t.get("bis") or NORM["iso286"]["bis"], groesse)
	if i is None:
		return None, None
	wert = t["werte"][i]
	nur = t.get("nur_it")
	if nur and not (nur[0] <= grad <= nur[1]):
		wert = 0
	return wert, t["abmass"]


def passung_um(groesse, code):
	"""(oben, unten) in µm für eine Passung wie H7, js6, K7 oder None, wenn Klasse oder Größe nicht in der Tabelle sind."""
	m = _PASSUNG.match((code or "").strip())
	if not m or groesse is None:
		return None
	buchstabe, grad = m.group(1), int(m.group(2))
	groesse = abs(float(groesse))
	i = _bereich(NORM["iso286"]["bis"], groesse)
	it = _it(grad, i) if i is not None else None
	if it is None:
		return None
	if buchstabe in ("js", "JS"):
		return it / 2, -it / 2
	if buchstabe.islower():
		grund, art = _welle_grund(buchstabe, groesse, grad)
		if grund is None:
			return None
		return (grund, grund - it) if art == "oben" else (grund + it, grund)
	# Bohrungen
	if buchstabe in NORM["iso286"]["bohrung_gespiegelt"]:
		grund, art = _welle_grund(buchstabe.lower(), groesse, grad)
		if grund is None or art != "oben":
			return None
		unten = -grund
		return unten + it, unten
	delta_bis = NORM["iso286"]["bohrung_delta"].get(buchstabe)
	if delta_bis is None:
		return None
	klein = buchstabe.lower()
	if klein == "k":
		grund = NORM["iso286"]["welle"]["k"]["werte"][i]  # bei K gilt der Wert der k-Welle für IT4 bis IT7
	else:
		grund, art = _welle_grund(klein, groesse, grad)
		if grund is None or art != "unten":
			return None
	if grad <= delta_bis:
		vorher = _it(grad - 1, i)
		if vorher is None:
			return None
		delta = 0 if i == 0 else it - vorher  # bis 3 mm ist Delta 0
		oben = -grund + delta
	elif buchstabe in ("P", "R", "S"):
		oben = -grund
	else:
		return None
	return oben, oben - it


def passung_mm(groesse, code):
	um = passung_um(groesse, code)
	return (um[0] / 1000, um[1] / 1000) if um else None


# ----------------------------------------------------------------- ISO 2768-1
def allgemein(nenn, klasse, art="Länge", schenkel=None):
	"""Allgemeintoleranz ± (mm, beim Winkel Grad) oder None (Merkmal ohne Allgemeintoleranz, außerhalb der Tabelle,
	Klasse ohne Wert oder beim Winkel ohne Schenkellänge)."""
	tabelle = ALLG_TABELLE.get(art or "Länge")
	if not tabelle or klasse not in KLASSEN or nenn is None:
		return None
	t = NORM["iso2768"][tabelle]
	if tabelle == "winkel":
		i = _bereich(t["bis"], abs(float(schenkel))) if schenkel else None
		wert = t[klasse][i] if i is not None else None
		return wert / 60 if wert is not None else None
	i = _bereich(t["bis"], abs(float(nenn)), t.get("ab", 0))
	wert = t[klasse][i] if i is not None else None
	return wert / 1000 if wert is not None else None


# ----------------------------------------------------------------- Grenzen und Ergebnis
def _f(v):
	try:
		v = float(v)
	except (TypeError, ValueError):
		return None
	return v if math.isfinite(v) else None


def grenzen(m, klasse):
	"""(min, max) eines Merkmals oder None, wenn es keine Grenzen gibt (Lehre, keine Toleranz, unvollständig)."""
	nenn = _f(m.get("nenn"))
	if nenn is None or m.get("pruefung") == "lehre":
		return None
	art = m.get("toleranz") or "keine"
	if art == "symmetrisch":
		t = _f(m.get("oben"))
		return None if t is None else (nenn - abs(t), nenn + abs(t))
	if art == "asymmetrisch":
		o, u = _f(m.get("oben")), _f(m.get("unten"))
		if o is None and u is None:
			return None
		o, u = o or 0.0, u or 0.0
		return nenn + min(o, u), nenn + max(o, u)
	if art == "passung":
		p = passung_mm(nenn, m.get("passung"))
		return None if not p else (nenn + p[1], nenn + p[0])
	if art == "allgemein":
		t = allgemein(nenn, klasse, m.get("art"), _f(m.get("schenkel")))
		return None if t is None else (nenn - t, nenn + t)
	return None


def _q(v):
	"""Millionstel als ganze Zahl (gleich gerundet wie Math.round in der Oberfläche)."""
	return math.floor(v * 1_000_000 + 0.5)


def status(m, klasse, wert=None, gut=None):
	"""'ok' | 'nok' | 'offen' für einen Wert (beim Lehrenmerkmal: gut = 'i.O.' | 'n.i.O.')."""
	if m.get("pruefung") == "lehre":
		return {"i.O.": "ok", "n.i.O.": "nok"}.get(gut or "", "offen")
	w = _f(wert)
	g = grenzen(m, klasse)
	if w is None or g is None:
		return "offen"
	return "ok" if _q(g[0]) <= _q(w) <= _q(g[1]) else "nok"


def gesamt(liste):
	"""Schlechtester Stand: n.i.O. vor offen vor i.O.; leer = offen."""
	if "nok" in liste:
		return "nok"
	return "ok" if liste and all(s == "ok" for s in liste) else "offen"


# ----------------------------------------------------------------- Zahlen und Texte
def zahl(text):
	"""Strenge Zahl aus Eingabe ('12,3', '-0.05'); alles andere (auch '80.04.1', '1.234,5') ist None."""
	if isinstance(text, (int, float)) and not isinstance(text, bool):
		return float(text) if math.isfinite(text) else None
	s = str(text or "").strip().replace(" ", "")
	if not _ZAHL.match(s):
		return None
	return float(s.replace(",", "."))


def de(v, stellen=4):
	"""Zahl mit Komma, ohne überflüssige Nullen (0,021; 12; -0,1)."""
	if v is None:
		return ""
	s = f"{float(v):.{stellen}f}".rstrip("0").rstrip(".")
	if s in ("-0", ""):
		s = "0"
	return s.replace(".", ",")


def _vz(v):
	return "0" if v == 0 else ("+" if v > 0 else "") + de(v)


def toleranz_text(m, klasse):
	"""Toleranz für Tabelle und Bericht, z. B. '± 0,1', '+0,021 / 0', 'H7 (+0,021 / 0)', '± 0,2 (ISO 2768-m)', 'Lehre'."""
	if m.get("pruefung") == "lehre":
		return "Lehre (gut/Ausschuss)"
	art = m.get("toleranz") or "keine"
	nenn = _f(m.get("nenn"))
	einheit = "°" if m.get("art") == "Winkel" else ""
	if art == "symmetrisch":
		t = _f(m.get("oben"))
		return f"± {de(abs(t))}{einheit}" if t is not None else "±"
	if art == "asymmetrisch":
		return f"{_vz(_f(m.get('oben')) or 0)} / {_vz(_f(m.get('unten')) or 0)}"
	if art == "passung":
		p = passung_mm(nenn, m.get("passung")) if nenn is not None else None
		code = m.get("passung") or "?"
		return f"{code} ({_vz(p[0])} / {_vz(p[1])})" if p else f"{code} (nicht in der Tabelle)"
	if art == "allgemein":
		t = allgemein(nenn, klasse, m.get("art"), _f(m.get("schenkel"))) if nenn is not None else None
		if t is None:
			return f"ISO 2768-{klasse} (keine Angabe)"
		if m.get("art") == "Winkel":
			minuten = round(t * 60)
			return f"± {minuten // 60}°{minuten % 60:02d}' (ISO 2768-{klasse})"
		return f"± {de(t)} (ISO 2768-{klasse})"
	return "—"


def grenzen_text(m, klasse):
	g = grenzen(m, klasse)
	return f"{de(g[0])} … {de(g[1])}" if g else ""


STATUS_TEXT = {"ok": "i.O.", "nok": "n.i.O.", "offen": "offen"}
