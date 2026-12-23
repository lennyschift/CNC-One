"""Lieferscheine: ohne Preise, auch vor der Fertigung anlegbar (Minusbuchung im Lager), Teillieferungen jederzeit.
Lieferscheine an Lieferanten (Fremdvergabe) legt api/lieferschein_extern.py an; ansehen, liefern und stornieren läuft hier."""

import frappe
from frappe import _
from frappe.utils import today

from cnc_one.api import lieferschein_extern as extern
from cnc_one.api.bauteil import bild, bild_zur_auftragsposition
from cnc_one.api.stamm import nur_cnc
from cnc_one.logic import abrechnung, lager
from cnc_one.logic.daten import datum, iso
from cnc_one.logic.lieferung import geliefert_je_position
from cnc_one.logic.serien import STANDARD_STELLEN, bereich, formatiert, hoechste, naechste_freie, ueberschneidet


EINLEITUNG = "Wir liefern Ihnen folgende Bauteile:"


def adresse_zeilen(kunde):
	"""Lieferadresse des Kunden als Zeilen: Name, Straße, PLZ und Ort, Land."""
	a = next((x for x in kunde.adressen if x.typ in ("Lieferung", "Rechnung und Lieferung") and x.standard), None) \
		or next((x for x in kunde.adressen if x.typ in ("Lieferung", "Rechnung und Lieferung")), None) \
		or (kunde.adressen[0] if kunde.adressen else None)
	zeilen = [kunde.kundenname]
	if a:
		land = a.land if (a.land or "").strip().upper() not in ("", "DE", "DEUTSCHLAND") else ""
		zeilen += [z for z in (a.strasse, " ".join(x for x in (a.plz, a.ort) if x), land) if z]
	return zeilen


