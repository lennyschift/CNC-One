"""Klingel oben rechts: wichtige Meldungen an einem Ort (neue Anfragen, überfällige Termine, Antworten der Lieferanten,
fällige Prüfmittel, Fehler beim Mail-Abruf …) plus eigene Erinnerungen.

Die Meldungen werden bei jedem Aufruf aus den Daten berechnet (keine Kopie, die veralten kann). Was der Benutzer
abhakt, wird je Benutzer mit dem „Stand“ der Meldung gemerkt: ändert sich der Stand (z. B. eine weitere neue Anfrage,
ein neuer Fehler), kommt die Meldung wieder. „Später“ blendet sie bis zu einem Datum aus. Welche Arten jemand sehen
will, stellt jeder selbst ein.
"""

import hashlib
import json

import frappe
from frappe import _
from frappe.utils import add_days, getdate, nowdate

from cnc_one.api.stamm import nur_cnc

SCHLUESSEL = "cnc_one_meldungen"
MAX_JE_ART = 25
MAX_ERINNERUNGEN = 100
PREIS_ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Buchhaltung", "System Manager")

# Arten in der Reihenfolge der Anzeige; jeder Benutzer kann einzelne abschalten
ARTEN = [
	("erinnerung", "Eigene Erinnerungen", "was du dir selbst eingetragen hast"),
	("mailfehler", "Fehler beim Mail-Abruf", "Postfach für Anfragen oder Rechnungen nicht erreichbar"),
	("versand", "Mail nicht zugestellt", "Rückläufer oder vom Server abgelehnte Empfänger einer gesendeten Mail"),
	("anfragen", "Neue Anfragen", "Anfragen im Posteingang ohne Angebot"),
	("angebotsfrist", "Angebotsfrist", "Angebot muss bald raus (2 Tage vorher)"),
	("nachfassen", "Angebot nachfassen", "gesendetes Angebot ohne Auftrag, Frist aus den Mail-Einstellungen abgelaufen"),
	("nachgereicht", "Nachgeschickte Dateien", "Zeichnung oder Modell kam im Mail-Verlauf einer Anfrage nach"),
	("fertigung", "Fertigung überfällig", "Fertig-bis-Termin überschritten"),
	("lieferant", "Antworten der Lieferanten", "neue Antwort auf eine Lieferantenanfrage"),
	("eingangsrechnung", "Neue Eingangsrechnungen", "noch nicht geprüft"),
	("rechnung", "Rechnungen überfällig", "Zahlung des Kunden überfällig"),
	("pruefmittel", "Prüfmittel fällig", "nächste Prüfung/Kalibrierung in 14 Tagen oder überfällig"),
	("pruefbericht", "Prüfberichte offen", "Fertigungsbauteile, die einen Prüfbericht brauchen"),
]
ART_IDS = [a[0] for a in ARTEN]


# ----------------------------------------------------------------- Zustand je Benutzer
def _zustand():
	try:
		z = json.loads(frappe.defaults.get_user_default(SCHLUESSEL) or "{}")
	except Exception:
		z = {}
	if not isinstance(z, dict):
		z = {}
	z.setdefault("erledigt", {})  # key -> Stand beim Abhaken
	z.setdefault("spaeter", {})  # key -> Datum (ISO), bis dahin ausgeblendet
	z.setdefault("aus", [])  # abgeschaltete Arten
	z.setdefault("erinnerungen", [])
	return z


def _merken(z):
	frappe.defaults.set_user_default(SCHLUESSEL, json.dumps(z, ensure_ascii=False))


def _m(key, art, titel, text="", link="", datum="", stufe="hinweis", stand="", **mehr):
	return {"key": key, "art": art, "titel": titel, "text": text, "link": link, "datum": str(datum or ""), "stufe": stufe, "stand": str(stand), **mehr}


def _darf(doctype):
	try:
		return frappe.has_permission(doctype, "read")
	except Exception:
		return False


# ----------------------------------------------------------------- Regeln
def _erinnerungen(z, heute):
	out = []
	for e in z["erinnerungen"]:
		if e.get("datum") and e["datum"] > str(heute):
			continue  # erst ab dem Datum
		out.append(_m(f"erinnerung:{e['id']}", "erinnerung", e.get("text", ""), e.get("notiz", ""), e.get("link", ""), e.get("datum", ""), "wichtig", e.get("datum", ""), eigen=True))
	return out


