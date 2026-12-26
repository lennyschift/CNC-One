"""Rechnungen, Zahlungen. Eine Rechnung entsteht nur aus einem Auftrag: als Gesamtrechnung oder als Teilrechnung
über ausgewählte Mengen aus Lieferscheinen. Sonderkosten kommen vollständig in die erste Rechnung."""

import json
import re

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime, today

from cnc_one.api.bauteil import bild, bild_zur_auftragsposition
from cnc_one.api.firma import firma_ui
from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import abrechnung, erechnung, nummernkreis
from cnc_one.logic.daten import datum, iso
from cnc_one.logic.kalkulation import r2
from cnc_one.logic.lieferung import geliefert_je_position
from cnc_one.logic.rechnung import STEUERSATZ_STANDARD, bank_waehlen, faellig_am, iban_formatiert, iban_kurz, inhalt_hash, summen, tage_ueberfaellig, zahlungshinweis, zeilenbetrag, zuteilen
from cnc_one.logic.serien import STANDARD_STELLEN, formatiert

BUCHHALTUNG = ("CNC Admin", "CNC Buchhaltung", "System Manager")
FESTGESCHRIEBEN = ("Offen", "Teilbezahlt", "Bezahlt")


# ------------------------------------------------------------------ Umrechnung für die Oberfläche
def _zahlung_ui(z):
	return {"id": z.name, "betrag": z.betrag or 0, "datum": datum(z.datum), "referenz": z.referenz or "", "konto": z.konto or "", "storniert": bool(z.storniert), "stornoGrund": z.storno_grund or "", "benutzer": z.benutzer or ""}


def _pruefung(doc):
	"""Warnungen am Entwurf: was für die E-Rechnung fehlt oder vor dem Festschreiben zu klären ist (api/erechnung.py)."""
	from cnc_one.api.erechnung import pruefung

	return pruefung(doc)


def _refs(p):
	"""Lieferscheine einer Rechnungsposition: [{ lieferschein, menge }]."""
	return json.loads(p.lieferungen) if p.lieferungen and isinstance(p.lieferungen, str) else list(p.lieferungen or [])


def _datum_de(wert):
	return getdate(wert).strftime("%d.%m.%Y") if wert else ""


def _ls_daten(namen):
	"""{ Lieferschein: Datum } – geliefert am, sonst das geplante Lieferdatum, sonst angelegt."""
	namen = list(dict.fromkeys(n for n in namen if n))
	if not namen:
		return {}
	return {r.name: _ls_datum(r) for r in frappe.get_all("Lieferschein", filters={"name": ["in", namen]}, fields=["name", "lieferdatum", "geliefert_am", "creation"])}


def _mit_datum(text, daten):
	"""„Geliefert mit LS-2026-0024 (10 Stk)“ → „Geliefert mit LS-2026-0024 vom 28.11.2026 (10 Stk)“ (Entwürfe von früher)."""
	def ersetzen(m):
		return f"{m.group(1)} vom {_datum_de(daten[m.group(1)])}" if daten.get(m.group(1)) else m.group(1)

	return re.sub(r"(LS-\d{4}-\d+)(?! vom)", ersetzen, text or "")


def _lieferungen_text(refs, rest, daten):
	"""„Geliefert mit LS-2026-0024 vom 28.11.2026 (10 Stk)“ bzw. „Noch nicht geliefert“, dazu der ungelieferte Rest."""
	teile = []
	for x in refs:
		ls = x["lieferschein"]
		vom = f" vom {_datum_de(daten[ls])}" if daten.get(ls) else ""
		teile.append(f"{ls}{vom} ({x['menge']} Stk)")
	text = ("Geliefert mit " + ", ".join(teile)) if teile else "Noch nicht geliefert"
	if teile and rest:
		text += f" · noch nicht geliefert: {rest} Stk"
	return text


