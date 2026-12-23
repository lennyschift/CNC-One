"""Bestellungen des Kunden (PDF) einlesen, mit Angeboten und früheren Aufträgen abgleichen und daraus einen Auftrag anlegen
oder sie an einen vorhandenen Auftrag koppeln.

Den Text und die Tabelle liest die Oberfläche aus dem PDF (ui/src/lib/bestellung.js). Hier passiert der Abgleich:
Kunde erkennen, Bauteil finden (Teilenummer oder Zeichnungsnummer irgendwo im Text der Position), passende Angebote
suchen und Preise vergleichen (logic/bestellabgleich.py: auch mit Kosten, die der Kunde auf den Stückpreis umlegt).
"""

import json
import re

import frappe
from frappe import _

from cnc_one.api import auftrag as auftrag_api
from cnc_one.api import historie
from cnc_one.api.bauteil import sicherstellen
from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import bestellabgleich
from cnc_one.logic.daten import als_json, iso
from cnc_one.logic.kalkulation import num, r2


def _norm(text):
	return re.sub(r"[\s\-_./]+", "", (text or "").lower())


def toleranz_prozent():
	wert = frappe.db.get_single_value("Firma", "bestellung_toleranz")
	return 0.5 if wert is None else num(wert)


# ----------------------------------------------------------------- Kunde und Bauteil erkennen
def kunde_erkennen(text):
	"""Kunde, dessen Name, Kürzel oder Mail-Domain im Text der Bestellung vorkommt (der längste Treffer gewinnt)."""
	t = (text or "").lower()
	if not t.strip():
		return ""
	beste = ("", 0)
	for k in frappe.get_all("Kunde", filters={"aktiv": 1}, fields=["name", "kundenname", "kuerzel"]):
		kandidaten = [k.kundenname or ""]
		kurz = re.sub(r"\b(gmbh|ag|kg|se|ohg|ug|co\.?|& co\.?|mbh|e\.k\.|ltd\.?|inc\.?)\b", "", (k.kundenname or "").lower()).strip(" ,&")
		if len(kurz) >= 4:
			kandidaten.append(kurz)
		if len(k.kuerzel or "") >= 3:
			kandidaten.append(k.kuerzel)
		for kontakt in frappe.get_all("Kunde Kontakt", filters={"parent": k.name, "parenttype": "Kunde"}, pluck="email"):
			if kontakt and "@" in kontakt:
				kandidaten.append("@" + kontakt.split("@", 1)[1])
		for c in kandidaten:
			c = c.lower().strip()
			if len(c) >= 3 and re.search(r"(?<![a-z0-9])" + re.escape(c) + r"(?![a-z0-9])", t) and len(c) > beste[1]:
				beste = (k.name, len(c))
	return beste[0]


def bauteil_finden(kunde, teilenummer="", text=""):
	"""Bauteil zu einer Bestellposition: zuerst die erkannte Teilenummer (ohne Leer- und Trennzeichen verglichen), sonst
	eine Teilenummer oder Zeichnungsnummer eines Bauteils des Kunden irgendwo im Text der Position (die längste)."""
	filters = {"kunde": kunde} if kunde else {}
	teile = frappe.get_all("Bauteil", filters=filters, fields=["name", "teilenummer", "zeichnungsnr"], limit_page_length=0)
	nr = _norm(teilenummer)
	if nr:
		for b in teile:
			if _norm(b.teilenummer) == nr:
				return b.name
		for b in teile:
			if b.zeichnungsnr and _norm(b.zeichnungsnr) == nr:
				return b.name
	t = _norm(text)
	if not t:
		return None
	treffer = []
	for b in teile:
		for wert in (b.teilenummer, b.zeichnungsnr):
			n = _norm(wert)
			if len(n) >= 4 and n in t:
				treffer.append((len(n), b.name))
	return max(treffer)[1] if treffer else None


