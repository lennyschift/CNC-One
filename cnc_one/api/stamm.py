"""Schnittstelle für Stammdaten. Liefert und speichert Daten in der Form, die die Oberfläche erwartet.

Alle Funktionen prüfen die Rechte über Frappe (Doctype-Berechtigungen), nicht über eigene Listen.
"""

import frappe
from frappe import _

CNC_ROLLEN = ("CNC Admin", "CNC Vertrieb", "CNC Fertigung", "CNC Buchhaltung", "System Manager")


def nur_cnc():
	frappe.only_for(CNC_ROLLEN)


# ----------------------------------------------------------------- Einstellungen je Benutzer
# Was die Oberfläche sich merkt (früher im Browser): Farbschema und welches Angebot die Workbench zuletzt offen hatte.
EINSTELLUNGEN = {
	"theme": ("dark", "light"),
	"workbenchAngebot": None,
	"workbenchAuswahl": None,
	"workbenchExport": None,  # was beim Excel-Export der Workbench ausgewählt ist (Kürzel mit Komma)
	"zielpreisZu": None,  # "1" = Abschnitt Zielpreis in der Workbench zugeklappt
}


def _default_key(key):
	return f"cnc_one_{key.lower()}"


def einstellungen(user=None):
	user = user or frappe.session.user
	return {k: frappe.defaults.get_user_default(_default_key(k), user) or "" for k in EINSTELLUNGEN}


@frappe.whitelist(methods=["POST"])
def einstellung_setzen(key, wert=""):
	"""Merkt sich eine Einstellung des angemeldeten Benutzers."""
	nur_cnc()
	if key not in EINSTELLUNGEN:
		frappe.throw(_("Unbekannte Einstellung {0}.").format(key))
	wert = str(wert or "")
	erlaubt = EINSTELLUNGEN[key]
	if erlaubt and wert not in erlaubt:
		frappe.throw(_("Ungültiger Wert für {0}.").format(key))
	if len(wert) > 140:
		frappe.throw(_("Der Wert ist zu lang."))
	if wert:
		frappe.defaults.set_user_default(_default_key(key), wert)
	else:
		frappe.defaults.clear_user_default(_default_key(key))
	return {key: wert}


# ----------------------------------------------------------------- Umrechnung Frappe <-> Oberfläche
def typ_ui(t):
	return "fremd" if t == "Fremd" else "intern"


def typ_db(t):
	return "Fremd" if t == "fremd" else "Intern"


def arbeitsgang_ui(r):
	return {
		"id": r.ag_id or r.name,
		"name": r.bezeichnung or "",
		"typ": typ_ui(r.typ),
		"maschine": r.maschine or "",
		"satz": r.satz or 0,
		"ruestMin": r.ruest_min or 0,
		"stueckMin": r.stueck_min or 0,
		"ruestDirekt": bool(r.get("ruest_direkt")),
		"ruestEuro": r.get("ruest_euro") or 0,
		"stueckDirekt": bool(r.get("stueck_direkt")),
		"stueckEuro": r.get("stueck_euro") or 0,
		"lieferant": r.lieferant or "",
		"fremdProStk": r.fremd_pro_stk or 0,
		"fremdEinmal": r.fremd_einmal or 0,
		"eigenProzent": r.get("eigen_prozent") or 0,
		"eigenEinmal": r.get("eigen_einmal") or 0,
		"anfrageId": r.anfrage or "",
		"serie": bool(r.serie),
		"hinweis": r.get("hinweis") or "",
		"eigenschaften": ag_eigenschaften(r.get("eigenschaften")),
	}


def ag_eigenschaften(wert):
	"""Gewählte Eigenschaften eines Arbeitsgangs (Behandlung): { Farbe: schwarz, Schichtdicke: 20 µm }, bereinigt."""
	if isinstance(wert, str):
		try:
			wert = frappe.parse_json(wert) if wert.strip() else {}
		except Exception:
			wert = {}
	if not isinstance(wert, dict):
		return {}
	aus = {}
	for k, v in list(wert.items())[:20]:
		k, v = str(k or "").strip()[:60], str(v or "").strip()[:140]
		if k and v:
			aus[k] = v
	return aus


