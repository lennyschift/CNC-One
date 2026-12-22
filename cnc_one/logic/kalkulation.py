"""Kalkulation eines Bauteils im Angebot. Muss dasselbe rechnen wie frontend/src/lib/calc.js.

Beide Seiten werden mit denselben Fällen aus shared/kalkulation_faelle.json geprüft. Wer eine Regel ändert,
ändert sie hier und in calc.js und erzeugt die Fälle neu.

Hat ein Bauteil einen Arbeitsplan (arbeitsgaenge), kommen Rüst- und Stückkosten aus den internen Arbeitsgängen
(Zeit mal Satz der Maschine). Fremdvergaben liefern Kosten je Stück und einmalig. Ohne Arbeitsplan gelten die
einfachen Felder: Beträge (ruestBetrag, stueckBetrag), aus älteren Kalkulationen dazu Zeit × Satz
(ruestMin, stueckMin, satzRuest, satzStueck).

Rabatt/Aufschlag je Bauteil (aufschlagProzent, negativ = Rabatt) gilt für alles Kalkulierte: Material, Fertigung und
Fremdvergabe, auch als eigene Zeile. Einmal-, Mess-, Sonder- und Expresskosten bleiben; beim festen Stückpreis zählt er nicht.
Fremdvergabe mit eigenen Kosten: eigenProzent auf den Lieferantenpreis je Stück, eigenEinmal (z. B. Fahrt) im Stückpreis.
"""

import math
import sys

EPSILON = sys.float_info.epsilon


def _summe(werte):
	"""Von links nach rechts addieren wie reduce() in JavaScript. Das eingebaute sum() rechnet ab Python 3.12 genauer und weicht ab."""
	gesamt = 0
	for w in werte:
		gesamt += w
	return gesamt


def num(v):
	"""Wie Number(v) in JavaScript, nur dass ungültige Werte 0 sind."""
	try:
		n = float(v)
	except (TypeError, ValueError):
		return 0.0
	return n if math.isfinite(n) else 0.0


def r2(v):
	"""Auf zwei Stellen runden wie Math.round((v + EPSILON) * 100) / 100 in JavaScript."""
	return math.floor((num(v) + EPSILON) * 100 + 0.5) / 100


def _alle(p):
	a = p.get("arbeitsgaenge")
	return a if isinstance(a, list) else []


def _intern(p):
	return [a for a in _alle(p) if a.get("typ") == "intern"]


def _fremd(p):
	return [a for a in _alle(p) if a.get("typ") == "fremd"]


def fester_preis(p):
	"""Fester Stückpreis ohne Kalkulation (siehe berechne)."""
	return p.get("preisart") == "fest"


def hat_plan(p):
	return len(_intern(p)) > 0


def ag_ruest(a):
	"""Rüstkosten eines internen Arbeitsgangs: direkt in Euro oder Rüstzeit × Satz."""
	return num(a.get("ruestEuro")) if a.get("ruestDirekt") else num(a.get("ruestMin")) / 60 * num(a.get("satz"))


def ag_stueck(a):
	"""Stückkosten eines internen Arbeitsgangs: direkt in Euro oder Stückzeit × Satz."""
	return num(a.get("stueckEuro")) if a.get("stueckDirekt") else num(a.get("stueckMin")) / 60 * num(a.get("satz"))


def ruest_kosten(p):
	if hat_plan(p):
		return r2(_summe(ag_ruest(a) for a in _intern(p)))
	return r2(num(p.get("ruestBetrag")) + num(p.get("ruestMin")) / 60 * num(p.get("satzRuest")))


def stueck_kosten(p):
	if hat_plan(p):
		return r2(_summe(ag_stueck(a) for a in _intern(p)))
	return r2(num(p.get("stueckBetrag")) + num(p.get("stueckMin")) / 60 * num(p.get("satzStueck")))


def fremd_stueck(a):
	"""Fremdvergabe je Stück: Lieferantenpreis plus eigener Aufschlag in %."""
	return num(a.get("fremdProStk")) * (1 + num(a.get("eigenProzent")) / 100)


def fremd_pro_stueck(p):
	return r2(_summe(fremd_stueck(a) for a in _fremd(p)))


