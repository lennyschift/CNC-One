"""Werkzeuge aus CNC-Programmen lesen (reine Funktionen, ohne Datenbank).

Grundsatz: Lieber „nicht sicher gelesen“ sagen als eine Liste zeigen, in der ein Werkzeug fehlt. Was sich nicht eindeutig
lesen lässt (Werkzeug über eine Variable, Unterprogramm, das hier nicht vorliegt), steht als Hinweis dabei.

Gelesen werden die echten Aufrufe im Programm, nicht die Werkzeugliste im Kopf. Die liefert nur die Beschreibungen.
`LESER` hochzählen, wenn sich die Regeln ändern: gespeicherte Ergebnisse älterer Fassungen werden dann neu gelesen.
"""

import re

LESER = 1

HEIDENHAIN, FANUC, SIEMENS, ISO = "Heidenhain", "Fanuc", "Siemens", "ISO"
STEUERUNGEN = (HEIDENHAIN, FANUC, SIEMENS, "Andere")

# Aufrufe, in denen T ein Übergabewert ist und kein Werkzeug: Makros und der Schwenkzyklus G361 der NTX (G361B0.D0.T3)
_T_IST_WERT = re.compile(r"G0*(?:65|66(?:\.1)?|361)(?![\d.])")
# Unterprogramme 8000 bis 9999 sind Makros des Maschinenherstellers und liegen auf der Maschine
_HERSTELLER = range(8000, 10000)


def text_aus(daten):
	for kodierung in ("utf-8-sig", "cp1252"):
		try:
			return daten.decode(kodierung)
		except UnicodeDecodeError:
			continue
	return daten.decode("latin-1")


def dialekt(text, endung=""):
	"""Für welche Steuerung ist das Programm geschrieben? '' = nicht zu erkennen."""
	if re.search(r"^\s*\d*\s*BEGIN PGM\b", text, re.I | re.M):
		return HEIDENHAIN
	if re.search(r"^%\S+\s+G7[01]\b.*\*\s*$", text, re.I | re.M):
		return "Heidenhain DIN/ISO"
	if endung in ("mpf", "spf") or re.search(r'^%_N_|\bT\s*=\s*"|\bMSG\s*\(\s*"', text, re.I | re.M):
		return SIEMENS
	if re.search(r"^\s*\d*\s*TOOL CALL\b", text, re.I | re.M):
		return HEIDENHAIN
	kopf = "\n".join([z for z in text.splitlines() if z.strip()][:20])
	if re.search(r"^\s*(?:O\d{1,8}(?!\d)|<[^>]+>)", kopf, re.M):
		return FANUC
	return ISO if re.search(r"(?<![A-Z])[GM]\d{1,3}(?!\d)", _ohne_klammern(text)) else ""


def lesen(daten, endung=""):
	"""{ dialekt, gelesen, werkzeuge: [{ key, nr, name, text, schneiden: [{ nr, text }] }], heisst, ruft, hinweise }

	`gelesen` False: für diese Steuerung gibt es noch keinen Leser, die Werkzeugliste ist dann unbekannt, nicht leer."""
	text = text_aus(daten)
	d = dialekt(text, endung)
	out = {"leser": LESER, "dialekt": d, "gelesen": False, "werkzeuge": [], "heisst": [], "ruft": [], "hinweise": []}
	if d == HEIDENHAIN:
		_heidenhain(text, out)
	elif d in (FANUC, ISO):
		_fanuc(text, out)
		if d == ISO:
			out["hinweise"].append("Steuerung nicht eindeutig erkannt, Werkzeuge bitte prüfen.")
	elif d:
		out["hinweise"].append(f"Programme für {d} werden noch nicht ausgelesen.")
	else:
		out["hinweise"].append("Steuerung nicht erkannt, Werkzeuge wurden nicht ausgelesen.")
	return out


def _werkzeug(liste, nr, name=""):
	key = f"n:{name.lower()}" if name else f"t:{nr}"
	for w in liste:
		if w["key"] == key:
			return w
	w = {"key": key, "nr": nr, "name": name, "text": "", "schneiden": []}
	liste.append(w)
	return w


def _merken(liste, wert):
	if wert and wert not in liste:
		liste.append(wert)


def _stamm(name):
	"""Dateiname ohne Ordner und Endung, klein: TNC:\\nc\\UP1.H -> up1"""
	n = re.split(r"[\\/:]", (name or "").strip().strip('"'))[-1]
	return re.sub(r"\.[^.]*$", "", n).strip().lower()