def _mailfehler(heute):
	out = []
	for doctype, titel, link in (("Mail Einstellungen", "Anfragen-Postfach", "/stammdaten/mail"), ("Rechnungspostfach", "Rechnungspostfach", "/eingangsrechnungen")):
		try:
			fehler = frappe.db.get_single_value(doctype, "letzter_fehler")
		except Exception:
			continue
		if fehler:
			out.append(_m(f"mailfehler:{doctype}", "mailfehler", f"{titel}: Abruf fehlgeschlagen", fehler[:300], link, heute, "wichtig", hashlib.sha1(fehler.encode()).hexdigest()[:10]))
	return out


def _versand(heute):
	"""Gesendete Mails der letzten 30 Tage, die nicht (vollständig) ankamen."""
	from cnc_one.logic import versand

	if not _darf(versand.DOCTYPE):
		return []
	out = []
	for v in frappe.get_all(
		versand.DOCTYPE, filters={"status": ["in", list(versand.FEHLER)], "datum": [">=", add_days(heute, -30)]},
		fields=versand.FELDER, order_by="datum desc", limit=MAX_JE_ART,
	):
		u = versand.ui(v)
		wer = ", ".join(x["adresse"] for x in (u["rueckmeldung"] or u["abgelehnt"])) or u["empfaenger"]
		out.append(_m(
			f"versand:{v.name}", "versand", f"Mail {v.status.lower()}: {wer}"[:160],
			" · ".join(x for x in (u["betreff"], f"{u['bezugTitel']} {u['bezugName']}".strip()) if x),
			u["bezugLink"] or f"/versand?id={v.name}", str(v.rueckmeldung_datum or v.datum)[:10],
			"hinweis" if v.status == "Verzögert" else "wichtig", v.status,
		))
	return out


def _nachfassen(heute):
	"""Gesendete Angebote ohne Auftrag, deren Versand (oder letztes Nachfassen) länger als die eingestellte Frist her ist.
	Nur die letzten 180 Tage; abgehakt bleibt eine Meldung weg, bis wieder nachgefasst wurde (Zähler im Schlüssel)."""
	from frappe.utils import format_date

	from cnc_one.api.mail import nachfass_tage

	if not _darf("Angebot"):
		return []
	tage = nachfass_tage()
	zeilen = frappe.db.sql("""select a.name, a.kunde_name, a.projekt, a.versandt_am, a.nachgefasst_am, a.nachfass_anzahl from `tabAngebot` a
		where a.status = 'Gesendet' and ifnull(a.ersetzt_durch, '') = '' and a.versandt_am >= %(seit)s
			and date(coalesce(a.nachgefasst_am, a.versandt_am)) <= %(grenze)s
			and not exists (select 1 from `tabAuftrag` x where x.angebot = a.name and x.status != 'Storniert')
			and not exists (select 1 from `tabAuftragsposition` p join `tabAuftrag` y on y.name = p.parent
				where p.angebot = a.name and y.status != 'Storniert')
		order by a.versandt_am limit %(n)s""", {"seit": add_days(heute, -180), "grenze": add_days(heute, -tage), "n": MAX_JE_ART}, as_dict=True)
	out = []
	for a in zeilen:
		text = f"gesendet am {format_date(a.versandt_am, 'dd.MM.yyyy')}"
		if a.nachgefasst_am:
			text += f", zuletzt nachgefasst am {format_date(a.nachgefasst_am, 'dd.MM.yyyy')}"
		if a.projekt:
			text += f" · {a.projekt}"
		out.append(_m(
			f"nachfassen:{a.name}:{a.nachfass_anzahl or 0}", "nachfassen", f"Angebot {a.name} nachfassen: {a.kunde_name or ''}".strip(": ")[:160],
			text, f"/angebote/{a.name}?nachfassen=1", str(a.nachgefasst_am or a.versandt_am)[:10],
		))
	return out


def _anfragen(heute):
	from cnc_one.api.mail import offene_anfragen

	offen = offene_anfragen()
	neu = [x for x in offen if x["stufe"] == "neu"]
	out = []
	if neu:
		letzte = neu[-1]
		wer = letzte["kundeName"] or letzte["vonName"] or letzte["vonEmail"]
		out.append(_m(
			"anfragen:neu", "anfragen", f"{len(neu)} neue Anfrage{'' if len(neu) == 1 else 'n'} ohne Angebot",
			f"zuletzt: {wer} – {letzte['betreff']}", "/posteingang", letzte["datum"][:10], "wichtig", f"{len(neu)}:{letzte['id']}",
			zahl=len(neu),
		))
	bald = str(add_days(heute, 2))
	frist = []
	for x in offen:
		if x["angebotsfrist"] and x["angebotsfrist"] <= bald:
			wer = x["kundeName"] or x["vonName"] or x["vonEmail"]
			frist.append(_m(
				f"angebotsfrist:{x['id']}", "angebotsfrist", f"Angebotsfrist {wer}", x["betreff"], f"/posteingang/{x['id']}", x["angebotsfrist"],
				"wichtig" if x["angebotsfrist"] <= str(heute) else "hinweis", x["angebotsfrist"],
			))
	return out, frist


