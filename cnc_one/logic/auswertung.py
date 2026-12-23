"""Frei baubare Auswertungen (Diagramme auf der Startseite).

Der Benutzer wählt eine Datenquelle, eine Kennzahl (Anzahl, Summe oder Durchschnitt eines Wertes), wonach gruppiert wird
(Zeit: Tag/KW/Monat/Quartal/Jahr oder ein Merkmal wie Kunde/Status), optional eine Aufteilung in Reihen, Filter und den
Zeitraum. Alles, was in SQL landet, kommt aus der festen Beschreibung QUELLEN unten — vom Benutzer kommen nur Namen aus
dieser Liste und Werte (als Parameter). Beträge (geld) nur mit Preisrecht.
"""

from collections import defaultdict
from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import add_months, getdate, nowdate

ZEIT = ("tag", "kw", "monat", "quartal", "jahr")
MAX_ZEITPUNKTE = 400
MAX_REIHEN = 8  # mehr Farben gibt es nicht: Rest → „Sonstige“
MONATE = ("Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez")


def _q(label, sql):
	return {"label": label, "sql": sql}


def _w(label, sql, geld=False, einheit=""):
	return {"label": label, "sql": sql, "geld": geld, "einheit": einheit}


# Jede Quelle: from (mit Alias t, ggf. c für Tabellenzeilen), basis (immer gilt), datum, werte, gruppen
QUELLEN = {
	"rechnung": {
		"label": "Ausgangsrechnungen", "doctype": "Rechnung",
		"from": "`tabRechnung` t", "basis": "t.status not in ('Entwurf', 'Storniert') and ifnull(t.art, '') != 'Storno'",
		"datum": {"rechnungsdatum": _q("Rechnungsdatum", "t.rechnungsdatum"), "faellig": _q("Fällig am", "t.faellig_am")},
		"werte": {"netto": _w("Umsatz netto", "t.netto", True), "brutto": _w("Brutto", "t.brutto", True), "offen": _w("Offen", "t.offen", True)},
		"gruppen": {"kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "t.status"), "art": _q("Art", "t.art")},
	},
	"angebot": {
		"label": "Angebote", "doctype": "Angebot",
		"from": "`tabAngebot` t", "basis": "t.status != 'Ersetzt'",
		"datum": {"erstellt": _q("Angelegt", "date(t.creation)"), "versandt": _q("Versandt", "t.versandt_am"), "abgesagt": _q("Abgesagt am", "t.abgesagt_am")},
		"werte": {"netto": _w("Angebotswert netto", "t.netto", True)},
		"gruppen": {
			"kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "t.status"), "projekt": _q("Projekt", "t.projekt"), "ansprechpartner": _q("Ansprechpartner", "t.kontakt_name"),
			"absagegrund": _q("Absagegrund", "if(t.status = 'Abgelehnt', ifnull(nullif(t.absagegrund_text, ''), 'ohne Grund'), '')"),
		},
	},
	# Kein Auftrag je Position: mit dem abweichenden Grund einer Position, sonst dem des Angebots; Wert = kleinste Staffel
	"absage": {
		"label": "Verlorene Angebotspositionen", "doctype": "Angebot",
		"from": "`tabAngebotsposition` c join `tabAngebot` t on t.name = c.parent and c.parenttype = 'Angebot'",
		"basis": "t.status = 'Abgelehnt'",
		"datum": {"abgesagt": _q("Abgesagt am", "ifnull(t.abgesagt_am, t.modified)"), "versandt": _q("Versandt", "t.versandt_am")},
		"werte": {"netto": _w("Positionswert netto", "c.netto", True), "menge": _w("Stückzahl", "c.menge", einheit="Stk")},
		"gruppen": {
			"grund": _q("Absagegrund", "ifnull(nullif(c.absagegrund_text, ''), ifnull(nullif(t.absagegrund_text, ''), 'ohne Grund'))"),
			"kunde": _q("Kunde", "t.kunde_name"), "bauteil": _q("Bauteil", "c.bezeichnung"), "material": _q("Material", "c.material"),
		},
	},
	"auftrag": {
		"label": "Aufträge", "doctype": "Auftrag",
		"from": "`tabAuftrag` t", "basis": "t.status != 'Storniert'",
		"datum": {"bestelldatum": _q("Bestelldatum", "ifnull(t.bestelldatum, date(t.creation))"), "erstellt": _q("Angelegt", "date(t.creation)")},
		"werte": {"netto": _w("Auftragswert netto", "t.netto", True)},
		"gruppen": {"kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "t.status"), "projekt": _q("Projekt", "t.projekt")},
	},
	"auftragsposition": {
		"label": "Auftragspositionen", "doctype": "Auftrag",
		"from": "`tabAuftragsposition` c join `tabAuftrag` t on t.name = c.parent and c.parenttype = 'Auftrag'",
		"basis": "t.status != 'Storniert' and ifnull(c.entfallen, 0) = 0",
		"datum": {"liefertermin": _q("Liefertermin", "c.liefertermin"), "bestelldatum": _q("Bestelldatum", "ifnull(t.bestelldatum, date(t.creation))")},
		"werte": {"menge": _w("Stückzahl", "c.menge", einheit="Stk"), "summe": _w("Positionswert netto", "c.summe", True)},
		"gruppen": {"kunde": _q("Kunde", "t.kunde_name"), "bauteil": _q("Bauteil", "c.bezeichnung"), "material": _q("Material", "c.material"), "status": _q("Auftragsstatus", "t.status")},
	},
	"fertigung": {
		"label": "Fertigungsbauteile", "doctype": "Fertigungsbauteil",
		"from": "`tabFertigungsbauteil` t", "basis": "1 = 1",
		"datum": {"termin": _q("Liefertermin", "t.termin"), "fertig_bis": _q("Fertig bis", "ifnull(t.fertig_bis, t.termin)"), "erstellt": _q("Angelegt", "date(t.creation)")},
		"werte": {"menge": _w("Stückzahl", "t.menge", einheit="Stk"), "produziert": _w("Produziert", "t.produziert", einheit="Stk")},
		"gruppen": {"kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "t.status"), "prioritaet": _q("Priorität", "t.prioritaet"), "material": _q("Material", "t.material")},
	},
	"arbeitsgang": {
		"label": "Arbeitsgänge (Zeiten)", "doctype": "Fertigungsbauteil",
		"from": "`tabFertigungsarbeitsgang` c join `tabFertigungsbauteil` t on t.name = c.parent and c.parenttype = 'Fertigungsbauteil' left join `tabMaschine` m on m.name = c.maschine",
		"basis": "1 = 1",
		"datum": {"ist_am": _q("Gemeldet am", "c.ist_am"), "geplant_am": _q("Geplant am", "c.geplant_am"), "termin": _q("Liefertermin", "t.termin")},
		"werte": {
			"ist_h": _w("Ist-Stunden", "(ifnull(c.ist_ruest_min, 0) + ifnull(c.ist_bearb_min, 0)) / 60", einheit="h"),
			"plan_h": _w("Plan-Stunden", "(ifnull(c.ruest_min, 0) + ifnull(c.stueck_min, 0) * ifnull(t.menge, 0)) / 60", einheit="h"),
			"gebucht": _w("Gebuchte Stück", "c.gebucht", einheit="Stk"),
		},
		"gruppen": {"maschine": _q("Maschine", "ifnull(m.maschinenname, c.maschine)"), "arbeitsgang": _q("Arbeitsgang", "c.bezeichnung"), "typ": _q("Intern/Fremd", "c.typ"), "lieferant": _q("Lieferant", "c.lieferant"), "kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "c.status")},
	},
	"buchung": {
		"label": "Fertigmeldungen (Buchungen)", "doctype": "Fertigungsbauteil",
		"from": "`tabFertigungsbuchung` c join `tabFertigungsbauteil` t on t.name = c.parent and c.parenttype = 'Fertigungsbauteil'",
		"basis": "1 = 1",
		"datum": {"zeit": _q("Gebucht am", "c.zeit")},
		"werte": {"menge": _w("Stück", "c.menge", einheit="Stk")},
		"gruppen": {"arbeitsgang": _q("Arbeitsgang", "c.ag_name"), "benutzer": _q("Benutzer", "c.benutzer"), "kunde": _q("Kunde", "t.kunde_name")},
	},
	"anfrage": {
		"label": "Mails im Posteingang", "doctype": "Mail Anfrage",
		"from": "`tabMail Anfrage` t", "basis": "t.status != 'Keine Anfrage'",
		"datum": {"datum": _q("Eingegangen", "t.datum")},
		"werte": {},
		"gruppen": {"kategorie": _q("Art", "t.kategorie"), "status": _q("Status", "t.status"), "kunde": _q("Kunde", "t.kunde_name")},
	},
	"lieferantenanfrage": {
		"label": "Lieferantenanfragen", "doctype": "Lieferantenanfrage",
		"from": "`tabLieferantenanfrage` t", "basis": "t.status != 'Ersetzt'",
		"datum": {"versendet": _q("Versendet", "ifnull(t.versendet_am, date(t.creation))")},
		"werte": {},
		"gruppen": {"lieferant": _q("Lieferant", "t.lieferant"), "art": _q("Art", "t.art"), "status": _q("Status", "t.status")},
	},
	"lieferschein": {
		"label": "Lieferscheine", "doctype": "Lieferschein",
		"from": "`tabLieferschein` t", "basis": "t.status != 'Storniert' and ifnull(t.art, '') != 'Lieferant'",
		"datum": {"lieferdatum": _q("Lieferdatum", "ifnull(t.geliefert_am, t.lieferdatum)")},
		"werte": {},
		"gruppen": {"kunde": _q("Kunde", "t.kunde_name"), "status": _q("Status", "t.status")},
	},
	"eingangsrechnung": {
		"label": "Eingangsrechnungen", "doctype": "Eingangsrechnung",
		"from": "`tabEingangsrechnung` t", "basis": "t.status != 'Abgelehnt'",
		"datum": {"rechnungsdatum": _q("Rechnungsdatum", "t.rechnungsdatum"), "faellig": _q("Fällig am", "t.faellig_am")},
		"werte": {"netto": _w("Netto", "t.netto", True), "brutto": _w("Brutto", "t.brutto", True)},
		"gruppen": {"lieferant": _q("Lieferant", "t.lieferant_name"), "status": _q("Status", "t.status"), "art": _q("Art", "t.art"), "format": _q("Format", "t.format")},
	},
}


def _darf(quelle):
	return frappe.has_permission(QUELLEN[quelle]["doctype"], "read")


def schema(preise):
	"""Für die Oberfläche: Quellen mit Datumsfeldern, Werten (Beträge nur mit Preisrecht) und Merkmalen."""
	out = {}
	for k, q in QUELLEN.items():
		if not _darf(k):
			continue
		out[k] = {
			"label": q["label"],
			"datum": {n: d["label"] for n, d in q["datum"].items()},
			"werte": {n: {"label": w["label"], "geld": w["geld"], "einheit": w["einheit"]} for n, w in q["werte"].items() if preise or not w["geld"]},
			"gruppen": {n: g["label"] for n, g in q["gruppen"].items()},
		}
	return out


# ----------------------------------------------------------------- Zeitraum und Zeitachse
def zeitraum(z, heute=None):
	"""(von, bis) als date; None, None = alles. z: {art: letzte|jahr|vorjahr|alle|frei, n, einheit, von, bis}."""
	heute = getdate(heute or nowdate())
	z = z or {}
	art = z.get("art") or "letzte"
	if art == "alle":
		return None, None
	if art == "jahr":
		return date(heute.year, 1, 1), date(heute.year, 12, 31)
	if art == "vorjahr":
		return date(heute.year - 1, 1, 1), date(heute.year - 1, 12, 31)
	if art == "frei":
		von, bis = getdate(z.get("von")) if z.get("von") else None, getdate(z.get("bis")) if z.get("bis") else None
		if von and bis and von > bis:
			von, bis = bis, von
		return von, bis
	if art == "naechste":  # z. B. Liefertermine der nächsten 8 Wochen
		n = min(520, max(1, int(z.get("n") or 8)))
		einheit = z.get("einheit") or "kw"
		bis = heute + timedelta(days=7 * n) if einheit == "kw" else getdate(add_months(heute, n)) if einheit == "monat" else heute + timedelta(days=n)
		return heute, bis
	n = min(520, max(1, int(z.get("n") or 12)))
	einheit = z.get("einheit") or "monat"
	if einheit == "tag":
		return heute - timedelta(days=n - 1), heute
	if einheit == "kw":
		montag = heute - timedelta(days=heute.weekday())
		return montag - timedelta(days=7 * (n - 1)), heute
	if einheit == "jahr":
		return date(heute.year - n + 1, 1, 1), heute
	# Monate: ganze Monate einschließlich des laufenden
	start = getdate(add_months(date(heute.year, heute.month, 1), -(n - 1)))
	return start, heute


def schluessel(d, einheit):
	"""Zeitpunkt (sortierbar) und Beschriftung."""
	if einheit == "tag":
		return d.isoformat(), d.strftime("%d.%m.")
	if einheit == "kw":
		j, w, _t = d.isocalendar()
		return f"{j}-W{w:02d}", f"KW {w}" + (f"/{str(j)[2:]}" if j != date.today().year else "")
	if einheit == "monat":
		return f"{d.year}-{d.month:02d}", f"{MONATE[d.month - 1]} {str(d.year)[2:]}"
	if einheit == "quartal":
		q = (d.month - 1) // 3 + 1
		return f"{d.year}-Q{q}", f"Q{q} {d.year}"
	return str(d.year), str(d.year)


def zeitachse(von, bis, einheit):
	"""Alle Zeitpunkte von bis bis (lückenlos, damit Linien stimmen)."""
	out, gesehen = [], set()
	schritt = {"tag": 1, "kw": 7}.get(einheit, 1)
	d = von - timedelta(days=von.weekday()) if einheit == "kw" else von
	while d <= bis:
		k, label = schluessel(d, einheit)
		if k not in gesehen:
			gesehen.add(k)
			out.append({"key": k, "label": label})
			if len(out) > MAX_ZEITPUNKTE:
				frappe.throw(_("Der Zeitraum ist für diese Einteilung zu lang (höchstens {0} Punkte). Bitte gröber einteilen, z. B. nach Monat.").format(MAX_ZEITPUNKTE))
		d += timedelta(days=schritt)
	return out


# ----------------------------------------------------------------- Auswertung
def auswerten(defn, preise):
	"""defn: {quelle, wert ('anzahl' oder Name), agg (summe|mittel), datum, zeitraum, x: {art: zeit|gruppe, einheit|feld},
	reihe (Merkmal oder leer), filter: [{feld, werte}], top}. Liefert {x: [{key, label}], reihen: [{name, werte}], …}."""
	if isinstance(defn, str):
		defn = frappe.parse_json(defn)
	quelle = defn.get("quelle")
	if quelle not in QUELLEN:
		frappe.throw(_("Unbekannte Datenquelle."))
	if not _darf(quelle):
		raise frappe.PermissionError
	q = QUELLEN[quelle]

	wert_name = defn.get("wert") or "anzahl"
	if wert_name != "anzahl":
		if wert_name not in q["werte"]:
			frappe.throw(_("Unbekannter Wert für diese Quelle."))
		w = q["werte"][wert_name]
		if w["geld"] and not preise:
			raise frappe.PermissionError
	else:
		w = {"label": "Anzahl", "sql": "1", "geld": False, "einheit": ""}
	agg = defn.get("agg") if defn.get("agg") in ("summe", "mittel") else "summe"

	datum_name = defn.get("datum") or next(iter(q["datum"]))
	if datum_name not in q["datum"]:
		frappe.throw(_("Unbekanntes Datumsfeld."))
	dsql = q["datum"][datum_name]["sql"]

	x = defn.get("x") or {"art": "zeit", "einheit": "monat"}
	if x.get("art") == "zeit":
		einheit = x.get("einheit") if x.get("einheit") in ZEIT else "monat"
		xsql = dsql
	else:
		if x.get("feld") not in q["gruppen"]:
			frappe.throw(_("Unbekanntes Merkmal für die Einteilung."))
		einheit = None
		xsql = q["gruppen"][x["feld"]]["sql"]

	reihe = defn.get("reihe") or ""
	if reihe and reihe not in q["gruppen"]:
		frappe.throw(_("Unbekanntes Merkmal für die Aufteilung."))
	ssql = q["gruppen"][reihe]["sql"] if reihe else "''"

	bedingungen, werte = [q["basis"]], {}
	von, bis = zeitraum(defn.get("zeitraum"))
	if von:
		bedingungen.append(f"{dsql} >= %(von)s")
		werte["von"] = von
	if bis:
		bedingungen.append(f"{dsql} <= %(bis)s")
		werte["bis"] = bis
	if einheit:
		bedingungen.append(f"{dsql} is not null")
	for i, f in enumerate((defn.get("filter") or [])[:6]):
		if f.get("feld") not in q["gruppen"] or not f.get("werte"):
			continue
		liste = [str(v) for v in f["werte"]][:100]
		gsql = q["gruppen"][f["feld"]]["sql"]
		leer = "" in liste
		teile = []
		if [v for v in liste if v != ""]:
			teile.append(f"{gsql} in %(f{i})s")
			werte[f"f{i}"] = tuple(v for v in liste if v != "")
		if leer:
			teile.append(f"ifnull({gsql}, '') = ''")
		bedingungen.append("(" + " or ".join(teile) + ")")

	zeilen = frappe.db.sql(
		f"""select {xsql} as x, ifnull({ssql}, '') as s, count(*) as n, sum({w['sql']}) as sm
		from {q['from']} where {' and '.join(f'({b})' for b in bedingungen)}
		group by x, s""",
		werte, as_dict=True,
	)

	# zusammenfassen: Zeit → Zeitpunkte; Merkmal → Text
	n, sm = defaultdict(float), defaultdict(float)
	for z in zeilen:
		k = schluessel(getdate(z.x), einheit)[0] if einheit else (str(z.x) if z.x not in (None, "") else "")
		n[(k, z.s)] += z.n or 0
		sm[(k, z.s)] += float(z.sm or 0)

	def wert(k, s):
		if wert_name == "anzahl":
			return n[(k, s)]
		return sm[(k, s)] / n[(k, s)] if agg == "mittel" and n[(k, s)] else sm[(k, s)]

	reihen_alle = sorted({s for _k, s in n}, key=lambda s: -sum(abs(wert(k, s)) for k, s2 in n if s2 == s))
	if einheit:
		if von and bis:
			achse = zeitachse(von, bis, einheit)
		else:
			ks = sorted({k for k, _s in n})
			achse = zeitachse(getdate(min(z.x for z in zeilen)), getdate(max(z.x for z in zeilen)), einheit) if ks else []
	else:
		top = min(50, max(1, int(defn.get("top") or 10)))
		ks = sorted({k for k, _s in n}, key=lambda k: -sum(wert(k, s) for s in reihen_alle))
		rest = ks[top:]
		achse = [{"key": k, "label": k or "(ohne)"} for k in ks[:top]]
		if rest:
			for s in reihen_alle:
				for k in rest:
					n[("\x00rest", s)] += n[(k, s)]
					sm[("\x00rest", s)] += sm[(k, s)]
			achse.append({"key": "\x00rest", "label": _("Sonstige ({0})").format(len(rest))})

	# höchstens 8 Reihen: die größten, der Rest als „Sonstige“
	if len(reihen_alle) > MAX_REIHEN:
		weg = reihen_alle[MAX_REIHEN - 1:]
		for a in achse:
			for s in weg:
				n[(a["key"], "\x00rest")] += n[(a["key"], s)]
				sm[(a["key"], "\x00rest")] += sm[(a["key"], s)]
		reihen_alle = reihen_alle[: MAX_REIHEN - 1] + ["\x00rest"]

	reihen = [
		{"name": (_("Sonstige") if s == "\x00rest" else (s or _("(ohne)"))) if reihe else w["label"], "werte": [round(wert(a["key"], s), 2) for a in achse]}
		for s in (reihen_alle if reihe else [""])
	]
	return {
		"x": [{"key": a["key"].replace("\x00rest", "sonstige"), "label": a["label"]} for a in achse],
		"reihen": reihen,
		"geld": w["geld"],
		"einheit": w["einheit"],
		"wertLabel": ("Ø " if agg == "mittel" and wert_name != "anzahl" else "") + w["label"],
		"von": str(von or ""), "bis": str(bis or ""),
		"summe": round(sum(sum(r["werte"]) for r in reihen), 2) if agg != "mittel" or wert_name == "anzahl" else None,
	}


def merkmal_werte(quelle, feld):
	"""Vorhandene Werte eines Merkmals (für Filter), häufigste zuerst."""
	if quelle not in QUELLEN or feld not in QUELLEN[quelle]["gruppen"]:
		frappe.throw(_("Unbekanntes Merkmal."))
	if not _darf(quelle):
		raise frappe.PermissionError
	q = QUELLEN[quelle]
	gsql = q["gruppen"][feld]["sql"]
	return [
		{"wert": z.v or "", "anzahl": z.n}
		for z in frappe.db.sql(f"select ifnull({gsql}, '') as v, count(*) as n from {q['from']} where {q['basis']} group by v order by n desc limit 200", as_dict=True)
	]