# ----------------------------------------------------------------- Abgleich
def _angebotsquellen(kunde, bauteil, teilenummer, menge, preis, kosten_bestellt, prozent):
	"""Angebotspositionen zum Bauteil, gesendete zuerst, jede mit dem Preisabgleich für diese Bestellung."""
	bed = "p.bauteil = %(bauteil)s" if bauteil else "lower(p.teilenummer) = %(nr)s"
	if not bauteil and not (teilenummer or "").strip():
		return []
	zeilen = frappe.db.sql(
		f"""select p.parent, p.position_key, p.kalkulation, p.revision, a.status, a.creation, a.versandt_am
		from `tabAngebotsposition` p join `tabAngebot` a on a.name = p.parent
		where {bed} and a.kunde = %(kunde)s and a.status in ('Gesendet', 'Bestellt', 'Abgelehnt') and p.parenttype = 'Angebot'
		order by a.status in ('Gesendet', 'Bestellt') desc, coalesce(a.versandt_am, a.creation) desc limit 6""",
		{"bauteil": bauteil, "nr": (teilenummer or "").strip().lower(), "kunde": kunde},
		as_dict=True,
	)
	out = []
	for z in zeilen:
		teil = als_json(z.kalkulation)
		r = bestellabgleich.mit_angebot(teil, menge or teil.get("menge") or 1, preis, kosten_bestellt, prozent)
		out.append({
			"art": "angebot", "angebot": z.parent, "angebotKey": z.position_key, "status": z.status, "revision": z.revision or "",
			"datum": iso(z.versandt_am or z.creation), "staffel": bool((teil.get("staffel") or {}).get("aktiv")), **r,
		})
	return out


def _beste(quellen):
	"""Die vorgeschlagene Quelle: die erste, deren Preis passt, sonst die erste (neuestes gesendetes Angebot)."""
	for i, q in enumerate(quellen):
		if q["abgleich"]["status"] in (bestellabgleich.GLEICH, bestellabgleich.UMGELEGT):
			return i
	return 0 if quellen else -1


def _bauteil_kurz(name):
	if not name:
		return None
	b = frappe.db.get_value("Bauteil", name, ["name", "bezeichnung", "teilenummer", "zeichnungsnr", "revision", "material", "vorschaubild", "seriennummern", "serien_stellen", "letzte_seriennummer", "zeichnung", "step_datei", "frueher_gefertigt", "frueher_notiz"], as_dict=True)
	return {
		"id": b.name, "name": b.bezeichnung or "", "teilenummer": b.teilenummer or "", "zeichnungsnr": b.zeichnungsnr or "", "revision": b.revision or "",
		"material": b.material or "", "vorschaubild": b.vorschaubild or "", "seriennummern": bool(b.seriennummern), "serienStellen": b.serien_stellen or 4,
		"letzteSeriennummer": b.letzte_seriennummer or 0, "zeichnung": b.zeichnung or "", "stepDatei": b.step_datei or "",
		"frueherGefertigt": bool(b.frueher_gefertigt), "frueherNotiz": b.frueher_notiz or "",
	}


def _serien_belegt(bauteil, ausser=None):
	"""Seriennummern, die für dieses Bauteil schon in Aufträgen stehen (nicht storniert): [{von, bis, auftrag}].
	`ausser`: (Auftrag, Positionsschlüssel), die beim Koppeln selbst nicht zählt."""
	if not bauteil:
		return []
	zeilen = frappe.db.sql(
		"""select p.serien_von, p.serien_bis, p.parent, p.position_key from `tabAuftragsposition` p join `tabAuftrag` a on a.name = p.parent
		where p.bauteil = %s and p.serien_von > 0 and a.status != 'Storniert' order by p.serien_von""",
		(bauteil,),
	)
	return [{"von": v, "bis": b, "auftrag": a} for v, b, a, k in zeilen if not ausser or (a, k) != tuple(ausser)]


def _posnr(nr):
	return str(nr or "").strip().lstrip("0")


def _auftragsposition(auftrag, p, bauteil, teilenummer, vergeben):
	"""Welche Position des Auftrags ist gemeint? `auftragWahl` ist von Hand gewählt (ein Schlüssel oder „-“ für keine). Sonst
	gleiches Bauteil bzw. gleiche Teilenummer; kommt es mehrfach vor, zählt die Positionsnummer des Kunden, dann die Menge.
	Jede Auftragsposition wird nur einmal vergeben."""
	wahl = p.get("auftragWahl")
	if wahl:
		return next((x for x in auftrag.positionen if x.position_key == wahl), None)
	passend = [x for x in auftrag.positionen if x.position_key not in vergeben and ((bauteil and x.bauteil == bauteil) or (teilenummer and _norm(x.teilenummer) == _norm(teilenummer)))]
	nr, menge = _posnr(p.get("bestellposition")), int(num(p.get("menge")))
	return min(passend, key=lambda x: (not (nr and _posnr(x.bestellposition) == nr), bool(x.entfallen), x.menge != menge, x.idx), default=None)


