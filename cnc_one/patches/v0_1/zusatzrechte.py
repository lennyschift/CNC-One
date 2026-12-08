from cnc_one.setup import rollen


def execute():
	"""Zusatzrechte je Benutzer als Rollen anlegen (zuerst: CNC Prüfbericht)."""
	rollen.anlegen()