def _nachgereicht(heute):
	"""Anfragen der letzten 60 Tage mit Angebot, in deren Verlauf Zeichnungen/Modelle nachkamen, die noch fehlen."""
	from cnc_one.api.mail import nachgereicht_liste

	if not _darf("Mail Anfrage"):
		return []
	namen = frappe.get_all(
		"Mail Anfrage", filters={"angebot": ["is", "set"], "status": ["!=", "Keine Anfrage"], "letzte_nachricht": [">=", add_days(heute, -60)]},
		pluck="name", order_by="letzte_nachricht desc", limit=MAX_JE_ART,
	)
	out = []
	for n in namen:
		d = frappe.get_doc("Mail Anfrage", n)
		neu = nachgereicht_liste(d)
		if not neu:
			continue
		wer = d.kunde_name or d.von_name or d.von_email
		out.append(_m(
			f"nachgereicht:{n}", "nachgereicht", f"{len(neu)} Datei{'' if len(neu) == 1 else 'en'} nachgeschickt: {wer}",
			f"{d.angebot} – " + ", ".join(x["name"] for x in neu[:4]) + (" …" if len(neu) > 4 else ""), f"/posteingang/{n}",
			neu[-1]["datum"][:10], "wichtig", hashlib.sha1(",".join(sorted(x["url"] for x in neu)).encode()).hexdigest()[:12],
		))
	return out


def _fertigung(heute, bilder):
	from cnc_one.api.home import _bild_fb

	if not _darf("Fertigungsbauteil"):
		return []
	zeilen = frappe.db.sql(
		"""select name, auftrag, auftragsposition_key, bauteil, revision, material, kunde_name, bezeichnung, teilenummer,
			ifnull(fertig_bis, termin) bis
		from `tabFertigungsbauteil` where status != 'Fertig' and ifnull(fertig_bis, termin) < %s
		order by bis asc limit %s""",
		(heute, MAX_JE_ART), as_dict=True,
	)
	return [
		_m(
			f"fertigung:{d.name}", "fertigung", f"{d.bezeichnung or d.teilenummer or d.name} überfällig",
			" · ".join(x for x in (d.teilenummer, d.kunde_name, f"Auftrag {d.auftrag}") if x), f"/fertigung/{d.name}", d.bis, "wichtig", d.bis,
			vorschaubild=_bild_fb(d) if bilder else "", bauteilId=d.bauteil or "", material=d.material or "",
		)
		for d in zeilen
	]


def _lieferanten():
	if not _darf("Lieferantenanfrage"):
		return []
	return [
		_m(f"lieferant:{d.name}", "lieferant", f"Antwort von {d.lieferant or 'Lieferant'}", " · ".join(x for x in (d.art, d.kunde_name) if x),
			f"/anfragen/{d.name}", str(d.modified)[:10], "hinweis", str(d.modified))
		for d in frappe.get_all(
			"Lieferantenanfrage", filters={"neue_antwort": 1}, fields=["name", "lieferant", "art", "kunde_name", "modified"],
			order_by="modified desc", limit=MAX_JE_ART,
		)
	]


def _eingangsrechnungen():
	if not _darf("Eingangsrechnung"):
		return []
	neu = frappe.get_all("Eingangsrechnung", filters={"status": "Neu"}, fields=["name", "lieferant_name", "creation"], order_by="creation desc", limit=200)
	if not neu:
		return []
	return [_m(
		"eingangsrechnung:neu", "eingangsrechnung", f"{len(neu)} Eingangsrechnung{'' if len(neu) == 1 else 'en'} ungeprüft",
		f"zuletzt: {neu[0].lieferant_name or neu[0].name}", "/eingangsrechnungen", str(neu[0].creation)[:10], "hinweis", f"{len(neu)}:{neu[0].name}", zahl=len(neu),
	)]