def ag_text(name, eigenschaften=None):
	"""Arbeitsgang als Text für Anfragen, Lieferscheine usw.: „Eloxieren: schwarz, 20 µm“."""
	details = ", ".join(ag_eigenschaften(eigenschaften).values())
	return f"{name}: {details}" if name and details else (name or details)


def serienart_namen():
	"""Namen der Arbeitsgangarten, die Seriennummern anbringen (kleingeschrieben)."""
	return {(n or "").strip().lower() for n in frappe.get_all("Arbeitsgangart", filters={"serie": 1}, pluck="bezeichnung")}


def ist_serienart(name, namen=None):
	return (name or "").strip().lower() in (namen if namen is not None else serienart_namen())


def arbeitsgang_zeile(a):
	"""Eine Arbeitsgang-Zeile aus der Oberfläche als Werte für eine Child-Tabelle."""
	return {
		"ag_id": a.get("id") or frappe.generate_hash(length=10),
		"bezeichnung": (a.get("name") or "").strip(),
		"typ": typ_db(a.get("typ")),
		"maschine": a.get("maschine") or None,
		"satz": a.get("satz") or 0,
		"ruest_min": a.get("ruestMin") or 0,
		"stueck_min": a.get("stueckMin") or 0,
		"ruest_direkt": 1 if a.get("ruestDirekt") else 0,
		"ruest_euro": a.get("ruestEuro") or 0,
		"stueck_direkt": 1 if a.get("stueckDirekt") else 0,
		"stueck_euro": a.get("stueckEuro") or 0,
		"lieferant": a.get("lieferant") or None,
		"fremd_pro_stk": a.get("fremdProStk") or 0,
		"fremd_einmal": a.get("fremdEinmal") or 0,
		"eigen_prozent": a.get("eigenProzent") or 0,
		"eigen_einmal": a.get("eigenEinmal") or 0,
		"anfrage": a.get("anfrageId") or "",
		# ob der Arbeitsgang Seriennummern anbringt, ergibt sich allein aus der Arbeitsgangart (dem Namen)
		"serie": 1 if ist_serienart(a.get("name")) else 0,
		"hinweis": str(a.get("hinweis") or "").strip()[:1000],
		"eigenschaften": frappe.as_json(ag_eigenschaften(a.get("eigenschaften"))) if ag_eigenschaften(a.get("eigenschaften")) else None,
	}


def _werkstoffbaum():
	from cnc_one.api.werkstoff import baum

	return baum()


def kunde_ui(d):
	adresse = next((a for a in d.adressen if a.standard), None) or (d.adressen[0] if d.adressen else None)
	kontakt = next((k for k in d.kontakte if k.ist_rechnungskontakt), None) or (d.kontakte[0] if d.kontakte else None)
	return {
		"id": d.name,
		"name": d.kundenname,
		"kuerzel": d.kuerzel or "",
		"lieferantennr": d.lieferantennummer or "",
		"ustId": d.ust_id or "",
		"bestellPraefix": d.get("bestellnr_praefix") or "",
		"bankIban": d.get("bank_iban") or "",
		"adresse": [z for z in (adresse.strasse, " ".join(x for x in (adresse.plz, adresse.ort) if x)) if z] if adresse else [],
		"kontakt": {
			"name": " ".join(x for x in (kontakt.anrede, kontakt.vorname, kontakt.nachname) if x),
			"email": kontakt.email or "",
		} if kontakt else None,
		# Material-Vorgaben des Kunden (Mindestanforderungen an jedes Rohmaterial)
		"materialVorgabe": {"zeugnis": d.material_zeugnis or "", "pruefungen": [z.strip() for z in (d.material_pruefungen or "").splitlines() if z.strip()]},
		# alle Kontakte, zur Wahl des Ansprechpartners (Einkäufer) je Angebot
		"kontakte": [
			{"name": " ".join(x for x in (k.anrede, k.vorname, k.nachname) if x), "email": (k.email or "").lower(), "bereich": k.get("bereich") or "Einkauf"}
			for k in d.kontakte
		],
		# Revision im Dateinamen und beim Zeichnungsvergleich ausgeblendete Bereiche (api/revision.py)
		"revisionRegel": _json(d.get("revision_regel"), None),
		"vergleichAusblenden": _json(d.get("vergleich_ausblenden"), []),
	}