def _position(kunde, p, prozent, auftrag=None, vergeben=None):
	menge = max(0, int(num(p.get("menge"))))
	preis = num(p.get("preis")) or None
	kosten_bestellt = num(p.get("kosten"))
	bauteil = p.get("bauteil") or bauteil_finden(kunde, p.get("teilenummer"), " ".join([p.get("teilenummer") or "", p.get("text") or ""]))
	teilenummer = p.get("teilenummer") or (frappe.db.get_value("Bauteil", bauteil, "teilenummer") if bauteil else "")
	out = {**p, "menge": menge, "preis": preis, "bauteil": _bauteil_kurz(bauteil), "teilenummer": teilenummer or ""}
	if auftrag:
		# Abgleich mit einem vorhandenen Auftrag: die Auftragsposition mit diesem Bauteil (oder dieser Teilenummer)
		vergeben = set() if vergeben is None else vergeben
		z = _auftragsposition(auftrag, p, bauteil, teilenummer, vergeben)
		if z:
			vergeben.add(z.position_key)
			kosten = [{"label": k.bezeichnung, "betrag": k.betrag or 0} for k in auftrag.kosten if k.position_key == z.position_key]
			erwartet = {"menge": z.menge, "einzelpreis": z.einzelpreis or 0, "kosten": kosten, "summe": z.summe or 0, "staffelMenge": z.staffel_menge or None}
			out["auftragKey"] = z.position_key
			out["erwartet"] = erwartet
			out["serienAuftrag"] = {"von": z.serien_von, "bis": z.serien_bis, "stellen": z.serien_stellen or 4} if z.serien_von else None
			out["serienBelegt"] = _serien_belegt(z.bauteil or bauteil, (auftrag.name, z.position_key))
			out["abgleich"] = bestellabgleich.vergleichen(erwartet, menge or z.menge, preis, kosten_bestellt, prozent)
			out["mengeAuftrag"] = z.menge
		else:
			out["auftragKey"] = ""
			out["abgleich"] = {"status": bestellabgleich.OHNE_VERGLEICH, "hinweis": _("Keine passende Position im Auftrag")}
		return out
	out["serienBelegt"] = _serien_belegt(bauteil)
	quellen = _angebotsquellen(kunde, bauteil, teilenummer, menge, preis, kosten_bestellt, prozent)
	out["quellen"] = quellen
	out["quelle"] = _beste(quellen)
	letzte = historie.auftraege(bauteil, kunde, teilenummer) if (bauteil or teilenummer) else []
	letzte = [a for a in letzte if a["status"] != "Storniert"]
	out["letzterAuftrag"] = letzte[0] if letzte else None
	if not quellen:
		# ohne Angebot: gegen den letzten Auftrag vergleichen (Stückpreis inklusive Kosten), sonst gibt es nichts zu vergleichen
		if letzte and preis:
			l = letzte[0]
			erwartet = {"menge": menge or l["menge"], "einzelpreis": l["jeStueck"], "kosten": [], "summe": r2(l["jeStueck"] * (menge or l["menge"]))}
			out["abgleich"] = {**bestellabgleich.vergleichen(erwartet, menge or l["menge"], preis, kosten_bestellt, prozent), "gegen": "letzter Auftrag"}
			if out["abgleich"]["status"] == bestellabgleich.ABWEICHEND:
				out["abgleich"]["hinweis"] = _("Im letzten Auftrag {0} kostete es {1} je Stück (inklusive Kosten bei {2} Stk)").format(l["auftrag"], bestellabgleich._eur(l["jeStueck"]), l["menge"])
		else:
			out["abgleich"] = {"status": bestellabgleich.OHNE_VERGLEICH if preis else bestellabgleich.OHNE_PREIS, "hinweis": _("Kein Angebot und kein früherer Auftrag zu diesem Bauteil") if preis else ""}
	return out


@frappe.whitelist(methods=["POST"])
def erkennen(text="", kunde=""):
	"""Kunde aus dem Text der Bestellung (wenn nicht schon bekannt) und dessen angelernte Bestellvorlage:
	{ kunde, kundeName, vorlage }."""
	nur_cnc()
	kunde = kunde or kunde_erkennen(text)
	return {"kunde": kunde, "kundeName": frappe.db.get_value("Kunde", kunde, "kundenname") if kunde else "", "vorlage": vorlage(kunde) if kunde else {}}


