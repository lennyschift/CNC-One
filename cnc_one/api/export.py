"""Excel-Ausgaben aus der Oberfläche: die Oberfläche stellt die Tabelle zusammen (Spalten, Zeilen, Zahlenart), hier
wird nur die Datei geschrieben. Erst die Workbench (lib/workbenchExport.js)."""

import base64
import io
import json
import re

import frappe
from frappe import _

from cnc_one.logic import zeichnungsschutz

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# Zahlenformate je Spaltenart
FORMAT = {
	"zahl": "0",
	"eur": '#,##0.00 "€"',
	"eurh": '#,##0.00 "€/h"',
	"min": "0.0",
	"h": "0.00",
	"kg": "0.000",
	"prozent": '0.0 "%"',
}
ARTEN = {"text", *FORMAT}
MAX_ZEILEN = 5000
MAX_SPALTEN = 80


def _wert(v, art):
	if v is None or v == "":
		return None
	if art != "text" and isinstance(v, (int, float)) and not isinstance(v, bool):
		return v
	return str(v)[:2000]


def _zelle(ws, r, j, v):
	"""Zelle schreiben. Text bleibt immer Text, auch mit = + - @ am Anfang (keine Formel, kein sichtbares Apostroph)."""
	c = ws.cell(r, j, v)
	if isinstance(v, str):
		c.data_type = "s"
	return c


def _blattname(name, vergeben):
	n = re.sub(r"[\[\]:*?/\\]", "-", str(name or "Tabelle"))[:31] or "Tabelle"
	basis, i = n, 2
	while n in vergeben:
		n = f"{basis[:28]} {i}"
		i += 1
	vergeben.add(n)
	return n


# Gestaltung je Zeile (Zeile als {stil, werte, arten}); einfache Listen sind „normal“
STILE = {"titel", "kopf", "abschnitt", "normal", "leise", "summe", "preis", "leer"}