def rechnung_ui(d):
	zahlungen = frappe.get_all("Zahlung", filters={"rechnung": d.name}, fields=["*"], order_by="datum asc, creation asc")
	mahnungen = frappe.get_all("Mahnung", filters={"rechnung": d.name}, fields=["name", "stufe", "status", "datum", "frist_bis"], order_by="creation asc")
	offen_status = d.status in ("Offen", "Teilbezahlt")
	ls_daten = _ls_daten([x["lieferschein"] for p in d.positionen for x in _refs(p)])
	entwurf = d.status == "Entwurf"
	return {
		"id": d.name,
		"nummer": d.rechnungsnummer or "",
		"art": d.art,
		"status": d.status,
		"kundeId": d.kunde,
		"kundeName": d.kunde_name or "",
		"auftragId": d.auftrag,
		"erstellt": iso(d.creation),
		"rechnungsdatum": datum(d.rechnungsdatum),
		"leistungVon": datum(d.leistung_von),
		"leistungBis": datum(d.leistung_bis),
		"pruefung": _pruefung(d) if entwurf else [],
		"leistungText": d.get("leistung_text") or "",
		# ohne Lieferschein lässt sich das Leistungsdatum im Entwurf eintragen (z. B. Abholung)
		"leistungFrei": entwurf and not any(_refs(p) for p in d.positionen),
		"zahlungszielTage": d.zahlungsziel_tage or 0,
		"faelligAm": datum(d.faellig_am),
		"tageUeberfaellig": tage_ueberfaellig(d.faellig_am) if offen_status and d.faellig_am and tage_ueberfaellig(d.faellig_am) > 0 else 0,
		"kundenbestellnr": d.kundenbestellnr or "",
		"adresse": [z for z in (d.rechnungsadresse or "").split("\n") if z],
		"kundeUstId": d.kunde_ust_id or "",
		"leitwegId": d.leitweg_id or "",
		"einleitung": d.einleitung or "",
		"bemerkung": d.bemerkung or "",
		"zahlungshinweis": d.zahlungshinweis or (_zahlungshinweis(firma_ui(), "", d) if d.status == "Entwurf" else ""),
		"bankIban": iban_kurz(d.get("bank_iban")),
		"fusstext": d.fusstext or "",
		"firma": json.loads(d.firma_snapshot) if d.firma_snapshot and isinstance(d.firma_snapshot, str) else (d.firma_snapshot or (firma_ui() if d.status == "Entwurf" else None)),
		"steuersatz": d.steuersatz or 0,
		"netto": d.netto or 0, "steuerbetrag": d.steuerbetrag or 0, "brutto": d.brutto or 0, "bezahlt": d.bezahlt or 0, "offen": d.offen or 0,
		"stornoZu": d.storno_zu or "", "storniertDurch": d.storniert_durch or "", "stornoGrund": d.storno_grund or "",
		"eRechnung": {
			"status": d.erechnung_status or "", "hinweis": d.erechnung_hinweis or "",
			"pdf": d.erechnung_status in ("ZUGFeRD", "Nur PDF"), "zugferd": d.erechnung_status == "ZUGFeRD",
		},
		"festgeschriebenAm": iso(d.festgeschrieben_am), "festgeschriebenVon": d.festgeschrieben_von or "", "inhaltHash": d.inhalt_hash or "",
		"gesendetAm": iso(d.get("gesendet_am")) if d.get("gesendet_am") else "", "gesendetAn": d.get("gesendet_an") or "",
		"positionen": [
			{
				"zeile": p.zeilen_id, "art": p.art, "bauteilId": p.bauteil or "",
				"teil": {"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "zeichnungsnr": p.zeichnungsnr or "", "vorschaubild": bild_zur_auftragsposition(d.auftrag, p.auftragsposition_key, p.bauteil),
					"bestellposition": (frappe.db.get_value("Auftragsposition", {"parent": d.auftrag, "position_key": p.auftragsposition_key}, "bestellposition") or "") if d.auftrag and p.auftragsposition_key else ""},
				"bezeichnung": p.bezeichnung or "", "menge": p.menge, "einheit": p.einheit or "Stk", "einzelpreis": p.einzelpreis or 0, "netto": p.netto or 0,
				"auftragPosKey": p.auftragsposition_key or "", "auftragskosten": p.auftragskosten_name or "",
				"lieferungen": _refs(p),
				# im Entwurf mit Datum der Lieferung; festgeschrieben genau wie festgeschrieben
				"lieferungenText": _mit_datum(p.lieferungen_text, ls_daten) if entwurf else (p.lieferungen_text or ""), "serienText": p.serien_text or "",
				"idx": p.idx, "hinweis": p.get("hinweis") or "",
			}
			for p in d.positionen
		],
		"lieferscheine": [{"id": ls, "datum": datum(t)} for ls, t in sorted(ls_daten.items(), key=lambda x: (getdate(x[1]), x[0]))],
		"zahlungen": [_zahlung_ui(z) for z in zahlungen],
		"mahnungen": [{"id": m.name, "stufe": m.stufe, "status": m.status, "datum": datum(m.datum), "fristBis": datum(m.frist_bis)} for m in mahnungen],
	}


def alle_ui():
	namen = frappe.get_list("Rechnung", pluck="name", order_by="creation desc", limit_page_length=0)
	return [rechnung_ui(frappe.get_doc("Rechnung", n)) for n in namen]


@frappe.whitelist(methods=["POST"])
def liste():
	nur_cnc()
	return alle_ui()


def nicht_berechnet_ui():
	"""Aufträge, die komplett ausgeliefert sind (alle Mengen auf nicht stornierten Lieferscheinen, wie der Lieferstand im
	Auftrag), aber noch nicht vollständig festgeschrieben berechnet:
	je Auftrag die noch nicht berechnete Menge mit Betrag (Stückpreis × Menge, dazu freie Sonderkosten), die letzte Lieferung
	und ein vorhandener Entwurf."""
	pos = frappe.db.sql(
		"""select a.name as auftrag, a.kunde_name, a.kundenbestellnr, p.position_key, p.menge, p.einzelpreis, p.entfallen
		from `tabAuftrag` a join `tabAuftragsposition` p on p.parent = a.name where a.status != 'Storniert'""",
		as_dict=True,
	)
	geliefert = {}
	letzte = {}
	for r in frappe.db.sql(
		"""select p.auftrag, p.auftragsposition_key as k, p.menge, coalesce(l.geliefert_am, l.lieferdatum, date(l.creation)) as datum
		from `tabLieferscheinposition` p join `tabLieferschein` l on l.name = p.parent where l.status != 'Storniert'""",
		as_dict=True,
	):
		geliefert[(r.auftrag, r.k)] = geliefert.get((r.auftrag, r.k), 0) + int(r.menge or 0)
		if r.datum and (r.auftrag not in letzte or getdate(r.datum) > letzte[r.auftrag]):
			letzte[r.auftrag] = getdate(r.datum)
	berechnet = {}
	entwuerfe = {}
	for r in frappe.db.sql(
		"""select r.name, r.auftrag, r.status, rp.auftragsposition_key as k, rp.menge from `tabRechnung` r
		join `tabRechnungsposition` rp on rp.parent = r.name
		where r.art != 'Storno' and r.status != 'Storniert' and rp.art = 'Bauteil'""",
		as_dict=True,
	):
		if r.status == "Entwurf":
			entwuerfe.setdefault(r.auftrag, r.name)
		else:
			berechnet[(r.auftrag, r.k)] = berechnet.get((r.auftrag, r.k), 0) + int(r.menge or 0)
	auftraege = {}
	for p in pos:
		e = auftraege.setdefault(p.auftrag, {"auftragId": p.auftrag, "kundeName": p.kunde_name or "", "kundenbestellnr": p.kundenbestellnr or "",
			"bestellt": 0, "geliefert": 0, "offen": 0, "betrag": 0.0, "komplett": True})
		b = berechnet.get((p.auftrag, p.position_key), 0)
		if p.entfallen and not b:
			continue
		g = min(geliefert.get((p.auftrag, p.position_key), 0), p.menge or 0)
		e["bestellt"] += p.menge or 0
		e["geliefert"] += g
		if g < (p.menge or 0):
			e["komplett"] = False
		frei = max(0, g - b)
		e["offen"] += frei
		e["betrag"] += frei * (p.einzelpreis or 0)
	if not auftraege:
		return []
	kosten = frappe.db.sql(
		"""select parent, sum(betrag) from `tabAuftragskosten` where (abgerechnet_in is null or abgerechnet_in = '') group by parent""",
	)
	frei_kosten = {a: float(s or 0) for a, s in kosten}
	ergebnis = []
	for a, e in auftraege.items():
		if not (e["komplett"] and e["bestellt"] > 0 and e["offen"] > 0):
			continue
		e["betrag"] = r2(e["betrag"] + frei_kosten.get(a, 0))
		e["letzteLieferung"] = datum(letzte.get(a))
		e["tage"] = (getdate(today()) - letzte[a]).days if a in letzte else 0
		e["entwurf"] = entwuerfe.get(a, "")
		del e["komplett"]
		ergebnis.append(e)
	return sorted(ergebnis, key=lambda x: x["letzteLieferung"] or "")