def aufschlag_prozent(p):
	"""Rabatt/Aufschlag des Bauteils in % (nicht unter -100), beim festen Stückpreis 0."""
	return 0 if fester_preis(p) else max(-100, num(p.get("aufschlagProzent")))


def _mit_faktor(b, k):
	return {**b, "setup": b["setup"] * k, "unit": b["unit"] * k, "mat": b["mat"] * k, "pauschal": b["pauschal"] * k}


def material_pro_stueck(p):
	"""Gewicht × €/kg, oder ein fester Betrag je Stück (materialPreisArt "stueck"); wie materialProStueck in calc.js."""
	if p.get("materialPreisArt") == "stueck":
		return r2(num(p.get("materialStueckFest")))
	return r2(num(p.get("gewichtKg")) * num(p.get("materialPreisKg")))


# Einmalige Zusatzkosten je Position, wie ZUSATZKOSTEN in calc.js: (key, Feld, Art, Textfeld, Vorgabe). Der Text des Benutzers
# steht im Angebot als "Art: Text", leer gilt die Vorgabe.
ZUSATZKOSTEN = (
	("einmal", "einmalkosten", "Einmalkosten", "einmalkostenText", "Entwicklungskosten"),
	("mess", "messkosten", "Messkosten", None, None),
	("sonder", "sonderkosten", "Sonderkosten", "sonderkostenText", None),
	("express", "expresskosten", "Expresskosten", None, None),
)


def zusatz_text(p, label, textfeld, vorgabe):
	# Bezeichnung im Angebot: "Art: Beschreibung"; ohne eigene Beschreibung nur die Art.
	text = (str(p.get(textfeld) or "").strip() if textfeld else "") or vorgabe or label
	return label if text == label else f"{label}: {text}"


def _basis(p):
	out = {
		"setup": ruest_kosten(p),
		"unit": r2(stueck_kosten(p) + fremd_pro_stueck(p)),
		"mat": material_pro_stueck(p),
		"pauschal": r2(p.get("pauschalMaterial")),
	}
	for key, feld, _l, _t, _v in ZUSATZKOSTEN:
		out[key] = r2(p.get(feld))
	return out


def _extras(p, b, k=1):
	f = p.get("inStueckpreis") or {}
	liste = [
		{"key": key, "label": zusatz_text(p, label, textfeld, vorgabe), "betrag": b[key], "eingerechnet": bool(f.get(key))}
		for key, _feld, label, textfeld, vorgabe in ZUSATZKOSTEN
	]
	for a in _fremd(p):
		if num(a.get("fremdEinmal")) > 0:
			name = a.get("name") or ""
			liste.append({
				"key": "fremd-" + str(a.get("id") if a.get("id") is not None else name),
				"label": f"Fremdvergabe {name}".strip(),
				"betrag": r2(num(a.get("fremdEinmal")) * k),
				"eingerechnet": False,
			})
		if num(a.get("eigenEinmal")) > 0:
			name = a.get("name") or ""
			liste.append({
				"key": "eigen-" + str(a.get("id") if a.get("id") is not None else name),
				"label": f"Eigene Kosten {name}".strip(),
				"betrag": r2(num(a.get("eigenEinmal")) * k),
				"eingerechnet": True,
			})
	return liste


def _fix(liste):
	return (
		_summe(x["betrag"] for x in liste if x["eingerechnet"]),
		_summe(x["betrag"] for x in liste if not x["eingerechnet"]),
	)


def gueltige_stufen(p):
	staffel = p.get("staffel") or {}
	stufen = [
		{"menge": math.floor(num(s.get("menge"))), "extra": num(s.get("extra")), "preis": num(s.get("preis"))}
		for s in (staffel.get("stufen") or [])
	]
	return sorted((s for s in stufen if s["menge"] > 0), key=lambda s: s["menge"])