def lieferschein_ui(d, rechnungen=None):
	rechnungen = abrechnung.rechnungen_je_lieferschein().get(d.name, []) if rechnungen is None else rechnungen.get(d.name, [])
	return {
		"rechnungen": rechnungen,
		"id": d.name,
		"art": d.art or "Kunde",
		"kundeId": d.kunde or "",
		"kundeName": d.kunde_name or "",
		"lieferant": d.lieferant or "",
		"empfaenger": d.lieferant if d.art == extern.LIEFERANT else d.kunde_name or "",
		"status": d.status,
		"erstellt": iso(d.creation),
		"lieferdatum": datum(d.lieferdatum),
		"gelieferAm": datum(d.geliefert_am),
		"kundenbestellnr": d.kundenbestellnr or "",
		"adresse": [z for z in (d.lieferadresse or "").split("\n") if z],
		"einleitung": d.einleitung or "",
		"bemerkung": d.bemerkung or "",
		"positionen": [
			{
				"bauteilId": p.bauteil or "",
				"teil": {"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "zeichnungsnr": p.zeichnungsnr or "", "material": p.material or "", "vorschaubild": bild_zur_auftragsposition(p.auftrag, p.auftragsposition_key, p.bauteil)},
				"menge": p.menge,
				# Warenausgang zum Lieferanten: nur Bezug, keine Lieferung zum Auftrag
				"bezugAuftrag": p.bezug_auftrag or "",
				"fertigungId": p.bezug_fertigung or "",
				"arbeitsgang": p.arbeitsgang or "",
				"auftragId": p.auftrag or "",
				"auftragPosKey": p.auftragsposition_key or "",
				"serienVon": p.serien_von or None,
				"serienBis": p.serien_bis or None,
				"serienStellen": p.serien_stellen or STANDARD_STELLEN,
				"mitSerien": bool(p.serien_von) or bool(p.bauteil and frappe.db.get_value("Bauteil", p.bauteil, "seriennummern")),
				"idx": p.idx,
				"hinweis": p.get("hinweis") or "",
			}
			for p in d.positionen
		],
	}


def alle_ui():
	namen = frappe.get_list("Lieferschein", pluck="name", order_by="creation desc", limit_page_length=0)
	je_ls = abrechnung.rechnungen_je_lieferschein()
	return [lieferschein_ui(frappe.get_doc("Lieferschein", n), je_ls) for n in namen]


@frappe.whitelist(methods=["POST"])
def liste():
	nur_cnc()
	return alle_ui()


@frappe.whitelist(methods=["POST"])
def vorschlag(auftrag):
	"""Wie viel lässt sich aus einem Auftrag liefern? Je Position: bestellt, gefertigt, schon geliefert und der Vorschlag
	(gefertigt und noch nicht geliefert, höchstens die offene Bestellmenge). Ist noch nichts gefertigt, ist der Vorschlag 0
	und die Menge wird von Hand eingegeben."""
	nur_cnc()
	auf = frappe.get_doc("Auftrag", auftrag)
	geliefert = geliefert_je_position(auf.name)
	gefertigt = {r.auftragsposition_key: int(r.produziert or 0) for r in frappe.get_all("Fertigungsbauteil", filters={"auftrag": auf.name}, fields=["auftragsposition_key", "produziert"])}
	positionen = []
	for p in auf.positionen:
		g = geliefert.get(p.position_key, {}).get("menge", 0)
		if p.entfallen and not g:
			continue  # durch eine Auftragsänderung gestrichen
		fertig = gefertigt.get(p.position_key, 0)
		offen = max(0, p.menge - g)
		mit_serien = bool(p.serien_von) or bool(p.bauteil and frappe.db.get_value("Bauteil", p.bauteil, "seriennummern"))
		stellen = p.serien_stellen or (frappe.db.get_value("Bauteil", p.bauteil, "serien_stellen") if p.bauteil else 0) or STANDARD_STELLEN
		positionen.append({
			"auftragPosKey": p.position_key,
			"bauteilId": p.bauteil or "",
			"teil": {"name": p.bezeichnung or "", "teilenummer": p.teilenummer or "", "zeichnungsnr": p.zeichnungsnr or "", "vorschaubild": bild(p.bauteil, p.revision, auf.angebot, p.angebot_position_key)},
			"bestellt": p.menge, "gefertigt": fertig, "geliefert": g, "offen": offen,
			"vorschlag": max(0, min(offen, fertig - g)),
			# nächste ungelieferte Nummer des bestellten Bereichs (auch wenn früher von Hand andere Nummern geliefert wurden)
			"serienVon": _naechste_im_auftrag(auf.name, p) if p.serien_von else None,
			"serienAuftragVon": p.serien_von or None,
			"serienBis": p.serien_bis or None,
			"serienStellen": stellen,
			"mitSerien": mit_serien,
			"serienGeliefert": _gelieferte_serien(p.bauteil) if mit_serien else [],
		})
	return {"auftragId": auf.name, "kundeId": auf.kunde, "kundeName": auf.kunde_name, "kundenbestellnr": auf.kundenbestellnr or "", "positionen": positionen}


def _gelieferte_serien(bauteil=None, auftrag=None, key=None, ausser=None):
	"""Schon gelieferte Seriennummern (nicht stornierte Lieferscheine): je Bauteil, sonst je Auftragsposition.
	→ [{von, bis, lieferschein}]; `ausser`: (Lieferschein, idx) bleibt außen vor (beim Ändern)."""
	if not (bauteil or (auftrag and key)):
		return []
	bedingung, werte = ("p.bauteil = %s", [bauteil]) if bauteil else ("p.auftrag = %s and p.auftragsposition_key = %s", [auftrag, key])
	zeilen = frappe.db.sql(
		f"""select p.serien_von, p.serien_bis, p.parent, p.idx from `tabLieferscheinposition` p join `tabLieferschein` l on l.name = p.parent
		where {bedingung} and p.serien_von > 0 and l.status != 'Storniert' and ifnull(l.art, '') != 'Lieferant' order by p.serien_von""",
		werte,
	)
	return [{"von": v, "bis": b, "lieferschein": ls} for v, b, ls, idx in zeilen if not ausser or (ls, idx) != tuple(ausser)]


def _naechste_im_auftrag(auftrag, pos, dazu=()):
	"""Nächste noch nicht gelieferte Nummer im Bereich der Auftragsposition (Lücken durch Lieferungen von Hand zählen mit)."""
	belegt = [(x["von"], x["bis"]) for x in _gelieferte_serien(pos.bauteil, auftrag, pos.position_key)] + list(dazu)
	return naechste_freie(pos.serien_von, pos.serien_bis, belegt)


def _serien_pruefen(text, menge, stellen, belegt, teil):
	"""Startnummer von Hand: nur Ziffern, passt in die Stellenzahl, noch nicht geliefert. → (von, bis)."""
	if not text.isdigit() or int(text) <= 0:
		frappe.throw(_("Seriennummern bestehen nur aus Ziffern, zum Beispiel {0}.").format("1".zfill(stellen)))
	von, bis = bereich(int(text), menge)
	if bis > hoechste(stellen):
		frappe.throw(_("Die Seriennummern {0} bis {1} passen nicht in {2} Stellen.").format(str(von).zfill(stellen), bis, stellen))
	for x in belegt:
		if ueberschneidet((von, bis), (x["von"], x["bis"])):
			wo = _("mit {0}").format(x["lieferschein"]) if x.get("lieferschein") else _("in diesem Lieferschein")
			frappe.throw(_("{0}: Die Seriennummern {1} bis {2} wurden schon {3} geliefert ({4} bis {5}).").format(
				teil, formatiert(von, stellen), formatiert(bis, stellen), wo, formatiert(x["von"], stellen), formatiert(x["bis"], stellen)))
	return von, bis


def _position(kunde, p, bereits):
	"""Prüft eine Position und liefert die Werte der Lieferscheinposition. `bereits`: in diesem Lieferschein schon geliefert
	je Auftragsposition, unter "_serien" die hier schon vergebenen Seriennummern je Bauteil.

	Seriennummern: vorgeschlagen sind die nächsten ungelieferten des Auftrags. Mit `serienStart` gilt jede andere
	Startnummer (der Kunde hat andere Nummern bestellt, die Teile wurden anders gelasert), solange sie noch nicht geliefert ist."""
	menge = int(p.get("menge") or 0)
	if menge <= 0:
		frappe.throw(_("Die Liefermenge muss größer als null sein."))
	bauteil = p.get("bauteilId") or None
	werte = {"menge": menge}
	pos = auf = None
	if p.get("auftrag"):
		auf = frappe.get_doc("Auftrag", p["auftrag"])
		if auf.kunde != kunde:
			frappe.throw(_("Der Auftrag {0} gehört zu einem anderen Kunden.").format(auf.name))
		pos = next((x for x in auf.positionen if x.position_key == p.get("auftragsposition")), None)
		if not pos:
			frappe.throw(_("Die Auftragsposition gibt es nicht."))
		schluessel = (auf.name, pos.position_key)
		schon = geliefert_je_position(auf.name).get(pos.position_key, {}).get("menge", 0) + bereits.get(schluessel, 0)
		offen = pos.menge - schon
		if menge > offen:
			frappe.throw(_("Von {0} sind nur noch {1} Stück zu liefern (bestellt {2}, geliefert {3}).").format(pos.bezeichnung or pos.teilenummer, max(0, offen), pos.menge, schon))
		bereits[schluessel] = bereits.get(schluessel, 0) + menge
		bauteil = bauteil or pos.bauteil or None
		werte.update({
			"auftrag": auf.name, "auftragsposition_key": pos.position_key, "teilenummer": pos.teilenummer,
			"bezeichnung": pos.bezeichnung, "zeichnungsnr": pos.zeichnungsnr,
		})
	b = None
	if bauteil:
		b = frappe.get_doc("Bauteil", bauteil)
		if b.kunde != kunde:
			frappe.throw(_("Das Bauteil {0} gehört zu einem anderen Kunden.").format(b.teilenummer))
		werte["bauteil"] = b.name
		for feld, wert in (("teilenummer", b.teilenummer), ("bezeichnung", b.bezeichnung), ("zeichnungsnr", b.zeichnungsnr)):
			werte.setdefault(feld, wert or "")
	elif not pos:
		frappe.throw(_("Jede Position braucht ein Bauteil oder eine Auftragsposition."))

	mit_serien = bool(pos and pos.serien_von) or bool(b and b.seriennummern)
	if not mit_serien:
		return werte
	stellen = (pos.serien_stellen if pos and pos.serien_von else 0) or (b.serien_stellen if b else 0) or STANDARD_STELLEN
	sammel = bereits.setdefault("_serien", {}).setdefault(bauteil or (auf.name, pos.position_key), [])
	text = str(p.get("serienStart") or "").strip()
	if text:
		belegt = _gelieferte_serien(bauteil, auf.name if auf else None, pos.position_key if pos else None) + sammel
		von, bis = _serien_pruefen(text, menge, stellen, belegt, werte.get("teilenummer") or "")
	elif pos and pos.serien_von:
		von = _naechste_im_auftrag(auf.name, pos, [(x["von"], x["bis"]) for x in sammel])
		if not von:
			return werte
		bis = von + menge - 1
	else:
		return werte  # ohne Auftragsnummern bleiben sie leer, wenn keine angegeben ist
	sammel.append({"von": von, "bis": bis})
	werte.update({"serien_von": von, "serien_bis": bis, "serien_stellen": stellen})
	return werte


@frappe.whitelist(methods=["POST"])
def anlegen(kunde, positionen, bemerkung="", kundenbestellnr="", lieferdatum=None):
	"""Legt einen Lieferschein an und bucht die Mengen aus dem Fertigbauteil Lager ab. Ist weniger auf Lager, wird der Bestand
	negativ und gleicht sich aus, sobald die Fertigung einbucht.

	`positionen`: [{ bauteilId, menge, auftrag, auftragsposition, serienStart }], mit Auftrag oder frei aus den Bauteilen des Kunden."""
	nur_cnc()
	if isinstance(positionen, str):
		positionen = frappe.parse_json(positionen)
	if not positionen:
		frappe.throw(_("Der Lieferschein braucht mindestens eine Position."))
	k = frappe.get_doc("Kunde", kunde)
	doc = frappe.new_doc("Lieferschein")
	doc.kunde = k.name
	doc.status = "Bereit"
	doc.lieferdatum = lieferdatum or None
	doc.kundenbestellnr = (kundenbestellnr or "").strip()
	doc.lieferadresse = "\n".join(adresse_zeilen(k))
	doc.einleitung = EINLEITUNG
	doc.bemerkung = (bemerkung or "").strip()
	bereits = {}
	for p in positionen:
		doc.append("positionen", _position(k.name, p, bereits))
	doc.insert()
	for z in doc.positionen:
		lager.buchen(z.bauteil, -z.menge, "Lieferschein", lieferschein=doc.name, auftrag=z.auftrag or None)
	return lieferschein_ui(doc)


def _geladen(id):
	doc = frappe.get_doc("Lieferschein", id)
	doc.check_permission("write")
	return doc


@frappe.whitelist(methods=["POST"])
def geliefert_setzen(id):
	"""Markiert den Lieferschein als geliefert (Ware ist raus)."""
	nur_cnc()
	doc = _geladen(id)
	if doc.status != "Bereit":
		frappe.throw(_("Nur ein bereiter Lieferschein lässt sich als geliefert markieren."))
	doc.status = "Geliefert"
	doc.geliefert_am = today()
	doc.save()
	if doc.art == extern.LIEFERANT:
		extern.ware_ist_raus(doc)
	# Das PDF, wie es mit der Ware rausging, bleibt am Lieferschein
	from cnc_one.api.belegdruck import lieferschein_pdf_ablegen

	lieferschein_pdf_ablegen(doc, neu=True)
	return lieferschein_ui(doc)


@frappe.whitelist(methods=["POST"])
def stornieren(id):
	"""Storniert den Lieferschein und bucht die Mengen zurück ins Lager. Die gelieferte Menge im Auftrag sinkt entsprechend."""
	nur_cnc()
	doc = _geladen(id)
	if doc.status == "Storniert":
		frappe.throw(_("Der Lieferschein ist schon storniert."))
	if doc.art == extern.LIEFERANT:
		extern.storniert(doc)
	war_bereit = doc.status == "Bereit"
	doc.status = "Storniert"
	doc.save()
	if war_bereit:  # nie geliefert: PDF mit Vermerk STORNIERT; ein geliefertes bleibt, wie es war
		from cnc_one.api.belegdruck import lieferschein_pdf_ablegen

		lieferschein_pdf_ablegen(doc, neu=True)
	if doc.art != extern.LIEFERANT:
		for z in doc.positionen:
			lager.buchen(z.bauteil, z.menge, "Storno Lieferschein", lieferschein=doc.name, auftrag=z.auftrag or None)
	return lieferschein_ui(doc)


@frappe.whitelist(methods=["POST"])
def serien_setzen(id, idx, start=""):
	"""Seriennummern einer Position im bereiten Lieferschein ändern: ab `start` fortlaufend für die Liefermenge, leer = ohne
	Nummern. Geprüft wird, dass die Nummern noch nicht anders geliefert sind."""
	nur_cnc()
	doc = _geladen(id)
	if doc.status != "Bereit":
		frappe.throw(_("Seriennummern lassen sich nur ändern, solange der Lieferschein nicht geliefert ist."))
	z = next((x for x in doc.positionen if x.idx == int(idx)), None)
	if not z:
		frappe.throw(_("Die Position gibt es nicht."))
	text = str(start or "").strip()
	if not text:
		z.serien_von = z.serien_bis = 0
	else:
		stellen = z.serien_stellen or (frappe.db.get_value("Bauteil", z.bauteil, "serien_stellen") if z.bauteil else 0) or STANDARD_STELLEN
		# zum Lieferanten dürfen dieselben Teile mehrmals gehen (erst Härten, dann Eloxieren)
		belegt = [] if doc.art == extern.LIEFERANT else _gelieferte_serien(z.bauteil, z.auftrag, z.auftragsposition_key, ausser=(doc.name, z.idx))
		z.serien_von, z.serien_bis = _serien_pruefen(text, z.menge, stellen, belegt, z.teilenummer or "")
		z.serien_stellen = stellen
	doc.save()
	return lieferschein_ui(doc)