# „T5021 H1 = 21.BOHREN, D21,8“ (Kopf der NTX-Programme), „T5 D=10. CR=0. - SCHAFTFRAESER“ (üblicher Fusion-Kopf)
_BESCHREIBUNG = re.compile(r"^\s*T\s*0*(\d+(?:\.\d+)?)\s*(?:H\s*0*(\d+)\s*)?(?:[=:\-]\s*|(?=D\s*=))(.+?)\s*$", re.I)


def _beschreibungen(kommentare):
	"""{ nr: { h oder '': text } }, die erste Nennung gilt."""
	out = {}
	for k in kommentare:
		m = _BESCHREIBUNG.match(k)
		if m:
			out.setdefault(m[1], {}).setdefault(m[2] or "", re.sub(r"\s+", " ", m[3]).strip(" ,"))
	return out


# ----------------------------------------------------------------- Heidenhain Klartext
def _kommentar_trennen(zeile):
	"""(Satz, Kommentar): „;“ trennt, aber nicht innerhalb von Anführungszeichen."""
	offen = False
	for i, c in enumerate(zeile):
		if c == '"':
			offen = not offen
		elif c == ";" and not offen:
			return zeile[:i], zeile[i + 1 :]
	return zeile, ""


_RUF_HH = re.compile(r"\b(?:CALL PGM|SEL PGM|CYCL DEF 12\.1 PGM)\s+(.+?)\s*$", re.I)


def _heidenhain(text, out):
	out["gelesen"] = True
	kommentare = []
	for zeile in text.splitlines():
		satz, kommentar = _kommentar_trennen(zeile)
		if kommentar:
			kommentare.append(kommentar)
		gross = satz.upper()
		if "TOOL CALL" in gross:
			m = re.match(r"^\s*/?\s*\d*\s*/?\s*TOOL CALL\b\s*(.*)$", satz, re.I)
			if m:
				_tool_call(m[1], kommentar, out)
		elif "PGM" in gross:
			m = re.search(r"\bBEGIN PGM\s+(.+?)(?:\s+(?:MM|INCH))?\s*$", satz, re.I)
			if m:
				_merken(out["heisst"], _stamm(m[1]))
				continue
			m = _RUF_HH.search(satz)
			if m and re.match(r'^"?\s*Q[SLR]?\d+', m[1], re.I):
				_merken(out["hinweise"], f"Ruft ein Programm über die Variable {m[1].strip()} auf, dessen Werkzeuge fehlen hier.")
			elif m and _stamm(m[1]):
				_merken(out["ruft"], _stamm(m[1]))
	texte = _beschreibungen(kommentare)
	for w in out["werkzeuge"]:
		w["text"] = w["text"] or next(iter(texte.get(w["nr"], {}).values()), "")


def _tool_call(rest, kommentar, out):
	m = re.match(r'"([^"]+)"', rest)
	if m:
		w = _werkzeug(out["werkzeuge"], "", m[1].strip())
	elif m := re.match(r"(Q[SLR]?\d+)\b", rest, re.I):
		_merken(out["hinweise"], f"Werkzeug wird über die Variable {m[1].upper()} aufgerufen und lässt sich nicht auslesen.")
		return
	elif (m := re.match(r"(\d+)(?:\.(\d+))?(?![\d.])", rest)) and int(m[1]):
		w = _werkzeug(out["werkzeuge"], str(int(m[1])) + (f".{m[2]}" if m[2] else ""))
	else:
		return  # nur neue Drehzahl oder Aufmaß (TOOL CALL Z S5000) oder Werkzeug ablegen (TOOL CALL 0)
	w["text"] = w["text"] or kommentar.strip()


# ----------------------------------------------------------------- Fanuc und ISO
def _ohne_klammern(text):
	return re.sub(r"\([^()\n]*\)", " ", text)


_T = re.compile(r"(?<![A-Z#])T\s*(\d+)(\.\d*)?")