def berechne(p):
	"""Liefert dasselbe Ergebnis wie berechne() in calc.js (Schlüssel und Reihenfolge der Zeilen).
	Mit preisart 'fest' gilt der feste Stückpreis ohne Kalkulation; bei Staffeln je Stufe der eingegebene Preis."""
	menge = max(1, math.floor(num(p.get("menge"))) or 1)
	roh = _basis(p)
	k = 1 + aufschlag_prozent(p) / 100
	b = _mit_faktor(roh, k)
	liste = _extras(p, roh, k)
	eingerechnet, einzeln = _fix(liste)
	f = p.get("inStueckpreis") or {}
	out = {"menge": menge, **roh, "stufen": [], "zeilen": [], "gesamt": 0, "stueckpreis": 0}

	def kosten_zeilen():
		return [
			{"typ": "kosten", "label": x["label"], "menge": 1, "betrag": x["betrag"]}
			for x in liste
			if not x["eingerechnet"] and x["betrag"] > 0
		]

	if fester_preis(p):
		# fester Stückpreis: nur Einmal-, Mess-, Sonder- und Expresskosten kommen als eigene Zeilen dazu
		preis = r2(p.get("festpreis"))
		zusatz = [
			{"typ": "kosten", "label": zusatz_text(p, label, textfeld, vorgabe), "menge": 1, "betrag": b[key]}
			for key, _feld, label, textfeld, vorgabe in ZUSATZKOSTEN
			if b[key] > 0
		]
		zusatz_summe = _summe(z["betrag"] for z in zusatz)
		if (p.get("staffel") or {}).get("aktiv"):
			for s in gueltige_stufen(p):
				stueck = r2(s["preis"] if s["preis"] > 0 else preis)
				out["stufen"].append({"menge": s["menge"], "extra": s["extra"], "stueckpreis": stueck, "gesamt": r2(stueck * s["menge"] + zusatz_summe)})
			out["gesamt"] = out["stufen"][0]["gesamt"] if out["stufen"] else 0
			out["stueckpreis"] = out["stufen"][0]["stueckpreis"] if out["stufen"] else 0
			out["zeilen"].extend(zusatz)
			return out
		out["zeilen"].append({"typ": "teil", "label": p.get("name") or "Bauteil", "menge": menge, "einzel": preis, "betrag": r2(preis * menge)})
		out["zeilen"].extend(zusatz)
		out["gesamt"] = r2(_summe(z["betrag"] for z in out["zeilen"]))
		out["stueckpreis"] = r2(out["gesamt"] / menge)
		return out

	if (p.get("staffel") or {}).get("aktiv"):
		for s in gueltige_stufen(p):
			stueck = r2((b["setup"] + b["pauschal"] + eingerechnet) / s["menge"] + b["unit"] + b["mat"] + s["extra"])
			out["stufen"].append({
				"menge": s["menge"], "extra": s["extra"], "stueckpreis": stueck, "gesamt": r2(stueck * s["menge"] + einzeln),
			})
		kleinste = out["stufen"][0] if out["stufen"] else None
		out["gesamt"] = kleinste["gesamt"] if kleinste else 0
		out["stueckpreis"] = kleinste["stueckpreis"] if kleinste else 0
		out["zeilen"].extend(kosten_zeilen())
		return out

	stueck_anteil = (
		b["unit"]
		+ b["mat"]
		+ (0 if p.get("pauschalAlsZeile") else b["pauschal"] / menge)
		+ (b["setup"] / menge if f.get("ruest") else 0)
		+ eingerechnet / menge
	)
	out["zeilen"].append({
		"typ": "teil", "label": p.get("name") or "Bauteil", "menge": menge,
		"einzel": r2(stueck_anteil), "betrag": r2(stueck_anteil * menge),
	})
	if not f.get("ruest") and b["setup"] > 0:
		out["zeilen"].append({"typ": "kosten", "label": "Rüstkosten", "menge": 1, "betrag": r2(b["setup"])})
	if p.get("pauschalAlsZeile") and b["pauschal"] > 0:
		out["zeilen"].append({"typ": "kosten", "label": "Pauschal Material", "menge": 1, "betrag": r2(b["pauschal"])})
	out["zeilen"].extend(kosten_zeilen())
	out["gesamt"] = r2(_summe(z["betrag"] for z in out["zeilen"]))
	out["stueckpreis"] = r2(out["gesamt"] / menge)
	return out


def summe(ergebnisse):
	return r2(_summe(e["gesamt"] for e in ergebnisse))