def _rechnungen(heute):
	if not (set(frappe.get_roles()) & set(PREIS_ROLLEN)) or not _darf("Rechnung"):
		return []
	return [
		_m(f"rechnung:{d.name}", "rechnung", f"Rechnung {d.rechnungsnummer or d.name} überfällig", f"{d.kunde_name or ''} · offen {frappe.utils.fmt_money(d.offen, currency='EUR')}",
			f"/rechnungen/{d.name}", d.faellig_am, "wichtig", f"{d.faellig_am}:{d.offen}")
		for d in frappe.get_all(
			"Rechnung", filters={"status": ["in", ["Offen", "Teilbezahlt"]], "faellig_am": ["<", heute], "offen": [">", 0]},
			fields=["name", "rechnungsnummer", "kunde_name", "offen", "faellig_am"], order_by="faellig_am asc", limit=MAX_JE_ART,
		)
	]


def _pruefmittel(heute):
	if not _darf("Pruefmittel"):
		return []
	return [
		_m(f"pruefmittel:{d.name}", "pruefmittel", f"{d.art} {d.mass or ''}".strip() + (" überfällig" if d.naechste_pruefung < heute else " bald prüfen"),
			" · ".join(x for x in (d.inventarnr, d.lieferant, d.name) if x), "/qs/pruefmittel", d.naechste_pruefung,
			"wichtig" if d.naechste_pruefung < heute else "hinweis", d.naechste_pruefung)
		for d in frappe.get_all(
			"Pruefmittel", filters={"status": "Aktiv", "naechste_pruefung": ["<=", add_days(heute, 14)]},
			fields=["name", "art", "mass", "inventarnr", "lieferant", "naechste_pruefung"], order_by="naechste_pruefung asc", limit=MAX_JE_ART,
		)
	]


def _pruefberichte():
	if not _darf("Fertigungsbauteil"):
		return []
	try:
		namen = frappe.get_all("Fertigungsbauteil", filters={"pruefbericht": 1, "status": ["!=", "Fertig"]}, pluck="name")
		fertig = set(frappe.get_all("Prueflauf", filters={"fertigungsbauteil": ["in", namen or [""]], "status": "Abgeschlossen"}, pluck="fertigungsbauteil"))
	except Exception:
		return []
	n = len([x for x in namen if x not in fertig])
	if not n:
		return []
	return [_m("pruefbericht:offen", "pruefbericht", f"{n} Prüfbericht{'' if n == 1 else 'e'} offen", "Fertigungsbauteile ohne abgeschlossenen Prüflauf", "/qs/berichte", "", "hinweis", n, zahl=n)]


def berechnen(z, bilder=False):
	"""Alle Meldungen für den aktuellen Benutzer (ohne abgeschaltete Arten), wichtige zuerst, dann nach Datum."""
	heute = getdate(nowdate())
	aus = set(z["aus"])
	regeln = {
		"erinnerung": lambda: _erinnerungen(z, heute),
		"mailfehler": lambda: _mailfehler(heute),
		"versand": lambda: _versand(heute),
		"anfragen": lambda: _anfragen(heute),
		"nachgereicht": lambda: _nachgereicht(heute),
		"nachfassen": lambda: _nachfassen(heute),
		"fertigung": lambda: _fertigung(heute, bilder),
		"lieferant": _lieferanten,
		"eingangsrechnung": _eingangsrechnungen,
		"rechnung": lambda: _rechnungen(heute),
		"pruefmittel": lambda: _pruefmittel(heute),
		"pruefbericht": _pruefberichte,
	}
	alle = []
	for art, regel in regeln.items():
		if art in aus and art != "anfragen":
			continue
		try:
			r = regel()
		except Exception:
			frappe.log_error(title=f"CNC One: Meldungen {art}")
			continue
		if art == "anfragen":  # liefert neue Anfragen und Angebotsfristen
			neu, frist = r
			r = ([] if "anfragen" in aus else neu) + ([] if "angebotsfrist" in aus else frist)
		alle += r
	reihe = {a: i for i, a in enumerate(ART_IDS)}
	alle.sort(key=lambda m: (m["stufe"] != "wichtig", reihe.get(m["art"], 99), m["datum"] or "9999"))
	return alle