def _fanuc(text, out):
	out["gelesen"] = True
	texte = _beschreibungen(re.findall(r"\(([^()\n]*)\)", text))
	im_einsatz = vorgewaehlt = None
	for zeile in text.splitlines():
		satz = _ohne_klammern(zeile).split("(")[0].split(";")[0].upper()
		if not satz.strip():
			continue
		m = re.match(r"^\s*(?:O0*(\d+)|<([^>]+)>)", satz)
		if m:
			_merken(out["heisst"], m[1] or _stamm(m[2]))
			continue
		_rufe_fanuc(satz, out)
		if not _T_IST_WERT.search(satz):
			if re.search(r"(?<![A-Z#])T\s*[#\[]", satz):
				_merken(out["hinweise"], "Werkzeug wird über eine Variable (T#…) aufgerufen und lässt sich nicht auslesen.")
			# Werkzeugnummern haben nie einen Dezimalpunkt
			nummern = [str(int(m[1])) for m in _T.finditer(satz) if m[2] is None and int(m[1])]
			for nr in nummern:
				vorgewaehlt = _werkzeug(out["werkzeuge"], nr)
			# „G0T5021“ oder „T5 M6“ wechselt ein, „T5821“ allein im Satz wählt nur das nächste Werkzeug vor
			if nummern and re.search(r"(?<![A-Z])(?:G\d|M0*6(?!\d))", satz):
				im_einsatz = vorgewaehlt
			elif not nummern and re.search(r"(?<![A-Z])M0*6(?!\d)", satz):
				im_einsatz = vorgewaehlt
		h = re.search(r"(?<![A-Z])G4[34](?:\.\d)?(?!\d).*?H\s*0*(\d+)", satz)
		if h and im_einsatz and not any(s["nr"] == h[1] for s in im_einsatz["schneiden"]):
			im_einsatz["schneiden"].append({"nr": h[1], "text": ""})
	for w in out["werkzeuge"]:
		je_h = texte.get(w["nr"], {})
		for s in w["schneiden"]:
			s["text"] = je_h.get(s["nr"], "")
		w["schneiden"].sort(key=lambda s: int(s["nr"]))
		# mehrere Korrekturen: Beschreibung steht je Schneide, sonst einmal am Werkzeug
		w["text"] = "" if len(w["schneiden"]) > 1 and any(s["text"] for s in w["schneiden"]) else next(iter(je_h.values()), "")


def _rufe_fanuc(satz, out):
	for m in re.finditer(r"(?<![A-Z])(?:M0*(?:98|198)|G0*6[56](?:\.1)?)(?![\d.])\s*(?:<([^>]+)>|[^P]*?P\s*(\d+|[#\[]))", satz):
		if m[1]:
			_merken(out["ruft"], _stamm(m[1]))
		elif not m[2].isdigit():
			_merken(out["hinweise"], "Ruft ein Unterprogramm über eine Variable auf, dessen Werkzeuge fehlen hier.")
		elif int(m[2]) not in _HERSTELLER:
			_merken(out["ruft"], str(int(m[2])))


# ----------------------------------------------------------------- mehrere Programme eines Arbeitsgangs
def _namen(dateiname, p):
	"""Unter welchen Namen kann dieses Programm aufgerufen werden?"""
	stamm = _stamm(dateiname)
	ziffern = re.fullmatch(r"o?0*(\d+)", stamm)
	return {stamm, *p.get("heisst", []), *([ziffern[1]] if ziffern else [])}


def zusammenfassen(programme):
	"""Was braucht der Arbeitsgang insgesamt? `programme`: [(dateiname, ergebnis von lesen)].

	`vollstaendig` nur, wenn jedes Programm sicher gelesen wurde und jedes aufgerufene Unterprogramm anhängt. Nur dann darf
	ein Magazinabgleich später „alles vorhanden“ melden."""
	werkzeuge, hinweise = [], []
	vorhanden = set().union(*[_namen(n, p) for n, p in programme]) if programme else set()
	for datei, p in programme:
		for w in p["werkzeuge"]:
			ziel = _werkzeug(werkzeuge, w["nr"], w["name"])
			ziel["text"] = ziel["text"] or w["text"]
			_merken(ziel.setdefault("in", []), datei)
			for s in w["schneiden"]:
				gleich = next((x for x in ziel["schneiden"] if x["nr"] == s["nr"]), None)
				if gleich:
					gleich["text"] = gleich["text"] or s["text"]
				else:
					ziel["schneiden"].append(dict(s))
		hinweise += [{"datei": datei, "text": h} for h in p["hinweise"]]
		hinweise += [{"datei": datei, "text": f"Ruft „{r}“ auf. Das Programm hängt hier nicht an, seine Werkzeuge fehlen in der Liste."} for r in p["ruft"] if r not in vorhanden]
	return {"werkzeuge": werkzeuge, "hinweise": hinweise, "vollstaendig": bool(programme) and not hinweise and all(p["gelesen"] for _n, p in programme)}