def vorlage_ui(d):
	return {
		"id": d.name,
		"name": d.vorlagenname,
		"kundeId": d.kunde or "",
		"arbeitsgaenge": [arbeitsgang_ui(r) for r in d.arbeitsgaenge],
	}


def _json(wert, leer):
	if isinstance(wert, str):
		try:
			return frappe.parse_json(wert) if wert.strip() else leer
		except Exception:
			return leer
	return wert if wert is not None else leer


def eigenschaften_liste(wert):
	"""Eigenschaften einer Behandlung: [{ name: Farbe, werte: [natur, schwarz] }, …], bereinigt, Namen eindeutig."""
	aus, namen = [], set()
	for e in _json(wert, []) or []:
		if not isinstance(e, dict):
			continue
		n = str(e.get("name") or "").strip()[:60]
		if not n or n.lower() in namen:
			continue
		namen.add(n.lower())
		werte = list(dict.fromkeys(str(x).strip()[:60] for x in (e.get("werte") or []) if str(x).strip()))[:60]
		aus.append({"name": n, "werte": werte})
	return aus[:20]


def schreibweisen_liste(wert):
	return list(dict.fromkeys(str(x).strip()[:80] for x in (_json(wert, []) or []) if str(x).strip()))[:60]


def verfahren_liste(wert):
	"""Verfahren einer Arbeitsgangart: [{ name, farben: [], schichten: [], schreibweisen: [] }], bereinigt. Schreibweisen:
	wie das Verfahren auf Zeichnungen steht (z. B. Eloxal, anodisiert), für die Zeichnungserkennung."""
	if isinstance(wert, str):
		try:
			wert = frappe.parse_json(wert) if wert.strip() else []
		except Exception:
			wert = []
	out = []
	for v in wert or []:
		if not isinstance(v, dict) or not str(v.get("name") or "").strip():
			continue
		liste = lambda k: [str(x).strip()[:60] for x in (v.get(k) or []) if str(x).strip()][:40]
		out.append({"name": str(v["name"]).strip()[:80], "farben": liste("farben"), "schichten": liste("schichten"), "schreibweisen": liste("schreibweisen")})
	return out[:60]


def leistungen_liste(wert):
	"""Was ein Lieferant liefert bzw. macht: { behandlungen: [{ art, werte: { Farbe: [schwarz] } }], iso: [], werkstoffe: [] }.
	Art = Behandlung (z. B. Eloxieren); Werte schränken je Eigenschaft ein, fehlt eine Eigenschaft, gilt alles. Für Rohmaterial: ISO-Gruppen
	(alle Werkstoffe der Gruppe) und/oder einzelne Werkstoffe. Dient dem Vorschlag passender Lieferanten bei Anfragen."""
	if isinstance(wert, str):
		try:
			wert = frappe.parse_json(wert) if wert.strip() else {}
		except Exception:
			wert = {}
	wert = wert if isinstance(wert, dict) else {}
	text = lambda x, n=80: str(x or "").strip()[:n]
	beh = []
	for b in wert.get("behandlungen") or []:
		if isinstance(b, dict) and text(b.get("art")):
			werte = {}
			for k, v in (b.get("werte") or {}).items() if isinstance(b.get("werte"), dict) else []:
				liste = [text(x, 60) for x in (v or []) if text(x, 60)][:40]
				if text(k, 60) and liste:
					werte[text(k, 60)] = liste
			beh.append({"art": text(b.get("art")), "werte": werte})
	iso = [g for g in ("P", "M", "K", "N", "S", "H", "O") if g in (wert.get("iso") or [])]
	werkstoffe = list(dict.fromkeys(text(w, 140) for w in (wert.get("werkstoffe") or []) if text(w)))[:200]
	return {"behandlungen": beh[:100], "iso": iso, "werkstoffe": werkstoffe}