def _antwort(z, bilder=False):
	heute = nowdate()
	alle = berechnen(z, bilder)
	offen, erledigt, spaeter = [], [], []
	for m in alle:
		bis = z["spaeter"].get(m["key"])
		if z["erledigt"].get(m["key"]) == m["stand"]:
			erledigt.append(m)
		elif bis and bis > heute:
			spaeter.append({**m, "spaeterBis": bis})
		else:
			offen.append(m)
	# Gemerktes zu Meldungen, die es nicht mehr gibt, aufräumen (damit der Zustand klein bleibt)
	da = {m["key"] for m in alle}
	sauber_e = {k: v for k, v in z["erledigt"].items() if k in da}
	sauber_s = {k: v for k, v in z["spaeter"].items() if k in da and v > heute}
	if sauber_e != z["erledigt"] or sauber_s != z["spaeter"]:
		z["erledigt"], z["spaeter"] = sauber_e, sauber_s
		_merken(z)
	return {
		"offen": offen,
		"spaeter": spaeter,
		"erledigt": erledigt[:50],
		"wichtig": sum(1 for m in offen if m["stufe"] == "wichtig"),
		"arten": [{"id": a, "label": l, "text": t, "aktiv": a not in z["aus"]} for a, l, t in ARTEN],
		"erinnerungen": z["erinnerungen"],
	}


# ----------------------------------------------------------------- API
@frappe.whitelist(methods=["POST"])
def liste(bilder=0):
	nur_cnc()
	return _antwort(_zustand(), bool(int(bilder or 0)))


def _keys(keys):
	if isinstance(keys, str):
		keys = json.loads(keys) if keys.startswith("[") else [keys]
	return [str(k)[:120] for k in (keys or [])][:200]


@frappe.whitelist(methods=["POST"])
def erledigen(keys):
	"""Abhaken: merkt den aktuellen Stand; eigene Erinnerungen werden gelöscht."""
	nur_cnc()
	z = _zustand()
	keys = set(_keys(keys))
	stand = {m["key"]: m["stand"] for m in berechnen(z)}
	for k in keys:
		if k.startswith("erinnerung:"):
			z["erinnerungen"] = [e for e in z["erinnerungen"] if f"erinnerung:{e['id']}" != k]
		elif k in stand:
			z["erledigt"][k] = stand[k]
		z["spaeter"].pop(k, None)
	_merken(z)
	return _antwort(z)


@frappe.whitelist(methods=["POST"])
def zurueckholen(key):
	nur_cnc()
	z = _zustand()
	z["erledigt"].pop(key, None)
	z["spaeter"].pop(key, None)
	_merken(z)
	return _antwort(z)


@frappe.whitelist(methods=["POST"])
def spaeter(key, bis):
	"""Bis zu einem Datum ausblenden (danach kommt die Meldung wieder, wenn es sie noch gibt)."""
	nur_cnc()
	bis = str(getdate(bis))
	if bis <= nowdate():
		frappe.throw(_("Bitte ein Datum nach heute wählen."))
	z = _zustand()
	if key.startswith("erinnerung:"):  # eigene Erinnerung: einfach das Datum verschieben
		for e in z["erinnerungen"]:
			if f"erinnerung:{e['id']}" == key:
				e["datum"] = bis
	else:
		z["spaeter"][str(key)[:120]] = bis
	_merken(z)
	return _antwort(z)


@frappe.whitelist(methods=["POST"])
def arten_setzen(aus):
	nur_cnc()
	if isinstance(aus, str):
		aus = json.loads(aus or "[]")
	z = _zustand()
	z["aus"] = [a for a in (aus or []) if a in ART_IDS]
	_merken(z)
	return _antwort(z)


@frappe.whitelist(methods=["POST"])
def erinnerung_speichern(daten):
	"""Eigene Erinnerung: Text, optional Datum (ab dann sichtbar), Notiz und Link (Seite in CNC One)."""
	nur_cnc()
	if isinstance(daten, str):
		daten = json.loads(daten)
	text = str(daten.get("text") or "").strip()[:200]
	if not text:
		frappe.throw(_("Bitte einen Text eingeben."))
	link = str(daten.get("link") or "").strip()[:200]
	if link and not link.startswith("/"):
		frappe.throw(_("Der Link muss eine Seite in CNC One sein (beginnt mit /)."))
	e = {
		"id": str(daten.get("id") or "")[:20] or frappe.generate_hash(length=10), "text": text,
		"notiz": str(daten.get("notiz") or "").strip()[:500], "link": link,
		"datum": str(getdate(daten["datum"])) if daten.get("datum") else "",
	}
	z = _zustand()
	z["erinnerungen"] = [x for x in z["erinnerungen"] if x["id"] != e["id"]] + [e]
	if len(z["erinnerungen"]) > MAX_ERINNERUNGEN:
		frappe.throw(_("Höchstens {0} Erinnerungen – bitte erledigte abhaken.").format(MAX_ERINNERUNGEN))
	_merken(z)
	return _antwort(z)