@frappe.whitelist(methods=["POST"])
def vorschlag(kunde, positionen, kundenbestellnr="", auftrag=""):
	"""Abgleich der Bestellpositionen. `positionen`: [{ bestellposition, teilenummer, text, menge, preis (je Stück),
	kosten (eigene Kostenzeilen), termin }]. Mit `auftrag`: gegen diesen Auftrag statt gegen Angebote."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = json.loads(positionen)
	prozent = toleranz_prozent()
	auf = frappe.get_doc("Auftrag", auftrag) if auftrag else None
	if auf:
		auf.check_permission("read")
		kunde = auf.kunde
	vorhanden = []
	if kunde and (kundenbestellnr or "").strip():
		vorhanden = frappe.get_all("Auftrag", filters={"kunde": kunde, "kundenbestellnr": kundenbestellnr.strip(), "status": ["!=", "Storniert"], "name": ["!=", auftrag or ""]}, pluck="name")
	# von Hand gewählte Positionen des Auftrags sind für die übrigen Zeilen schon vergeben
	vergeben = {p.get("auftragWahl") for p in positionen or [] if p.get("auftragWahl")}
	return {
		"kunde": kunde or "",
		"kundeName": frappe.db.get_value("Kunde", kunde, "kundenname") if kunde else "",
		"toleranz": prozent,
		"vorhanden": vorhanden,
		"positionen": [_position(kunde, p, prozent, auf, vergeben) for p in positionen or []],
	}


# ----------------------------------------------------------------- Auftrag anlegen oder koppeln
@frappe.whitelist(methods=["POST"])
def auftrag_anlegen(kunde, positionen, kundenbestellnr="", bestelldatum="", kontakt_name="", kontakt_email=""):
	"""Auftrag aus einer Bestellung. Je Position: { angebot, angebotKey, optionId } (aus einem Angebot, auch einem früheren)
	oder { bauteil } bzw. { teilenummer, bezeichnung } (ohne Angebot, Preis laut Bestellung); dazu menge, termin,
	bestellposition, bestellpreis, preisform ('Angebot' | 'Bestellung'), serienStart, kostenAus."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = json.loads(positionen)
	if not kunde:
		frappe.throw(_("Bitte den Kunden wählen."))
	if not positionen:
		frappe.throw(_("Der Auftrag braucht mindestens eine Position."))
	angebote = {}
	for p in positionen:
		if p.get("angebot") and p["angebot"] not in angebote:
			a = frappe.get_doc("Angebot", p["angebot"])
			if a.kunde != kunde:
				frappe.throw(_("Das Angebot {0} gehört zu einem anderen Kunden.").format(a.name))
			if a.status == "Entwurf":
				frappe.throw(_("Das Angebot {0} ist noch ein Entwurf.").format(a.name))
			angebote[a.name] = a
	nur_eines = next(iter(angebote.values())) if len(angebote) == 1 and all(p.get("angebot") for p in positionen) else None
	doc = auftrag_api.neuer_auftrag(kunde, kundenbestellnr, nur_eines)
	doc.bestelldatum = bestelldatum or None
	if kontakt_name or kontakt_email:
		doc.kontakt_name, doc.kontakt_email = kontakt_name or "", kontakt_email or ""
	merker = {"serien": [], "vergeben": [], "plaene": []}
	for p in positionen:
		if p.get("angebot"):
			ang = angebote[p["angebot"]]
			ap = next((z for z in ang.positionen if z.position_key == p.get("angebotKey")), None)
			if not ap:
				frappe.throw(_("Die Angebotsposition {0} gibt es nicht.").format(p.get("angebotKey")))
			auftrag_api.position_aus_angebot(doc, ang, ap, p, merker)
			continue
		b = frappe.get_doc("Bauteil", p["bauteil"]) if p.get("bauteil") else sicherstellen(kunde, p.get("teilenummer") or "", p.get("bezeichnung") or "")
		if not b:
			frappe.throw(_("Für die Position {0} fehlt das Bauteil (Teilenummer).").format(p.get("bestellposition") or ""))
		if b.kunde != kunde:
			frappe.throw(_("Das Bauteil {0} gehört zu einem anderen Kunden.").format(b.teilenummer))
		auftrag_api.position_aus_bauteil(doc, b, p, merker)
	doc.insert()
	auftrag_api.nachbereiten(doc, merker)
	return {**auftrag_api.auftrag_ui(doc), "hinweise": merker.get("hinweise") or []}