def art_ui(d):
	return {
		"id": d.name, "name": d.bezeichnung, "typ": typ_ui(d.typ), "serie": bool(d.serie),
		"eigenschaften": eigenschaften_liste(d.get("eigenschaften")), "schreibweisen": schreibweisen_liste(d.get("schreibweisen")),
	}


# ----------------------------------------------------------------- Lesen
def _namen(doctype, filters=None, order_by="creation asc"):
	return frappe.get_list(doctype, filters=filters, pluck="name", order_by=order_by, limit_page_length=0)


@frappe.whitelist()
def bootstrap():
	"""Alles, was die Oberfläche beim Start braucht: Benutzer und Stammdaten."""
	nur_cnc()
	from cnc_one.api import anfrage, angebot, auftrag, bauteil, fertigung, firma, lager, lieferschein, mahnung, rechnung

	user = frappe.session.user
	return {
		"benutzer": {"id": user, "name": frappe.utils.get_fullname(user), "rollen": frappe.get_roles(user), "einstellungen": einstellungen(user)},
		**stammdaten(),
		"bauteile": bauteil.alle_ui(),
		"angebote": angebot.alle_ui(),
		"auftraege": auftrag.alle_ui(),
		"fertigung": fertigung.alle_ui(),
		"anfragen": anfrage.alle_ui(),
		"lieferscheine": lieferschein.alle_ui(),
		"rechnungen": rechnung.alle_ui(),
		"mahnungen": mahnung.alle_ui(),
		"firma": firma.firma_ui(),
		"lager": lager.bestand_ui(),
	}


def schreibweisen(text):
	"""Schreibweisen eines Rohmaterials auf Zeichnungen (eine je Zeile) als Liste."""
	return [z.strip() for z in (text or "").splitlines() if z.strip()]


def spezifikation_ui(r):
	"""Werkstoffspezifikation (Norm des Kunden oder allgemein) für die Oberfläche."""
	return {
		"id": r.name, "name": r.name, "material": r.material or "", "kundeId": r.kunde or "", "zustand": r.zustand or "", "ausfuehrung": r.ausfuehrung or "",
		"zeugnis": r.zeugnis or "", "pruefungen": schreibweisen(r.pruefungen), "schreibweisen": schreibweisen(r.schreibweisen), "bemerkung": r.bemerkung or "",
		"aktiv": bool(r.aktiv),
	}


def spezifikationen():
	felder = ["name", "material", "kunde", "zustand", "ausfuehrung", "zeugnis", "pruefungen", "schreibweisen", "bemerkung", "aktiv"]
	return [spezifikation_ui(r) for r in frappe.get_list("Werkstoffspezifikation", filters={"aktiv": 1}, fields=felder, order_by="name asc", limit_page_length=0)]