@frappe.whitelist(methods=["POST"])
def nicht_berechnet():
	nur_cnc()
	return nicht_berechnet_ui()


# ------------------------------------------------------------------ Vorschlag aus dem Auftrag
def _lieferstand(auftrag):
	return frappe.db.sql(
		"""select l.name as lieferschein, l.status, l.lieferdatum, l.geliefert_am, l.creation, p.auftragsposition_key as pos_key, p.menge,
			p.serien_von, p.serien_bis, p.serien_stellen
		from `tabLieferscheinposition` p join `tabLieferschein` l on l.name = p.parent
		where p.auftrag = %s and l.status != 'Storniert' order by l.creation, p.idx""",
		(auftrag,), as_dict=True,
	)


def _ls_datum(r):
	return r.geliefert_am or r.lieferdatum or getdate(r.creation)


@frappe.whitelist(methods=["POST"])
def vorschlag(auftrag):
	"""Was lässt sich aus dem Auftrag berechnen? Je Position bestellt, geliefert, schon berechnet; dazu die Lieferscheine mit der
	noch nicht berechneten Menge und die Sonderkosten (schon in einer Rechnung oder noch frei)."""
	nur_cnc()
	auf = frappe.get_doc("Auftrag", auftrag)
	geliefert = geliefert_je_position(auf.name)
	berechnet = abrechnung.berechnet_je_position(auf.name)
	je_ls = abrechnung.berechnet_je_lieferscheinposition(auf.name)
	belegt = abrechnung.sonderkosten_in_rechnung(auf.name)
	positionen = []
	for p in auf.positionen:
		b = berechnet.get(p.position_key, {}).get("menge", 0)
		if p.entfallen and not b:
			continue  # durch eine Auftragsänderung gestrichen
		positionen.append({
			"key": p.position_key, "bauteilId": p.bauteil or "",
			"teil": {"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "zeichnungsnr": p.zeichnungsnr or "", "vorschaubild": bild(p.bauteil, p.revision, auf.angebot, p.angebot_position_key)},
			"bestellt": p.menge, "geliefert": geliefert.get(p.position_key, {}).get("menge", 0), "berechnet": b, "offen": max(0, p.menge - b),
			"einzelpreis": p.einzelpreis or 0,
			"kosten": [{"name": k.name, "label": k.bezeichnung, "betrag": k.betrag or 0, "inRechnung": k.name in belegt} for k in auf.kosten if k.position_key == p.position_key],
		})
	lieferscheine = {}
	for r in _lieferstand(auf.name):
		e = lieferscheine.setdefault(r.lieferschein, {"id": r.lieferschein, "status": r.status, "datum": datum(_ls_datum(r)), "positionen": []})
		schon = je_ls.get((r.lieferschein, r.pos_key), 0)
		e["positionen"].append({"auftragPosKey": r.pos_key, "menge": r.menge, "berechnet": schon, "frei": max(0, r.menge - schon)})
	kunde = frappe.get_doc("Kunde", auf.kunde)
	warnungen = [{"art": "fehlt", "stopp": True, "text": _("Beim Kunden fehlen PLZ, Ort oder ein gültiges Land in der Rechnungsadresse. So entsteht keine E-Rechnung, nur ein normales PDF.")}] \
		if empfaenger_unvollstaendig(kaeufer_felder(kunde)) else []
	return {
		"warnungen": warnungen, "auftragId": auf.name, "kundeId": auf.kunde, "kundeName": auf.kunde_name,
		"positionen": positionen, "lieferscheine": list(lieferscheine.values()),
		# Konto für die Überweisung: Vorgabe des Kunden, sonst die erste Bank
		"bankIban": iban_kurz((bank_waehlen(firma_ui()["banken"], frappe.db.get_value("Kunde", auf.kunde, "bank_iban")) or {}).get("iban")),
	}


# ------------------------------------------------------------------ Entwurf anlegen
def _adresse_des_kunden(kunde):
	return next((x for x in kunde.adressen if x.typ in ("Rechnung", "Rechnung und Lieferung") and x.standard), None) \
		or next((x for x in kunde.adressen if x.typ in ("Rechnung", "Rechnung und Lieferung")), None) \
		or (kunde.adressen[0] if kunde.adressen else None)


def kaeufer_felder(kunde):
	"""Empfängerdaten für die E-Rechnung (als Snapshot an der Rechnung): Anschrift der Rechnungsadresse, E-Mail des Rechnungskontakts."""
	a = _adresse_des_kunden(kunde)
	kontakt = next((k for k in kunde.kontakte if k.ist_rechnungskontakt and k.email), None) or next((k for k in kunde.kontakte if k.email), None)
	return {
		"kunde_email": (kontakt.email if kontakt else "") or "",
		"kunde_strasse": (a.strasse if a else "") or "", "kunde_plz": (a.plz if a else "") or "", "kunde_ort": (a.ort if a else "") or "",
		"kunde_land": (erechnung.laendercode(a.land) or a.land) if a else "DE",
	}


def empfaenger_unvollstaendig(doc):
	"""Fehlen an der Rechnung PLZ, Ort oder ein gültiges Land des Kunden?"""
	return not (doc.get("kunde_plz") or "").strip() or not (doc.get("kunde_ort") or "").strip() or not erechnung.laendercode(doc.get("kunde_land"))


def empfaenger_ergaenzen(doc):
	"""Fehlte die Anschrift beim Anlegen, gilt die inzwischen beim Kunden eingetragene (vor dem Festschreiben)."""
	if empfaenger_unvollstaendig(doc) and doc.kunde:
		kunde = frappe.get_doc("Kunde", doc.kunde)
		doc.update(kaeufer_felder(kunde))
		doc.rechnungsadresse = "\n".join(rechnungsadresse(kunde))


def rechnungsadresse(kunde):
	a = _adresse_des_kunden(kunde)
	zeilen = [kunde.kundenname]
	if a:
		land = a.land if (a.land or "").strip().upper() not in ("", "DE", "DEUTSCHLAND") else ""
		zeilen += [z for z in (a.strasse, " ".join(x for x in (a.plz, a.ort) if x), land) if z]
	return zeilen


def _steuer():
	"""Standard-Steuerschlüssel (erstmal Inland 19 %). Fehlt er, gilt 19 % ohne Schlüssel."""
	r = frappe.db.get_value("Steuerschluessel", {"standard": 1, "aktiv": 1}, ["name", "satz"], as_dict=True)
	return (r.name, r.satz) if r else (None, STEUERSATZ_STANDARD)


def _serien_text(von, bis, stellen, schon, menge):
	"""Seriennummern des berechneten Teils eines Lieferscheinpostens: die Nummern nach den schon berechneten."""
	if not von:
		return ""
	a = von + schon
	b = a + menge - 1
	return formatiert(a, stellen) if a == b else f"{formatiert(a, stellen)}–{formatiert(b, stellen)}"


@frappe.whitelist(methods=["POST"])
def anlegen(auftrag, art, mengen=None, rechnungsdatum=None, bemerkung="", bank_iban=""):
	"""Legt einen Rechnungsentwurf aus einem Auftrag an.

	art "Gesamtrechnung": alles, was noch nicht berechnet ist (Bestellmenge minus schon berechnet).
	art "Teilrechnung": `mengen` = [{ lieferschein, auftragsposition, menge }], höchstens die noch nicht berechnete Menge je Lieferscheinposition.
	Sonderkosten kommen in die erste Rechnung zur Position, vollständig."""
	nur_cnc()
	if isinstance(mengen, str):
		mengen = frappe.parse_json(mengen)
	if art not in ("Gesamtrechnung", "Teilrechnung"):
		frappe.throw(_("Die Art der Rechnung ist Gesamtrechnung oder Teilrechnung."))
	auf = frappe.get_doc("Auftrag", auftrag)
	if auf.status == "Storniert":
		frappe.throw(_("Ein stornierter Auftrag lässt sich nicht berechnen."))
	kunde = frappe.get_doc("Kunde", auf.kunde)
	firma = firma_ui()

	berechnet = abrechnung.berechnet_je_position(auf.name)
	je_ls = abrechnung.berechnet_je_lieferscheinposition(auf.name)
	belegt = abrechnung.sonderkosten_in_rechnung(auf.name)
	ls_rows = _lieferstand(auf.name)
	frei = {}
	for r in ls_rows:
		k = (r.lieferschein, r.pos_key)
		f = frei.setdefault(k, {"frei": 0, "schon": je_ls.get(k, 0), "von": r.serien_von, "bis": r.serien_bis, "stellen": r.serien_stellen or STANDARD_STELLEN, "datum": _ls_datum(r)})
		f["frei"] += r.menge
	for k, f in frei.items():
		f["frei"] = max(0, f["frei"] - f["schon"])

	# Wie viel je Auftragsposition, aus welchen Lieferscheinen: [(lieferschein, menge)]
	wahl = {}
	rest_ungeliefert = {}
	if art == "Gesamtrechnung":
		for p in auf.positionen:
			offen = p.menge - berechnet.get(p.position_key, {}).get("menge", 0)
			if offen <= 0:
				continue
			freie = [((ls, key), f["frei"]) for (ls, key), f in frei.items() if key == p.position_key]
			zugeteilt, rest = zuteilen(offen, freie)
			wahl[p.position_key] = [(k[0], n) for k, n in zugeteilt]
			rest_ungeliefert[p.position_key] = rest
	else:
		if not mengen:
			frappe.throw(_("Bitte die Mengen aus den Lieferscheinen wählen."))
		for m in mengen:
			menge = int(m.get("menge") or 0)
			if menge <= 0:
				continue
			k = (m.get("lieferschein"), m.get("auftragsposition"))
			if k not in frei:
				frappe.throw(_("Die Position gibt es im Lieferschein {0} nicht.").format(m.get("lieferschein")))
			if menge > frei[k]["frei"]:
				frappe.throw(_("Aus {0} sind nur noch {1} Stück zu berechnen.").format(m.get("lieferschein"), frei[k]["frei"]))
			frei[k]["frei"] -= menge
			wahl.setdefault(k[1], []).append((k[0], menge))
		for key, refs in wahl.items():
			p = next(x for x in auf.positionen if x.position_key == key)
			if sum(n for _ls, n in refs) > p.menge - berechnet.get(key, {}).get("menge", 0):
				frappe.throw(_("Von {0} ist schon mehr berechnet, als bestellt wurde.").format(p.bezeichnung or p.teilenummer))
			rest_ungeliefert[key] = 0
	if not wahl:
		frappe.throw(_("Es gibt nichts zu berechnen."))

	doc = frappe.new_doc("Rechnung")
	doc.kunde = auf.kunde
	doc.auftrag = auf.name
	doc.art = art
	doc.status = "Entwurf"
	doc.rechnungsdatum = getdate(rechnungsdatum or today())
	doc.zahlungsziel_tage = kunde.zahlungsziel_tage or firma["zahlungszielTage"]
	doc.kundenbestellnr = auf.kundenbestellnr or ""
	doc.rechnungsadresse = "\n".join(rechnungsadresse(kunde))
	doc.kunde_ust_id = kunde.ust_id or ""
	doc.leitweg_id = kunde.leitweg_id or ""
	doc.update(kaeufer_felder(kunde))
	doc.einleitung = firma["rechnungText"]
	doc.bemerkung = (bemerkung or "").strip()
	doc.bank_iban = iban_kurz((bank_waehlen(firma["banken"], bank_iban or kunde.get("bank_iban")) or {}).get("iban"))
	schluessel, satz = _steuer()
	doc.steuerschluessel = schluessel
	doc.steuersatz = satz

	nr = 0
	daten = []
	netto_zeilen = []
	for p in auf.positionen:
		if p.position_key not in wahl:
			continue
		nr += 1
		refs = wahl[p.position_key]
		menge = sum(n for _ls, n in refs) if art == "Teilrechnung" else (p.menge - berechnet.get(p.position_key, {}).get("menge", 0))
		lieferungen = [{"lieferschein": ls, "menge": n} for ls, n in refs]
		rest = rest_ungeliefert.get(p.position_key, 0)
		text = _lieferungen_text(lieferungen, rest, {ls: frei[(ls, p.position_key)]["datum"] for ls, _n in refs})
		serien = []
		for ls, n in refs:
			f = frei[(ls, p.position_key)]
			s = _serien_text(f["von"], f["bis"], f["stellen"], f["schon"], n)
			f["schon"] += n
			if s:
				serien.append(s)
			daten.append(f["datum"])
		netto = zeilenbetrag(menge, p.einzelpreis)
		netto_zeilen.append(netto)
		doc.append("positionen", {
			"zeilen_id": str(nr), "art": "Bauteil", "bauteil": p.bauteil or None, "teilenummer": p.teilenummer, "bezeichnung": p.bezeichnung,
			"zeichnungsnr": p.zeichnungsnr, "menge": menge, "einheit": "Stk", "einzelpreis": p.einzelpreis or 0, "netto": netto,
			"auftragsposition_key": p.position_key, "lieferungen": json.dumps(lieferungen), "lieferungen_text": text, "serien_text": ", ".join(serien),
		})
		# Sonderkosten: in der ersten Rechnung zur Position vollständig, danach nicht mehr
		k = 0
		for kz in auf.kosten:
			if kz.position_key != p.position_key or kz.name in belegt:
				continue
			k += 1
			netto_zeilen.append(r2(kz.betrag))
			doc.append("positionen", {
				"zeilen_id": f"{nr}.{k}", "art": "Sonderkosten", "bezeichnung": f"{kz.bezeichnung} ({p.bezeichnung})", "menge": 1, "einheit": "pauschal",
				"einzelpreis": kz.betrag or 0, "netto": r2(kz.betrag), "auftragsposition_key": p.position_key, "auftragskosten_name": kz.name,
			})
	_leistung_setzen(doc, daten)
	doc.netto, doc.steuerbetrag, doc.brutto = summen(netto_zeilen, satz)
	doc.bezahlt = 0
	doc.offen = doc.brutto
	doc.faellig_am = faellig_am(doc.rechnungsdatum, doc.zahlungsziel_tage)
	doc.insert()
	return rechnung_ui(doc)


def _geladen(id):
	doc = frappe.get_doc("Rechnung", id)
	doc.check_permission("write")
	return doc


def _leistung_setzen(doc, tage):
	"""Leistungsdatum aus den Lieferscheinen. Ohne Lieferung gibt es keins; dann steht der voraussichtliche Termin aus dem
	Auftrag als Text auf der Rechnung, oder das von Hand eingetragene Datum gilt. True, wenn sich etwas änderte."""
	vorher = (str(doc.leistung_von or ""), str(doc.leistung_bis or ""), doc.get("leistung_text") or "", str(doc.get("leistung_termin") or ""))
	doc.leistung_text, doc.leistung_termin = "", None
	if tage:
		doc.leistung_von, doc.leistung_bis = getdate(min(tage)), getdate(max(tage))
	elif not doc.leistung_von:
		keys = {p.auftragsposition_key for p in doc.positionen if p.art == "Bauteil"}
		termine = [getdate(t) for k, t in frappe.get_all("Auftragsposition", filters={"parent": doc.auftrag, "parenttype": "Auftrag"}, fields=["position_key", "liefertermin"], as_list=True) if k in keys and t]
		doc.leistung_bis = None
		if termine:
			doc.leistung_termin = max(termine)
			doc.leistung_text = f"noch nicht geliefert, voraussichtlich {_datum_de(min(termine))}" + (f" bis {_datum_de(max(termine))}" if min(termine) != max(termine) else "")
	return vorher != (str(doc.leistung_von or ""), str(doc.leistung_bis or ""), doc.leistung_text, str(doc.leistung_termin or ""))


def lieferungen_auffrischen(doc):
	"""Gesamtrechnung im Entwurf: was seit dem Anlegen geliefert wurde, den Positionen zuordnen (Lieferschein mit Datum,
	Seriennummern, Leistungsdatum). So zeigt die Rechnung, wann und womit die Teile verschickt wurden. True, wenn sich etwas änderte."""
	if doc.art != "Gesamtrechnung" or doc.status != "Entwurf":
		return False
	je_ls = abrechnung.berechnet_je_lieferscheinposition(doc.auftrag)  # enthält diesen Entwurf schon
	frei = {}
	for r in _lieferstand(doc.auftrag):
		k = (r.lieferschein, r.pos_key)
		f = frei.setdefault(k, {"frei": 0, "schon": je_ls.get(k, 0), "von": r.serien_von, "bis": r.serien_bis, "stellen": r.serien_stellen or STANDARD_STELLEN, "datum": _ls_datum(r)})
		f["frei"] += r.menge
	for f in frei.values():
		f["frei"] = max(0, f["frei"] - f["schon"])
	daten = {ls: f["datum"] for (ls, _k), f in frei.items()}
	geaendert = False
	tage = []
	von_hand = bool(doc.leistung_von) and not any(_refs(p) for p in doc.positionen) and not any(f["frei"] for f in frei.values())
	for p in doc.positionen:
		if p.art != "Bauteil":
			continue
		refs = _refs(p)
		rest = (p.menge or 0) - sum(int(x.get("menge") or 0) for x in refs)
		if rest > 0:
			freie = [(k, f["frei"]) for k, f in frei.items() if k[1] == p.auftragsposition_key]
			zugeteilt, rest = zuteilen(rest, freie)
			if zugeteilt:
				serien = [s for s in (p.serien_text or "").split(", ") if s]
				for k, n in zugeteilt:
					f = frei[k]
					s = _serien_text(f["von"], f["bis"], f["stellen"], f["schon"], n)
					f["schon"] += n
					f["frei"] -= n
					if s:
						serien.append(s)
					vorhanden = next((x for x in refs if x["lieferschein"] == k[0]), None)
					if vorhanden:
						vorhanden["menge"] = int(vorhanden.get("menge") or 0) + n
					else:
						refs.append({"lieferschein": k[0], "menge": n})
				p.lieferungen = json.dumps(refs)
				p.serien_text = ", ".join(serien)
				geaendert = True
		text = _lieferungen_text(refs, rest, daten)
		if von_hand and not refs:
			text = ""  # das Leistungsdatum steht oben, einen Lieferschein gibt es nicht
		if text != (p.lieferungen_text or ""):
			p.lieferungen_text = text
			geaendert = True
		tage += [daten[x["lieferschein"]] for x in refs if daten.get(x["lieferschein"])]
	return _leistung_setzen(doc, tage) or geaendert


@frappe.whitelist(methods=["POST"])
def speichern(id, felder):
	"""Ändert einen Entwurf: Rechnungsdatum, Zahlungsziel, Bestellnummer, Einleitung, Bemerkung. Die Positionen ändert man nicht, dafür neu anlegen."""
	nur_cnc()
	if isinstance(felder, str):
		felder = frappe.parse_json(felder)
	doc = _geladen(id)
	if doc.status != "Entwurf":
		frappe.throw(_("Nur ein Entwurf lässt sich ändern."))
	if felder.get("rechnungsdatum"):
		doc.rechnungsdatum = getdate(felder["rechnungsdatum"])
	if "zahlungszielTage" in felder:
		doc.zahlungsziel_tage = max(0, int(felder["zahlungszielTage"] or 0))
	for ui, feld in (("kundenbestellnr", "kundenbestellnr"), ("einleitung", "einleitung"), ("bemerkung", "bemerkung")):
		if ui in felder:
			doc.set(feld, (felder[ui] or "").strip())
	if "bankIban" in felder:
		bank = bank_waehlen(firma_ui()["banken"], felder["bankIban"])
		if felder["bankIban"] and (not bank or iban_kurz(bank["iban"]) != iban_kurz(felder["bankIban"])):
			frappe.throw(_("Diese Bankverbindung gibt es in den Firmendaten nicht."))
		doc.bank_iban = iban_kurz((bank or {}).get("iban"))
	if "leistungsdatum" in felder and not any(_refs(p) for p in doc.positionen):
		tag = getdate(felder["leistungsdatum"]) if felder["leistungsdatum"] else None
		if tag and tag > getdate(today()):
			frappe.throw(_("Das Leistungsdatum liegt in der Zukunft. Ist noch nicht geliefert, bitte leer lassen; dann steht der Liefertermin aus dem Auftrag auf der Rechnung."))
		doc.leistung_von = doc.leistung_bis = tag
	doc.faellig_am = faellig_am(doc.rechnungsdatum, doc.zahlungsziel_tage)
	lieferungen_auffrischen(doc)
	doc.save()
	return rechnung_ui(doc)


@frappe.whitelist(methods=["POST"])
def verwerfen(id):
	"""Löscht einen Entwurf. Festgeschriebene Rechnungen lassen sich nur stornieren."""
	nur_cnc()
	doc = _geladen(id)
	if doc.status != "Entwurf":
		frappe.throw(_("Nur ein Entwurf lässt sich verwerfen."))
	frappe.delete_doc("Rechnung", id)
	return {"id": id}


# ------------------------------------------------------------------ Festschreiben und Storno
def _festgeschrieben_menge(auftrag, key, ausser):
	return int(frappe.db.sql(
		"""select coalesce(sum(rp.menge), 0) from `tabRechnungsposition` rp join `tabRechnung` r on r.name = rp.parent
		where r.auftrag = %s and rp.auftragsposition_key = %s and rp.art = 'Bauteil' and r.name != %s
		and r.art != 'Storno' and r.status in ('Offen', 'Teilbezahlt', 'Bezahlt')""",
		(auftrag, key, ausser),
	)[0][0])


def _hash_inhalt(d):
	return inhalt_hash({
		"nummer": d.rechnungsnummer, "art": d.art, "kunde": d.kunde, "auftrag": d.auftrag, "datum": str(d.rechnungsdatum), "adresse": d.rechnungsadresse,
		"faellig": str(d.faellig_am), "steuersatz": d.steuersatz, "netto": d.netto, "steuer": d.steuerbetrag, "brutto": d.brutto,
		# der Hinweis zur Position nur, wenn es einen gibt (die Prüfsumme älterer Rechnungen bleibt gleich)
		"positionen": [[p.zeilen_id, p.art, p.bezeichnung, p.menge, p.einzelpreis, p.netto, p.lieferungen_text, p.serien_text] + ([p.hinweis] if p.get("hinweis") else []) for p in d.positionen],
		"firma": d.firma_snapshot,
		**({"leistung": d.leistung_text} if d.get("leistung_text") else {}),
	})


def _zahlungshinweis(firma, nummer, doc):
	"""Bis wann auf welches Konto: das an der Rechnung gewählte (Vorgabe vom Kunden), sonst die erste Bank."""
	faellig = doc.faellig_am or (faellig_am(doc.rechnungsdatum, doc.zahlungsziel_tage) if doc.rechnungsdatum else None)
	return zahlungshinweis(bank_waehlen(firma["banken"], doc.get("bank_iban")), nummer, faellig, doc.brutto)


def _erechnung(doc):
	"""E-Rechnung (PDF/A-3 mit ZUGFeRD) zur festgeschriebenen Rechnung ablegen; ein Fehler hält das Festschreiben nicht auf."""
	from cnc_one.api import erechnung as ablage

	ablage.erzeugen_sicher(doc)


def _anhalten(punkte, trotzdem):
	stopp = [p["text"] for p in punkte if p["stopp"]]
	if stopp and not frappe.utils.cint(trotzdem):
		frappe.throw("<br>".join(stopp), title=_("Bitte zuerst klären"))


@frappe.whitelist(methods=["POST"])
def festschreiben(id, trotzdem=0):
	"""Schreibt den Entwurf fest: lückenlose Rechnungsnummer, Rechnungsdatum heute, Firmendaten als Snapshot, Prüfsumme.
	Fehlt etwas Wichtiges (z. B. PLZ des Kunden, dann gäbe es keine E-Rechnung), hält es an, bis `trotzdem` gesetzt ist.
	Danach ist die Rechnung unveränderlich, Korrektur nur per Storno."""
	frappe.only_for(BUCHHALTUNG)
	doc = _geladen(id)
	if doc.status != "Entwurf":
		frappe.throw(_("Nur ein Entwurf lässt sich festschreiben."))
	if not doc.positionen:
		frappe.throw(_("Die Rechnung hat keine Positionen."))
	bestellt = {p.position_key: p.menge for p in frappe.get_doc("Auftrag", doc.auftrag).positionen}
	for z in doc.positionen:
		if z.art == "Bauteil":
			if _festgeschrieben_menge(doc.auftrag, z.auftragsposition_key, doc.name) + z.menge > bestellt.get(z.auftragsposition_key, 0):
				frappe.throw(_("Von {0} ist inzwischen mehr berechnet, als bestellt wurde. Bitte den Entwurf verwerfen und neu anlegen.").format(z.bezeichnung))
		elif z.auftragskosten_name:
			schon = frappe.db.get_value("Auftragskosten", z.auftragskosten_name, "abgerechnet_in")
			if schon and schon != doc.name:
				frappe.throw(_("Die Sonderkosten {0} sind schon in {1} abgerechnet.").format(z.bezeichnung, schon))
	empfaenger_ergaenzen(doc)
	lieferungen_auffrischen(doc)
	_anhalten(_pruefung(doc), trotzdem)
	daten = _ls_daten([x["lieferschein"] for p in doc.positionen for x in _refs(p)])
	for z in doc.positionen:
		z.lieferungen_text = _mit_datum(z.lieferungen_text, daten) if z.lieferungen_text else z.lieferungen_text
	firma = firma_ui()
	heute = getdate(today())
	doc.rechnungsdatum = heute
	doc.faellig_am = faellig_am(heute, doc.zahlungsziel_tage)
	doc.rechnungsnummer = nummernkreis.rechnungsnummer(heute.year)
	doc.firma_snapshot = json.dumps(firma, ensure_ascii=False)
	doc.zahlungshinweis = _zahlungshinweis(firma, doc.rechnungsnummer, doc)
	doc.fusstext = firma["rechnungFusstext"]
	doc.status = "Offen"
	doc.festgeschrieben_am = now_datetime()
	doc.festgeschrieben_von = frappe.session.user
	doc.inhalt_hash = _hash_inhalt(doc)
	doc.flags.festschreiben = True
	doc.save()
	for z in doc.positionen:
		if z.art == "Sonderkosten" and z.auftragskosten_name:
			frappe.db.set_value("Auftragskosten", z.auftragskosten_name, "abgerechnet_in", doc.name, update_modified=False)
	_erechnung(doc)
	return rechnung_ui(frappe.get_doc("Rechnung", doc.name))


@frappe.whitelist(methods=["POST"])
def stornieren(id, grund, trotzdem=0):
	"""Auch die Stornorechnung muss eine E-Rechnung sein; fehlen Angaben dafür, hält es an, bis `trotzdem` gesetzt ist.
	Storniert eine festgeschriebene Rechnung mit einer Stornorechnung (Gutschrift, eigene Nummer, negative Beträge).
	Die berechneten Mengen und Sonderkosten sind danach im Auftrag wieder frei, offene Mahnungen werden zurückgezogen."""
	frappe.only_for(BUCHHALTUNG)
	if not (grund or "").strip():
		frappe.throw(_("Bitte einen Grund für die Stornierung angeben."))
	orig = _geladen(id)
	if orig.status not in FESTGESCHRIEBEN:
		frappe.throw(_("Nur eine festgeschriebene Rechnung lässt sich stornieren."))
	from cnc_one.api.erechnung import pruefung

	_anhalten(pruefung(orig, storno=True), trotzdem)
	heute = getdate(today())
	s = frappe.new_doc("Rechnung")
	for f in ("kunde", "auftrag", "kundenbestellnr", "rechnungsadresse", "kunde_ust_id", "leitweg_id", "kunde_email", "kunde_strasse", "kunde_plz", "kunde_ort", "kunde_land",
	"steuerschluessel", "steuersatz", "firma_snapshot", "fusstext"):
		s.set(f, orig.get(f))
	s.art = "Storno"
	s.status = "Gutschrift"
	s.storno_zu = orig.name
	s.storno_grund = grund.strip()
	s.rechnungsdatum = heute
	# das Leistungsdatum ist das der stornierten Rechnung, nicht der Tag des Stornos
	s.leistung_von, s.leistung_bis, s.leistung_text = orig.leistung_von, orig.leistung_bis, orig.get("leistung_text")
	empfaenger_ergaenzen(s)
	s.zahlungsziel_tage = 0
	s.faellig_am = heute
	s.einleitung = f"Stornorechnung zur Rechnung {orig.rechnungsnummer} vom {orig.rechnungsdatum.strftime('%d.%m.%Y')}. Grund: {grund.strip()}"
	for z in orig.positionen:
		s.append("positionen", {
			"zeilen_id": z.zeilen_id, "art": z.art, "bauteil": z.bauteil, "teilenummer": z.teilenummer, "bezeichnung": z.bezeichnung, "zeichnungsnr": z.zeichnungsnr,
			"menge": -(z.menge or 0), "einheit": z.einheit, "einzelpreis": z.einzelpreis, "netto": -(z.netto or 0),
			"lieferungen_text": z.lieferungen_text, "serien_text": z.serien_text, "hinweis": z.get("hinweis"),
		})
	s.netto, s.steuerbetrag, s.brutto = -orig.netto, -orig.steuerbetrag, -orig.brutto
	s.bezahlt = 0
	s.offen = 0
	s.rechnungsnummer = nummernkreis.rechnungsnummer(heute.year)
	s.festgeschrieben_am = now_datetime()
	s.festgeschrieben_von = frappe.session.user
	s.zahlungshinweis = ""
	s.inhalt_hash = _hash_inhalt(s)
	s.flags.festschreiben = True
	s.insert()
	frappe.db.set_value("Rechnung", orig.name, {"status": "Storniert", "storniert_durch": s.name, "offen": 0}, update_modified=True)
	for z in orig.positionen:
		if z.art == "Sonderkosten" and z.auftragskosten_name:
			frappe.db.set_value("Auftragskosten", z.auftragskosten_name, "abgerechnet_in", None, update_modified=False)
	for m in frappe.get_all("Mahnung", filters={"rechnung": orig.name, "status": ["in", ["Angelegt", "Versendet"]]}, pluck="name"):
		frappe.db.set_value("Mahnung", m, "status", "Zurückgezogen", update_modified=False)
	_erechnung(s)
	return {"storno": rechnung_ui(frappe.get_doc("Rechnung", s.name)), "original": rechnung_ui(frappe.get_doc("Rechnung", orig.name))}


# ------------------------------------------------------------------ Zahlungen
def zahlungsstand(name):
	"""Bezahlt, offen und Status der Rechnung aus den (nicht stornierten) Zahlungen neu berechnen."""
	d = frappe.get_doc("Rechnung", name)
	if d.status not in FESTGESCHRIEBEN:
		return d
	bezahlt = r2(frappe.db.sql("select coalesce(sum(betrag), 0) from `tabZahlung` where rechnung = %s and storniert = 0", (name,))[0][0])
	offen = r2((d.brutto or 0) - bezahlt)
	status = "Bezahlt" if offen <= 0 else "Teilbezahlt" if bezahlt > 0 else "Offen"
	frappe.db.set_value("Rechnung", name, {"bezahlt": bezahlt, "offen": max(0, offen), "status": status}, update_modified=False)
	if status == "Bezahlt":
		for m in frappe.get_all("Mahnung", filters={"rechnung": name, "status": ["in", ["Angelegt", "Versendet"]]}, pluck="name"):
			frappe.db.set_value("Mahnung", m, "status", "Erledigt", update_modified=False)
	return frappe.get_doc("Rechnung", name)


@frappe.whitelist(methods=["POST"])
def zahlung_erfassen(rechnung, betrag, zahlungsdatum=None, referenz="", konto=""):
	"""Erfasst einen Zahlungseingang (auch Teilzahlung)."""
	frappe.only_for(BUCHHALTUNG)
	d = frappe.get_doc("Rechnung", rechnung)
	if d.status not in ("Offen", "Teilbezahlt"):
		frappe.throw(_("Für diese Rechnung lässt sich keine Zahlung erfassen."))
	betrag = r2(betrag)
	if betrag <= 0:
		frappe.throw(_("Der Betrag muss größer als null sein."))
	if betrag > r2(d.offen) + 0.004:
		frappe.throw(_("Der Betrag {0} ist höher als der offene Betrag {1}.").format(betrag, d.offen))
	z = frappe.new_doc("Zahlung")
	z.rechnung = d.name
	z.betrag = betrag
	z.datum = getdate(zahlungsdatum or today())
	z.referenz = (referenz or "").strip()
	z.konto = (konto or "").strip()
	z.benutzer = frappe.session.user
	z.insert()
	return rechnung_ui(zahlungsstand(d.name))


@frappe.whitelist(methods=["POST"])
def zahlung_stornieren(id, grund):
	"""Storniert eine erfasste Zahlung (z. B. falsch zugeordnet). Sie bleibt mit Grund sichtbar."""
	frappe.only_for(BUCHHALTUNG)
	if not (grund or "").strip():
		frappe.throw(_("Bitte einen Grund angeben."))
	z = frappe.get_doc("Zahlung", id)
	if z.storniert:
		frappe.throw(_("Die Zahlung ist schon storniert."))
	frappe.db.set_value("Zahlung", z.name, {"storniert": 1, "storno_grund": grund.strip()}, update_modified=True)
	return rechnung_ui(zahlungsstand(z.rechnung))