@frappe.whitelist(methods=["POST"])
def koppeln(auftrag, positionen=None, kundenbestellnr="", bestelldatum=""):
	"""Bestellung an einen vorhandenen Auftrag koppeln: Bestellnummer und -datum, je Position die Positionsnummer des
	Kunden, sein Stückpreis und der Liefertermin. Preise des Auftrags bleiben, wie sie sind."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = json.loads(positionen)
	doc = frappe.get_doc("Auftrag", auftrag)
	doc.check_permission("write")
	if (kundenbestellnr or "").strip():
		doc.kundenbestellnr = kundenbestellnr.strip()
	if bestelldatum:
		doc.bestelldatum = bestelldatum
	hinweise = []
	for p in positionen or []:
		z = next((x for x in doc.positionen if x.position_key == p.get("auftragKey")), None)
		if not z:
			continue
		_serien_koppeln(doc, z, p, hinweise)
		z.bestellposition = str(p.get("bestellposition") or z.bestellposition or "")[:40]
		if auftrag_api.serialnr_bereinigt(p.get("kundenSerialnr")):
			z.kunden_serialnr = auftrag_api.serialnr_bereinigt(p.get("kundenSerialnr"))
			fb = frappe.db.get_value("Fertigungsbauteil", {"auftrag": doc.name, "auftragsposition_key": z.position_key}, "name")
			if fb:
				frappe.db.set_value("Fertigungsbauteil", fb, "kunden_serialnr", z.kunden_serialnr)
		if num(p.get("bestellpreis")) > 0:
			z.bestellpreis = r2(num(p["bestellpreis"]))
		if p.get("termin"):
			z.liefertermin = p["termin"]
		angaben = auftrag_api.bestellung_bereinigt(p.get("bestellung"))
		if angaben:
			z.bestellangaben = frappe.as_json(angaben)
	doc.save()
	return {**auftrag_api.auftrag_ui(doc), "hinweise": hinweise}


def _serien_koppeln(doc, z, p, hinweise):
	"""Seriennummern laut Bestellung an eine Auftragsposition: hat sie noch keine (oder soll die Bestellung gelten), werden
	sie übernommen, am Bauteil eingeschaltet und in der Fertigung nachgezogen. Sonst nur ein Hinweis, wenn sie abweichen."""
	sb = auftrag_api.serien_bereinigt(p.get("serien"))
	if not sb:
		return
	text = f"{str(sb['von']).zfill(sb['stellen'])} bis {str(sb['bis']).zfill(sb['stellen'])}"
	if z.serien_von and (z.serien_von, z.serien_bis) == (sb["von"], sb["bis"]):
		return
	if z.serien_von and not p.get("serienUebernehmen"):
		hinweise.append(_("{0}: Bestellung nennt die Seriennummern {1}, im Auftrag stehen {2} bis {3}.").format(z.teilenummer, text, str(z.serien_von).zfill(z.serien_stellen or 4), str(z.serien_bis).zfill(z.serien_stellen or 4)))
		return
	if z.bauteil:
		belegt = frappe.db.sql(
			"""select p.serien_von, p.serien_bis, p.parent from `tabAuftragsposition` p join `tabAuftrag` a on a.name = p.parent
			where p.bauteil = %s and p.serien_von > 0 and a.status != 'Storniert' and not (p.parent = %s and p.position_key = %s)""",
			(z.bauteil, doc.name, z.position_key),
		)
		for von, bis, auftrag in belegt:
			if von <= sb["bis"] and sb["von"] <= bis:
				frappe.throw(_("Die Seriennummern {0} überschneiden sich mit {1} ({2} bis {3}).").format(text, auftrag, von, bis))
		auftrag_api.serien_aktivieren(z.bauteil, sb["stellen"], hinweise)
		letzte = frappe.db.get_value("Bauteil", z.bauteil, "letzte_seriennummer") or 0
		if sb["bis"] > letzte:
			frappe.db.set_value("Bauteil", z.bauteil, "letzte_seriennummer", sb["bis"])
	z.serien_von, z.serien_bis, z.serien_stellen = sb["von"], sb["bis"], sb["stellen"]
	for fb in frappe.get_all("Fertigungsbauteil", filters={"auftrag": doc.name, "auftragsposition_key": z.position_key}, pluck="name"):
		frappe.db.set_value("Fertigungsbauteil", fb, {"serien_von": sb["von"], "serien_bis": sb["bis"], "serien_stellen": sb["stellen"]})
	hinweise.append(_("{0}: Seriennummern {1} übernommen.").format(z.teilenummer, text))


@frappe.whitelist(methods=["POST"])
def aenderung_uebernehmen(auftrag, positionen, grund="", kundenbestellnr=""):
	"""Änderungsbestellung des Kunden in den Auftrag übernehmen. Sie nennt oft nur die geänderten Positionen: alle anderen
	bleiben, wie sie sind.

	`positionen`: [{ auftragKey, menge, einzelpreis, termin, kostenEnthalten, bestellposition, bestellpreis, bestellung }].
	Fehlt menge, einzelpreis oder termin, bleibt dieser Wert. `kostenEnthalten`: die einmaligen Kosten der Position stecken im
	neuen Stückpreis, ihre Kostenzeilen entfallen. Geändert wird über auftrag.aendern (gleiche Grenzen, Verlauf mit Grund,
	Fertigung, neue Auftragsbestätigung). `kundenbestellnr` nur, wenn die Bestellnummer des Auftrags ersetzt werden soll.
	`geaendert` in der Antwort: ob sich am Auftrag etwas geändert hat (sonst sind nur die Angaben der Bestellung vermerkt)."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = json.loads(positionen)
	doc = frappe.get_doc("Auftrag", auftrag)
	doc.check_permission("write")
	if doc.status == "Storniert":
		frappe.throw(_("Ein stornierter Auftrag lässt sich nicht ändern."))
	if not positionen:
		frappe.throw(_("Keine Position gewählt."))
	wuensche, gesehen = [], set()
	for p in positionen:
		z = next((x for x in doc.positionen if x.position_key == p.get("auftragKey")), None)
		if not z:
			frappe.throw(_("Die Position {0} gibt es im Auftrag nicht.").format(p.get("bestellposition") or p.get("auftragKey") or ""))
		if z.position_key in gesehen:
			frappe.throw(_("{0}: Zwei Zeilen der Bestellung sind derselben Position des Auftrags zugeordnet.").format(z.teilenummer or z.bezeichnung))
		gesehen.add(z.position_key)
		w = {}
		if p.get("menge") not in (None, "") and int(num(p["menge"])) != (z.menge or 0):
			w["menge"] = int(num(p["menge"]))
		if p.get("einzelpreis") not in (None, ""):
			if num(p["einzelpreis"]) <= 0:
				frappe.throw(_("{0}: Der neue Stückpreis fehlt.").format(z.teilenummer or z.bezeichnung))
			if r2(num(p["einzelpreis"])) != r2(z.einzelpreis or 0):
				w["einzelpreis"] = r2(num(p["einzelpreis"]))
		if p.get("termin") and str(p["termin"]) != str(z.liefertermin or ""):
			w["termin"] = p["termin"]
		if p.get("kostenEnthalten") and any(k.position_key == z.position_key for k in doc.kosten):
			if p.get("einzelpreis") in (None, ""):
				frappe.throw(_("{0}: Kosten lassen sich nur mit einem neuen Stückpreis umlegen.").format(z.teilenummer or z.bezeichnung))
			w["kosten"] = []
		if w:
			wuensche.append({"key": z.position_key, **w})
	if wuensche:
		auftrag_api.aendern(doc.name, (grund or "").strip() or _("Änderungsbestellung des Kunden"), wuensche)
		doc = frappe.get_doc("Auftrag", doc.name)
	for p in positionen:
		z = next(x for x in doc.positionen if x.position_key == p["auftragKey"])
		z.bestellposition = str(p.get("bestellposition") or z.bestellposition or "")[:40]
		if num(p.get("bestellpreis")) > 0:
			z.bestellpreis = r2(num(p["bestellpreis"]))
		if p.get("kostenEnthalten"):
			z.preisform = "Bestellung"
		angaben = auftrag_api.bestellung_bereinigt(p.get("bestellung"))
		if angaben:
			z.bestellangaben = frappe.as_json(angaben)
	if (kundenbestellnr or "").strip():
		doc.kundenbestellnr = kundenbestellnr.strip()[:140]
	doc.save()
	return {**auftrag_api.auftrag_ui(doc), "geaendert": bool(wuensche)}