def stammdaten():
	return {
		"kunden": [kunde_ui(frappe.get_doc("Kunde", n)) for n in _namen("Kunde", {"aktiv": 1})],
		"lieferanten": [
			{"id": r.name, "name": r.name, "leistung": r.leistung or "", "leistungen": leistungen_liste(r.leistungen)}
			for r in frappe.get_list("Lieferant", filters={"aktiv": 1}, fields=["name", "leistung", "leistungen"], order_by="name asc", limit_page_length=0)
		],
		"maschinen": [
			{"name": r.name, "satz": r.satz or 0, "arbeitsgaenge": schreibweisen(r.arbeitsgaenge), "automation": bool(r.automation), "stundenTag": r.stunden_tag or 8, "steuerung": r.steuerung or ""}
			for r in frappe.get_list("Maschine", filters={"aktiv": 1}, fields=["name", "satz", "arbeitsgaenge", "automation", "stunden_tag", "steuerung"], order_by="name asc", limit_page_length=0)
		],
		"materialien": [
			{
				"name": r.name, "preisKg": r.preis_kg or 0, "dichte": r.dichte or 0, "schreibweisen": schreibweisen(r.schreibweisen), "isoGruppe": r.iso_gruppe or "",
				"kurz": r.kurzname or "", "zustaende": schreibweisen(r.zustaende), "formen": schreibweisen(r.formen),
			}
			for r in frappe.get_list("Material", filters={"aktiv": 1}, fields=["name", "preis_kg", "dichte", "schreibweisen", "iso_gruppe", "kurzname", "zustaende", "formen"], order_by="name asc", limit_page_length=0)
		],
		"spezifikationen": spezifikationen(),
		"werkstoffbaum": _werkstoffbaum(),
		"arten": [art_ui(frappe.get_doc("Arbeitsgangart", n)) for n in _namen("Arbeitsgangart", {"aktiv": 1})],
		"vorlagen": [vorlage_ui(frappe.get_doc("Arbeitsplan Vorlage", n)) for n in _namen("Arbeitsplan Vorlage")],
	}


# ----------------------------------------------------------------- Arbeitsgangarten
@frappe.whitelist(methods=["POST"])
def art_speichern(name, typ="intern", id=None, eigenschaften=None, schreibweisen=None):
	nur_cnc()
	if id:
		doc = frappe.get_doc("Arbeitsgangart", id)
	else:
		doc = frappe.new_doc("Arbeitsgangart")
	doc.bezeichnung = name
	doc.typ = typ_db(typ)
	if eigenschaften is not None:
		doc.eigenschaften = frappe.as_json(eigenschaften_liste(eigenschaften))
	if schreibweisen is not None:
		doc.schreibweisen = frappe.as_json(schreibweisen_liste(schreibweisen))
	doc.save() if id else doc.insert()
	return art_ui(doc)


@frappe.whitelist(methods=["POST"])
def art_loeschen(id):
	nur_cnc()
	frappe.delete_doc("Arbeitsgangart", id)
	return {"id": id}


# ----------------------------------------------------------------- Vorlagen
@frappe.whitelist(methods=["POST"])
def vorlage_speichern(vorlage):
	"""Legt eine Vorlage an oder aktualisiert sie. `vorlage` hat die Form der Oberfläche."""
	nur_cnc()
	if isinstance(vorlage, str):
		vorlage = frappe.parse_json(vorlage)
	if vorlage.get("id") and frappe.db.exists("Arbeitsplan Vorlage", vorlage["id"]):
		doc = frappe.get_doc("Arbeitsplan Vorlage", vorlage["id"])
	else:
		doc = frappe.new_doc("Arbeitsplan Vorlage")
	doc.vorlagenname = (vorlage.get("name") or "").strip() or _("Neue Vorlage")
	doc.kunde = vorlage.get("kundeId") or None
	doc.set("arbeitsgaenge", [])
	for a in vorlage.get("arbeitsgaenge") or []:
		doc.append("arbeitsgaenge", arbeitsgang_zeile(a))
	doc.save() if doc.get("name") and not doc.is_new() else doc.insert()
	return vorlage_ui(doc)


@frappe.whitelist(methods=["POST"])
def vorlage_loeschen(id):
	nur_cnc()
	frappe.delete_doc("Arbeitsplan Vorlage", id)
	return {"id": id}
