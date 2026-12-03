"""Startseite (Home): jeder Benutzer stellt sich seine Fenster selbst zusammen (Kennzahlen, Anfragen, Checklisten,
Liefertermine …). Die Anordnung wird je Benutzer gespeichert; die Daten kommen gebündelt mit einem Aufruf.

Beträge sehen nur Rollen mit Preisrecht (Admin, Vertrieb, Buchhaltung) — wie in der Fertigung ohne Preise.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from cnc_one.api.mail import offene_anfragen
from cnc_one.api.stamm import nur_cnc

PREIS_ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Buchhaltung", "System Manager")
LAYOUT_SCHLUESSEL = "cnc_one_home_layout"
# Fenster, die es gibt (die Oberfläche kennt dieselben); Größe in Spalten (von 12) und Zeilen
TYPEN = ("kennzahlen", "anfragen", "checkliste", "liefertermine", "fertigung", "lieferanten", "rechnungen", "schnellzugriff", "notiz", "diagramm")
MAX_FENSTER = 40
# Raster: 24 Spalten, Zeilen zu 40 px (feiner als das erste Raster mit 12 Spalten und 84-px-Zeilen; „r“ merkt das Raster)
RASTER = 24
MAX_HOEHE = 40


def preise_sichtbar():
	return bool(set(frappe.get_roles()) & set(PREIS_ROLLEN))


# ----------------------------------------------------------------- Anordnung je Benutzer
def layout_bereinigt(layout):
	"""Nur bekannte Fenster mit gültiger Größe; Einstellungen je Fenster als kleines JSON."""
	if isinstance(layout, str):
		layout = json.loads(layout or "[]")
	if not isinstance(layout, list):
		frappe.throw(_("Ungültige Anordnung."))
	out, ids = [], set()
	for f in layout[:MAX_FENSTER]:
		if not isinstance(f, dict) or f.get("typ") not in TYPEN:
			continue
		fid = str(f.get("id") or "")[:40] or frappe.generate_hash(length=8)
		if fid in ids:
			continue
		ids.add(fid)
		opt = f.get("opt") if isinstance(f.get("opt"), dict) else {}
		if len(json.dumps(opt)) > 8000:
			frappe.throw(_("Die Einstellungen eines Fensters sind zu groß."))
		b, h = int(f.get("b") or 0), int(f.get("h") or 0)
		if f.get("r") != RASTER and (b or h):  # altes Raster (12 Spalten, hohe Zeilen) umrechnen
			b, h = b * 2, round(h * 2.5)
		out.append({
			"id": fid, "typ": f["typ"], "b": min(RASTER, max(2, b or 8)), "h": min(MAX_HOEHE, max(2, h or 8)), "opt": opt, "r": RASTER,
		})
	return out


@frappe.whitelist(methods=["POST"])
def layout():
	nur_cnc()
	roh = frappe.defaults.get_user_default(LAYOUT_SCHLUESSEL)
	try:
		return layout_bereinigt(roh) if roh else None  # None: die Oberfläche nimmt den Vorschlag für die Rolle
	except Exception:
		return None


@frappe.whitelist(methods=["POST"])
def layout_speichern(layout):
	nur_cnc()
	sauber = layout_bereinigt(layout)
	frappe.defaults.set_user_default(LAYOUT_SCHLUESSEL, json.dumps(sauber, ensure_ascii=False))
	return sauber


@frappe.whitelist(methods=["POST"])
def layout_zuruecksetzen():
	nur_cnc()
	frappe.defaults.clear_user_default(LAYOUT_SCHLUESSEL)
	return None


# ----------------------------------------------------------------- Daten je Fenster
def kennzahlen(preise):
	heute = getdate(nowdate())
	monat_start = heute.replace(day=1)
	offen = offene_anfragen()
	fb = frappe.db.sql(
		"""select status, count(*) n, sum(case when ifnull(fertig_bis, termin) < %s then 1 else 0 end) ueberfaellig
		from `tabFertigungsbauteil` where status != 'Fertig' group by status""",
		heute, as_dict=True,
	)
	k = {
		"anfragenNeu": sum(1 for x in offen if x["stufe"] == "neu"),
		"anfragenInArbeit": sum(1 for x in offen if x["stufe"] == "inArbeit"),
		"fertigungLaeuft": sum(x.n for x in fb if x.status == "In Fertigung"),
		"fertigungOffen": sum(x.n for x in fb if x.status == "Offen"),
		"fertigungUeberfaellig": int(sum(x.ueberfaellig or 0 for x in fb)),
		"auftraegeOffen": frappe.db.count("Auftrag", {"status": ["in", ["Offen", "In Fertigung"]]}),
		"angeboteOffen": frappe.db.count("Angebot", {"status": "Gesendet"}),
		"lieferantenAntworten": frappe.db.count("Lieferantenanfrage", {"neue_antwort": 1}),
	}
	if preise:
		summe = lambda sql, *a: float(frappe.db.sql(sql, a)[0][0] or 0)  # noqa: E731
		k.update({
			"angeboteOffenWert": summe("select sum(netto) from `tabAngebot` where status = 'Gesendet'"),
			"auftragsbestand": summe("select sum(netto) from `tabAuftrag` where status in ('Offen', 'In Fertigung')"),
			"rechnungenOffen": summe("select sum(offen) from `tabRechnung` where status in ('Offen', 'Teilbezahlt')"),
			"rechnungenUeberfaellig": summe("select sum(offen) from `tabRechnung` where status in ('Offen', 'Teilbezahlt') and faellig_am < %s", heute),
			"umsatzMonat": summe("select sum(netto) from `tabRechnung` where status not in ('Entwurf', 'Storniert') and art != 'Storno' and rechnungsdatum >= %s", monat_start),
		})
	return k


RANG_STATUS = {"In Fertigung": 0, "Offen": 1}
RANG_PRIO = {"Eilig": 0, "Hoch": 1}


def _nach_termin(zeilen):
	"""Läuft vor offen, Eilig vor Hoch vor Normal, dann der früheste Termin (Fertig bis, sonst Liefertermin)."""
	return sorted(zeilen, key=lambda d: (RANG_STATUS.get(d.status, 2), RANG_PRIO.get(d.prioritaet, 2), str(d.fertig_bis or d.termin or "9999")))


def _bild_fb(d):
	"""Vorschaubild eines Fertigungsbauteils wie in der Fertigung: Bauteil in der Revision, sonst über die Auftragsposition."""
	from cnc_one.api import bauteil as bauteil_api

	try:
		return bauteil_api.bild(d.bauteil, d.revision) or bauteil_api.bild_zur_auftragsposition(d.auftrag, d.auftragsposition_key, d.bauteil) or ""
	except Exception:
		return ""


def checkliste():
	"""Fertigungsbauteile (noch nicht fertig) mit offenen Punkten der Checkliste, Pflichtpunkte zuerst."""
	from cnc_one.api.fertigung import _checkliste

	out = []
	for d in _nach_termin(frappe.get_all(
		"Fertigungsbauteil", filters={"status": ["!=", "Fertig"]},
		fields=["name", "auftrag", "auftragsposition_key", "bauteil", "revision", "material", "kunde_name", "bezeichnung", "teilenummer", "status", "prioritaet", "termin", "fertig_bis", "checkliste"],
		limit=300,
	)):
		punkte = [p for p in _checkliste(d) if not p.get("erledigt")]
		if not punkte:
			continue
		punkte.sort(key=lambda p: (not p.get("pflicht"),))
		out.append({
			"id": d.name, "auftragId": d.auftrag, "kundeName": d.kunde_name or "", "name": d.bezeichnung or "", "teilenummer": d.teilenummer or "",
			"status": d.status, "prioritaet": d.prioritaet, "fertigBis": str(d.fertig_bis or d.termin or ""),
			"material": d.material or "", "bauteilId": d.bauteil or "", "vorschaubild": _bild_fb(d),
			"offen": [{"id": p["id"], "text": p.get("text", ""), "pflicht": bool(p.get("pflicht"))} for p in punkte],
		})
	return out


def liefertermine(tage=21):
	"""Offene Auftragspositionen mit Liefertermin bis in `tage` Tagen (überfällige immer), ohne vollständig gelieferte."""
	from cnc_one.api import bauteil as bauteil_api
	from cnc_one.logic.lieferung import geliefert_je_position

	bis = add_days(nowdate(), int(tage))
	zeilen = frappe.db.sql(
		"""select a.name auftrag, a.kunde_name, a.kundenbestellnr, a.angebot auftrag_angebot, p.position_key, p.bezeichnung, p.teilenummer, p.menge, p.liefertermin,
			p.bauteil, p.revision, p.material, p.angebot, p.angebot_position_key
		from `tabAuftragsposition` p join `tabAuftrag` a on a.name = p.parent
		where p.parenttype = 'Auftrag' and a.status in ('Offen', 'In Fertigung') and ifnull(p.entfallen, 0) = 0
			and p.liefertermin is not null and p.liefertermin <= %s
		order by p.liefertermin asc, a.name asc limit 300""",
		bis, as_dict=True,
	)
	geliefert, fb = {}, {}
	for z in zeilen:
		if z.auftrag not in geliefert:
			geliefert[z.auftrag] = geliefert_je_position(z.auftrag)
	if zeilen:
		for f in frappe.get_all("Fertigungsbauteil", filters={"auftrag": ["in", list(geliefert)]}, fields=["name", "auftrag", "auftragsposition_key", "status", "fertig_bis", "produziert"]):
			fb[(f.auftrag, f.auftragsposition_key)] = f
	out = []
	for z in zeilen:
		gel = geliefert[z.auftrag].get(z.position_key, {}).get("menge", 0)
		if gel >= (z.menge or 0):
			continue
		f = fb.get((z.auftrag, z.position_key))
		out.append({
			"auftragId": z.auftrag, "kundeName": z.kunde_name or "", "bestellnr": z.kundenbestellnr or "", "name": z.bezeichnung or "",
			"teilenummer": z.teilenummer or "", "menge": z.menge or 0, "geliefert": gel, "termin": str(z.liefertermin),
			"fertigungId": f.name if f else "", "fertigungStatus": f.status if f else "", "fertigBis": str(f.fertig_bis or "") if f else "",
			"produziert": (f.produziert or 0) if f else 0,
			"material": z.material or "", "bauteilId": z.bauteil or "",
			"vorschaubild": bauteil_api.bild(z.bauteil, z.revision, z.angebot or z.auftrag_angebot, z.angebot_position_key) or "",
		})
	return out


def fertigung():
	"""Was gerade läuft oder als Nächstes dran ist: Fertigungsbauteile in Fertigung, dann offene nach Termin."""
	return [
		{
			"id": d.name, "auftragId": d.auftrag, "kundeName": d.kunde_name or "", "name": d.bezeichnung or "", "teilenummer": d.teilenummer or "",
			"status": d.status, "prioritaet": d.prioritaet, "menge": d.menge or 0, "produziert": d.produziert or 0,
			"fertigBis": str(d.fertig_bis or d.termin or ""),
			"material": d.material or "", "bauteilId": d.bauteil or "", "vorschaubild": _bild_fb(d),
		}
		for d in _nach_termin(frappe.get_all(
			"Fertigungsbauteil", filters={"status": ["!=", "Fertig"]},
			fields=["name", "auftrag", "auftragsposition_key", "bauteil", "revision", "material", "kunde_name", "bezeichnung", "teilenummer", "status", "prioritaet", "menge", "produziert", "termin", "fertig_bis"],
			limit=300,
		))[:50]
	]


def lieferanten():
	"""Lieferantenanfragen mit neuer Antwort oder noch ohne Angebot (seit wann gesendet)."""
	return [
		{
			"id": d.name, "lieferant": d.lieferant or "", "art": d.art or "", "kundeName": d.kunde_name or "", "status": d.status,
			"neueAntwort": bool(d.neue_antwort), "versendetAm": str(d.versendet_am or ""), "vorgang": d.vorgang or d.name,
		}
		for d in frappe.get_all(
			"Lieferantenanfrage", filters={"status": ["in", ["Gesendet", "Angebot erhalten"]]},
			fields=["name", "lieferant", "art", "kunde_name", "status", "neue_antwort", "versendet_am", "vorgang"],
			order_by="neue_antwort desc, versendet_am asc", limit=50,
		)
		if d.neue_antwort or d.status == "Gesendet"
	]


def rechnungen():
	"""Offene Ausgangsrechnungen, überfällige zuerst."""
	return [
		{
			"id": d.name, "nummer": d.rechnungsnummer or d.name, "kundeName": d.kunde_name or "", "offen": d.offen or 0, "brutto": d.brutto or 0,
			"faellig": str(d.faellig_am or ""), "status": d.status,
		}
		for d in frappe.get_all(
			"Rechnung", filters={"status": ["in", ["Offen", "Teilbezahlt"]]},
			fields=["name", "rechnungsnummer", "kunde_name", "offen", "brutto", "faellig_am", "status"],
			order_by="faellig_am asc", limit=50,
		)
	]


# ----------------------------------------------------------------- Diagramme (frei baubar)
@frappe.whitelist(methods=["POST"])
def auswertung_schema():
	from cnc_one.logic import auswertung

	nur_cnc()
	return auswertung.schema(preise_sichtbar())


@frappe.whitelist(methods=["POST"])
def diagramme(defs):
	"""Mehrere Diagramme auf einmal: {id: defn} → {id: Ergebnis oder {fehler}}."""
	from cnc_one.logic import auswertung

	nur_cnc()
	if isinstance(defs, str):
		defs = json.loads(defs or "{}")
	out = {}
	for fid, defn in list((defs or {}).items())[:MAX_FENSTER]:
		try:
			out[fid] = auswertung.auswerten(defn, preise_sichtbar())
		except frappe.PermissionError:
			frappe.clear_messages()
			out[fid] = {"fehler": _("Dafür fehlt dir das Recht.")}
		except frappe.ValidationError as e:
			frappe.clear_messages()
			out[fid] = {"fehler": frappe.utils.strip_html(str(e))}
		except Exception:
			frappe.log_error(title="CNC One: Diagramm")
			out[fid] = {"fehler": _("Das Diagramm ließ sich nicht berechnen.")}
	return out


@frappe.whitelist(methods=["POST"])
def merkmal_werte(quelle, feld):
	from cnc_one.logic import auswertung

	nur_cnc()
	return auswertung.merkmal_werte(quelle, feld)


@frappe.whitelist(methods=["POST"])
def daten(typen=None, tage=21):
	"""Daten für die gewünschten Fenster: { typ: … }. Fenster ohne Recht oder ohne Daten fehlen einfach."""
	nur_cnc()
	if isinstance(typen, str):
		typen = json.loads(typen or "[]")
	typen = [t for t in (typen or TYPEN) if t in TYPEN]
	preise = preise_sichtbar()
	out = {"preise": preise}
	quellen = {
		"kennzahlen": lambda: kennzahlen(preise),
		"anfragen": offene_anfragen,
		"checkliste": checkliste,
		"liefertermine": lambda: liefertermine(min(120, max(1, int(tage or 21)))),
		"fertigung": fertigung,
		"lieferanten": lieferanten,
		"rechnungen": lambda: rechnungen() if preise else None,
	}
	for t in dict.fromkeys(typen):
		if t not in quellen:
			continue
		try:
			out[t] = quellen[t]()
		except frappe.PermissionError:
			out[t] = None
		except Exception:
			frappe.log_error(title=f"CNC One: Startseite {t}")
			out[t] = None
	return out