@frappe.whitelist(methods=["POST"])
def datei_setzen(auftrag, datei, aenderung=0):
	"""Das hochgeladene Bestell-PDF (am Auftrag abgelegt) als Bestellung des Kunden vermerken. Mit `aenderung` bleibt die
	ursprüngliche Bestellung vermerkt; die Änderungsbestellung steht am Auftrag daneben (auftrag.bestelldateien)."""
	nur_cnc()
	doc = frappe.get_doc("Auftrag", auftrag)
	doc.check_permission("write")
	if not frappe.db.exists("File", {"file_url": datei, "attached_to_doctype": "Auftrag", "attached_to_name": auftrag}):
		frappe.throw(_("Die Datei gehört nicht zu diesem Auftrag."))
	if not (int(num(aenderung)) and doc.bestellung_datei):
		doc.db_set("bestellung_datei", datei)
	return auftrag_api.auftrag_ui(doc)


# ----------------------------------------------------------------- Bestellvorlage je Kunde (angelernt)
def vorlage(kunde):
	"""Angelernte Spalten der Bestell-PDFs: { spalten: { kopftext: rolle }, kopf: { bestellnr: stichwort, datum: stichwort } }."""
	try:
		return json.loads(frappe.db.get_value("Kunde", kunde, "bestellvorlage") or "{}") or {}
	except (TypeError, ValueError):
		return {}