def tabelle_xlsx(blaetter):
	"""Blätter [{name, kopf: [[k, v]], spalten: [{titel, art, breite}], ohneKopf, zeilen, summe: […]|None, fixiert}] → xlsx.

	Eine Zeile ist eine Liste von Werten oder {stil, werte, arten}: stil gestaltet die Zeile (Bauteil-Titel, Spaltenkopf
	eines Blocks, Abschnitt, Summe, Stückpreis …), arten legt die Zahlenart je Zelle fest (sonst die der Spalte)."""
	from openpyxl import Workbook
	from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
	from openpyxl.utils import get_column_letter

	if not isinstance(blaetter, list) or not blaetter or len(blaetter) > 10:
		frappe.throw(_("Keine Tabelle zum Exportieren."))
	wb = Workbook()
	wb.remove(wb.active)
	vergeben = set()
	kopf_fuellung = PatternFill("solid", fgColor="FFEEF0F3")
	titel_fuellung = PatternFill("solid", fgColor="FF1F2328")
	preis_fuellung = PatternFill("solid", fgColor="FFFDECEC")
	linie = Border(top=Side(style="thin", color="FF9AA0A6"))
	duenn = Border(bottom=Side(style="hair", color="FFD0D4D9"))
	for b in blaetter:
		spalten = (b.get("spalten") or [])[:MAX_SPALTEN]
		arten = [s.get("art") if s.get("art") in ARTEN else "text" for s in spalten]
		ws = wb.create_sheet(_blattname(b.get("name"), vergeben))
		r = 1
		for k, v in (b.get("kopf") or [])[:20]:
			_zelle(ws, r, 1, _wert(k, "text")).font = Font(bold=True)
			_zelle(ws, r, 2, _wert(v, "text"))
			r += 1
		if r > 1:
			r += 1
		ohne_kopf = bool(b.get("ohneKopf"))
		titel_zeile = r if not ohne_kopf else r - 1
		if not ohne_kopf:
			for j, s in enumerate(spalten, start=1):
				c = _zelle(ws, r, j, _wert(s.get("titel"), "text"))
				c.font = Font(bold=True)
				c.fill = kopf_fuellung
				c.alignment = Alignment(wrap_text=True, vertical="top")
		else:
			r -= 1
		for zeile in (b.get("zeilen") or [])[:MAX_ZEILEN]:
			r += 1
			stil, werte, eigene = "normal", zeile, None
			if isinstance(zeile, dict):
				stil = zeile.get("stil") if zeile.get("stil") in STILE else "normal"
				werte = zeile.get("werte") or []
				eigene = zeile.get("arten") if isinstance(zeile.get("arten"), list) else None
			if not isinstance(werte, list):
				werte = []
			for j, art in enumerate(arten, start=1):
				if eigene and j - 1 < len(eigene) and eigene[j - 1] in ARTEN:
					art = eigene[j - 1]
				v = _wert(werte[j - 1] if j - 1 < len(werte) else None, art if stil not in ("kopf", "abschnitt", "titel") or j > 2 else "text")
				c = _zelle(ws, r, j, v)
				if art in FORMAT and isinstance(v, (int, float)):
					c.number_format = FORMAT[art]
				if stil == "titel":
					c.font = Font(bold=True, size=12, color="FFFFFFFF")
					c.fill = titel_fuellung
					c.alignment = Alignment(vertical="center")
				elif stil == "kopf":
					c.font = Font(bold=True, size=9, color="FF5F6368")
					c.fill = kopf_fuellung
					c.alignment = Alignment(horizontal="left" if j <= 2 else "right", vertical="center")
				elif stil == "abschnitt":
					c.font = Font(bold=True, size=9, color="FFC8102E")
					if j > 2:
						c.alignment = Alignment(horizontal="right")
				elif stil == "summe":
					c.font = Font(bold=True)
					c.border = linie
				elif stil == "preis":
					c.font = Font(bold=True, size=12)
					c.fill = preis_fuellung
				elif stil == "leise":
					c.font = Font(color="FF80868B", size=9)
				elif stil == "normal":
					c.border = duenn
					if j == 2:
						c.font = Font(color="FF5F6368", size=9)
						c.alignment = Alignment(wrap_text=True, vertical="top")
			if stil == "titel":
				ws.row_dimensions[r].height = 22
		summe = b.get("summe")
		if isinstance(summe, list):
			r += 1
			for j, art in enumerate(arten, start=1):
				v = _wert(summe[j - 1] if j - 1 < len(summe) else None, art)
				c = _zelle(ws, r, j, v)
				c.font = Font(bold=True)
				c.border = linie
				if art in FORMAT and isinstance(v, (int, float)):
					c.number_format = FORMAT[art]
		for j, s in enumerate(spalten, start=1):
			try:
				breite = max(4, min(60, float(s.get("breite") or 12)))
			except (TypeError, ValueError):
				breite = 12
			ws.column_dimensions[get_column_letter(j)].width = breite
		if not ohne_kopf:
			ws.row_dimensions[titel_zeile].height = 32
		fix = b.get("fixiert") or 0
		fix = fix if isinstance(fix, int) and 0 <= fix <= len(spalten) else 0
		ws.freeze_panes = ws.cell(1 if ohne_kopf else titel_zeile + 1, fix + 1)
		ws.sheet_view.showGridLines = not ohne_kopf
		if spalten and b.get("zeilen") and not ohne_kopf:
			ws.auto_filter.ref = f"A{titel_zeile}:{get_column_letter(len(spalten))}{titel_zeile + len(b['zeilen'][:MAX_ZEILEN])}"
	out = io.BytesIO()
	wb.save(out)
	return out.getvalue()


def _dateiname(name):
	n = re.sub(r'[\\/:*?"<>|\r\n]+', "-", str(name or "Export.xlsx")).strip()[:150] or "Export.xlsx"
	return n if n.lower().endswith(".xlsx") else n + ".xlsx"


@frappe.whitelist(methods=["POST"])
def excel(daten):
	"""Tabelle aus der Oberfläche als Excel-Datei: { name, typ, inhalt (base64) }. Nur fürs Büro (Preise)."""
	frappe.only_for(("CNC Admin", "CNC Vertrieb", "CNC Buchhaltung", "System Manager"))
	zeichnungsschutz.nur_buero()
	d = json.loads(daten) if isinstance(daten, str) else daten
	if not isinstance(d, dict):
		frappe.throw(_("Keine Tabelle zum Exportieren."))
	inhalt = tabelle_xlsx(d.get("blaetter"))
	return {"name": _dateiname(d.get("dateiname")), "typ": XLSX, "inhalt": base64.b64encode(inhalt).decode()}
