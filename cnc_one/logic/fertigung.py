"""Regeln der Fertigung. Muss dasselbe regeln wie frontend/src/lib/fertigung.js.

Alle Funktionen arbeiten auf Zeilen mit den Feldern der Doctypes Fertigungsarbeitsgang (ag_id, gebucht, status, typ)
und Fertigungssendung (ag_id, menge, datum_weg, datum_zurueck).
"""


def _n(wert):
	return int(wert or 0)


def produziert(ags):
	"""Stückzahl, die alle Arbeitsgänge durchlaufen hat (Minimum der gebuchten Mengen)."""
	return min(_n(a.gebucht) for a in ags) if ags else 0


def ueberproduktion(menge, prod):
	"""Mehr als bestellt produziert: der Rest geht später ins Lager."""
	return max(0, prod - _n(menge))


def fremd_gebucht(sendungen):
	"""Fremdvergabe: gebucht ist, was vom Lieferanten zurück ist."""
	return sum(_n(s.menge) for s in sendungen if s.datum_zurueck)


def gesendet(sendungen):
	return sum(_n(s.menge) for s in sendungen)


def noch_nicht_gesendet(menge, sendungen):
	return max(0, _n(menge) - gesendet(sendungen))


def nachzuholen(ags, ag_id, neue_gesamt):
	"""Wird in einem Arbeitsgang auf `neue_gesamt` gebucht, gelten alle früheren mindestens bis zu dieser Menge
	als erledigt. Liefert die dafür nötigen Nachbuchungen als Liste von (ag_id, delta)."""
	i = next((k for k, a in enumerate(ags) if a.ag_id == ag_id), -1)
	out = []
	for a in ags[: max(i, 0)]:
		delta = neue_gesamt - _n(a.gebucht)
		if delta > 0:
			out.append((a.ag_id, delta))
	return out


def auto_status(ags, menge):
	"""Status aus dem Stand der Arbeitsgänge. Ohne Arbeitsgänge bleibt das Bauteil offen."""
	if ags and all(_n(a.gebucht) >= _n(menge) for a in ags):
		return "Fertig"
	if any(_n(a.gebucht) > 0 or a.status == "Läuft" for a in ags):
		return "In Fertigung"
	return "Offen"


def arbeitsgang_status(ag, menge, sendungen):
	if _n(ag.gebucht) >= _n(menge):
		return "Fertig"
	unterwegs = any(s.datum_weg and not s.datum_zurueck for s in sendungen)
	if _n(ag.gebucht) > 0 or unterwegs:
		return "Läuft"
	return "Offen"


# ----------------------------------------------------------------- Termine
def arbeitstage_zurueck(datum, tage):
	"""`tage` Arbeitstage (Mo–Fr) vor `datum`; Samstag/Sonntag zählen nicht. Ein Termin am Wochenende rückt zuerst auf den Freitag davor."""
	from datetime import timedelta

	from frappe.utils import getdate

	if not datum:
		return None
	d = getdate(datum)
	while d.weekday() >= 5:
		d -= timedelta(days=1)
	for _i in range(max(0, _n(tage))):
		d -= timedelta(days=1)
		while d.weekday() >= 5:
			d -= timedelta(days=1)
	return d


def arbeitstage_vor(datum, tage):
	"""Umkehrung: `tage` Arbeitstage nach `datum` (für „Liefertermin beim Kunden verschieben“)."""
	from datetime import timedelta

	from frappe.utils import getdate

	if not datum:
		return None
	d = getdate(datum)
	for _i in range(max(0, _n(tage))):
		d += timedelta(days=1)
		while d.weekday() >= 5:
			d += timedelta(days=1)
	return d


def versand_vorlauf():
	import frappe

	wert = frappe.db.get_single_value("Fertigung Einstellungen", "versand_vorlauf")
	return 2 if wert is None or wert == "" else max(0, _n(wert))


def fertig_bis_setzen(doc, vorlauf=None):
	"""„Fertig bis“ = Liefertermin beim Kunden minus Versandvorlauf, außer es wurde von Hand gesetzt (fertig_bis_fest)."""
	if doc.get("fertig_bis_fest") and doc.get("fertig_bis"):
		return
	doc.fertig_bis_fest = 0
	doc.fertig_bis = arbeitstage_zurueck(doc.get("termin"), versand_vorlauf() if vorlauf is None else vorlauf)


def termin_an_fertigung(auftrag, position_key, termin):
	"""Liefertermin beim Kunden einer Auftragsposition ins Fertigungsbauteil übernehmen; „Fertig bis“ rutscht mit
	(außer es wurde von Hand gesetzt)."""
	import frappe
	from frappe.utils import getdate

	zeile = frappe.db.get_value("Fertigungsbauteil", {"auftrag": auftrag, "auftragsposition_key": position_key}, ["name", "termin", "fertig_bis", "fertig_bis_fest"], as_dict=True)
	if not zeile:
		return
	neu = getdate(termin) if termin else None
	if (getdate(zeile.termin) if zeile.termin else None) == neu:
		return
	werte = {"termin": neu}
	if not (zeile.fertig_bis_fest and zeile.fertig_bis):
		werte.update({"fertig_bis": arbeitstage_zurueck(neu, versand_vorlauf()), "fertig_bis_fest": 0})
	frappe.db.set_value("Fertigungsbauteil", zeile.name, werte)