@frappe.whitelist(methods=["POST"])
def vorlage_lernen(kunde, vorlage):
	nur_cnc()
	if isinstance(vorlage, str):
		vorlage = json.loads(vorlage)
	sauber = {
		"spalten": {str(k)[:80]: str(v)[:30] for k, v in (vorlage.get("spalten") or {}).items() if k and v},
		"kopf": {str(k)[:30]: str(v)[:80] for k, v in (vorlage.get("kopf") or {}).items() if k and v},
	}
	frappe.db.set_value("Kunde", kunde, "bestellvorlage", json.dumps(sauber, ensure_ascii=False))
	return sauber


@frappe.whitelist(methods=["POST"])
def vorlage_vergessen(kunde):
	nur_cnc()
	frappe.db.set_value("Kunde", kunde, "bestellvorlage", None)
	return {}


@frappe.whitelist(methods=["POST"])
def dateien_an_bauteile(auftrag, dateien):
	"""Zeichnungen und Modelle aus dem Bestell-Import an die Bauteile der Auftragspositionen hängen. `dateien`:
	[{ key, url, art: "Zeichnung" | "STEP" }]; die Dateien sind vorher an den Auftrag hochgeladen. Hat das Bauteil schon eine
	Zeichnung bzw. ein Modell, bleibt dieses und die neue Datei nur am Auftrag (Hinweis). Liefert { hinweise }."""
	nur_cnc()
	doc = frappe.get_doc("Auftrag", auftrag)
	doc.check_permission("write")
	if isinstance(dateien, str):
		dateien = frappe.parse_json(dateien)
	hinweise = []
	for d in dateien or []:
		p = next((x for x in doc.positionen if x.position_key == d.get("key")), None)
		url = d.get("url") or ""
		if not p or not p.bauteil or not frappe.db.exists("File", {"file_url": url, "attached_to_doctype": "Auftrag", "attached_to_name": doc.name}):
			continue
		feld = "step_datei" if d.get("art") == "STEP" else "zeichnung"
		b = frappe.get_doc("Bauteil", p.bauteil)
		if b.get(feld) and b.get(feld) != url:
			hinweise.append(_("{0}: hat schon {1}; die neue Datei liegt am Auftrag.").format(b.teilenummer or b.name, _("ein Modell") if feld == "step_datei" else _("eine Zeichnung")))
			continue
		quelle = frappe.db.get_value("File", {"file_url": url, "attached_to_doctype": "Auftrag", "attached_to_name": doc.name}, "name")
		frappe.get_doc("File", quelle).create_attachment_copy("Bauteil", b.name, feld, ignore_permissions=True)
		b.db_set(feld, url)
	return {"hinweise": hinweise}
