"""7z-Archive lesen, ohne zusätzliches Paket (nur lzma, bz2 und zlib aus Python). Windows 11 und 7-Zip packen Anfragen gern so.

Gelesen wird, was für Zeichnungen und Modelle üblich ist: LZMA2, LZMA, BZip2, Deflate, ungepackt. Seltenes (Filter für
Programme, PPMd, geteilte Archive) meldet sich mit Klartext, mit Passwort geschützte Archive ebenso. Alle Längenangaben des
Archivs werden geprüft, bevor danach gelesen oder Speicher belegt wird: der Inhalt kommt von außen.

    for e in oeffnen(daten): e.pfad, e.groesse, e.lesen()
"""

import bz2
import lzma
import struct
import zlib

KENNUNG = b"7z\xbc\xaf\x27\x1c"
MAX_KOPF = 32 * 1024 * 1024
AES = b"\x06\xf1\x07\x01"
VERFAHREN = {
	b"\x00": "Copy", b"\x21": "LZMA2", b"\x03\x01\x01": "LZMA", b"\x04\x01\x08": "Deflate", b"\x04\x02\x02": "BZip2",
	b"\x03\x04\x01": "PPMd", b"\x04\x01\x09": "Deflate64", b"\x03": "Delta", b"\x03\x03\x01\x03": "BCJ", b"\x03\x03\x01\x1b": "BCJ2",
}


class Fehler(ValueError):
	"""Kein gültiges oder kein lesbares 7z-Archiv; der Text ist für den Benutzer."""


class Verschluesselt(Fehler):
	pass


class _Leser:
	def __init__(self, daten):
		self.d, self.p = daten, 0

	def bytes(self, n):
		if n < 0 or self.p + n > len(self.d):
			raise Fehler("Archiv ist beschädigt oder unvollständig")
		self.p += n
		return self.d[self.p - n:self.p]

	def byte(self):
		return self.bytes(1)[0]

	def u32(self):
		return struct.unpack("<I", self.bytes(4))[0]

	def zahl(self):
		"""Zahl mit veränderlicher Länge (1 bis 9 Bytes), wie im 7z-Format."""
		erstes, maske, wert = self.byte(), 0x80, 0
		for i in range(8):
			if not erstes & maske:
				return wert | (erstes & (maske - 1)) << (8 * i)
			wert |= self.byte() << (8 * i)
			maske >>= 1
		return wert

	def anzahl(self):
		"""Anzahl von Einträgen: nie mehr, als der Kopf Bytes hat."""
		n = self.zahl()
		if n > len(self.d):
			raise Fehler("Archiv ist beschädigt")
		return n

	def bits(self, n):
		roh = self.bytes((n + 7) // 8)
		return [bool(roh[i // 8] & (0x80 >> i % 8)) for i in range(n)]

	def pruefsummen(self, n):
		da = [True] * n if self.byte() else self.bits(n)
		return [self.u32() if x else None for x in da]

	def erwarte(self, wert):
		if self.byte() != wert:
			raise Fehler("Archiv ist beschädigt")


class _Block:
	"""Ein gepackter Datenstrom („Folder“) mit den Dateien, die hintereinander darin liegen."""

	def __init__(self, r):
		self.coder, self.aus = [], 0
		n = r.zahl()
		if not 1 <= n <= 8:
			raise Fehler("Archiv ist beschädigt")
		ein = 0
		self.einfach = True
		for _i in range(n):
			b = r.byte()
			kennung = bytes(r.bytes(b & 0x0F))
			rein, raus = (r.zahl(), r.zahl()) if b & 0x10 else (1, 1)
			if rein > 8 or raus > 8:
				raise Fehler("Archiv ist beschädigt")
			if (rein, raus) != (1, 1):
				self.einfach = False
			eigen = bytes(r.bytes(r.zahl())) if b & 0x20 else b""
			self.coder.append((kennung, eigen))
			ein += rein
			self.aus += raus
		self.paare = [(r.zahl(), r.zahl()) for _i in range(self.aus - 1)]
		self.pakete = ein - len(self.paare)
		if self.pakete < 1:
			raise Fehler("Archiv ist beschädigt")
		if self.pakete > 1:
			for _i in range(self.pakete):
				r.zahl()
		self.groessen, self.crc = [], None
		self.start = 0  # Lage der gepackten Daten im Archiv
		self.gepackt = 0

	@property
	def groesse(self):
		"""Größe am Ende der Kette: der Ausgang, der in keinen anderen Schritt führt."""
		innen = {aus for _ein, aus in self.paare}
		return next((g for i, g in enumerate(self.groessen) if i not in innen), 0)

	def verfahren(self):
		return [VERFAHREN.get(k, k.hex()) for k, _e in self.coder]

	def entpacken(self, archiv, grenze):
		if any(k == AES for k, _e in self.coder):
			raise Verschluesselt("mit Passwort geschützt")
		if not self.einfach or self.pakete != 1:
			raise Fehler(f"Packverfahren {' + '.join(self.verfahren())} wird nicht unterstützt")
		if max(self.groessen) > grenze:
			raise Fehler("zu groß zum Auspacken")
		daten = archiv[self.start:self.start + self.gepackt]
		if len(daten) != self.gepackt:
			raise Fehler("Archiv ist unvollständig")
		belegt = {ein for ein, _aus in self.paare}
		i = next((x for x in range(len(self.coder)) if x not in belegt), None)
		for _schritt in range(len(self.coder)):
			if i is None or i >= len(self.coder):
				raise Fehler("Archiv ist beschädigt")
			daten = _schritt_entpacken(*self.coder[i], daten, self.groessen[i])
			i = next((ein for ein, aus in self.paare if aus == i), None)
		if self.crc is not None and zlib.crc32(daten) != self.crc:
			raise Fehler("Prüfsumme stimmt nicht, Archiv ist beschädigt")
		return daten


def _schritt_entpacken(kennung, eigen, daten, groesse):
	verfahren = VERFAHREN.get(kennung, kennung.hex())
	# Das Wörterbuch braucht nie mehr Platz als das Ergebnis; so bestimmt nicht das Archiv, wie viel Speicher belegt wird
	platz = lambda n: min(max(n, 4096), max(groesse, 4096))  # noqa: E731
	try:
		if verfahren == "Copy":
			out = daten
		elif verfahren == "LZMA2":
			p = eigen[0]
			if p > 40:
				raise Fehler("Archiv ist beschädigt")
			buch = 0xFFFFFFFF if p == 40 else (2 | p & 1) << (p // 2 + 11)
			out = _lzma({"id": lzma.FILTER_LZMA2, "dict_size": platz(buch)}, daten, groesse)
		elif verfahren == "LZMA":
			p, buch = struct.unpack("<BI", eigen[:5])
			if p >= 225:
				raise Fehler("Archiv ist beschädigt")
			out = _lzma({"id": lzma.FILTER_LZMA1, "dict_size": platz(buch), "lc": p % 9, "lp": p // 9 % 5, "pb": p // 45}, daten, groesse)
		elif verfahren == "BZip2":
			out = _bz2(daten, groesse)
		elif verfahren == "Deflate":
			out = zlib.decompressobj(-15).decompress(daten, groesse) if groesse else b""
		else:
			raise Fehler(f"Packverfahren {verfahren} wird nicht unterstützt")
	except (lzma.LZMAError, zlib.error, OSError, EOFError, IndexError, struct.error) as e:
		raise Fehler("Archiv ist beschädigt") from e
	if len(out) != groesse:
		raise Fehler("Archiv ist beschädigt oder unvollständig")
	return out


def _lzma(filter_, daten, groesse):
	d = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[filter_])
	teile, rest = [], groesse
	while rest and not d.eof:
		x = d.decompress(daten, max_length=rest)
		daten = b""
		if not x:
			break
		teile.append(x)
		rest -= len(x)
	return b"".join(teile)


def _bz2(daten, groesse):
	# mehrere bzip2-Ströme hintereinander sind erlaubt (7-Zip mit mehreren Kernen)
	teile, rest = [], groesse
	while rest and daten:
		d = bz2.BZ2Decompressor()
		while rest and not d.eof:
			x = d.decompress(daten, max_length=rest)
			daten = b""
			if not x and d.needs_input:
				break
			teile.append(x)
			rest -= len(x)
		if not d.eof:
			break
		daten = d.unused_data
	return b"".join(teile)


def _stroeme(r):
	"""Beschreibung der gepackten Ströme: [(Block, [(Größe, Prüfsumme) je Datei])]"""
	paket_start, paket_groessen, bloecke, teile = 0, [], [], None
	while (t := r.byte()) != 0:
		if t == 0x06:
			paket_start, n = r.zahl(), r.anzahl()
			while (u := r.byte()) != 0:
				if u == 0x09:
					paket_groessen = [r.zahl() for _i in range(n)]
				elif u == 0x0A:
					r.pruefsummen(n)
				else:
					raise Fehler("Archiv ist beschädigt")
		elif t == 0x07:
			r.erwarte(0x0B)
			n = r.anzahl()
			if r.byte():
				raise Fehler("Aufbau des Archivs wird nicht unterstützt")
			bloecke = [_Block(r) for _i in range(n)]
			r.erwarte(0x0C)
			for b in bloecke:
				b.groessen = [r.zahl() for _i in range(b.aus)]
			while (u := r.byte()) != 0:
				if u != 0x0A:
					raise Fehler("Archiv ist beschädigt")
				for b, crc in zip(bloecke, r.pruefsummen(n), strict=True):
					b.crc = crc
		elif t == 0x08:
			teile = _teile(r, bloecke)
		else:
			raise Fehler("Archiv ist beschädigt")
	k, pos = 0, 32 + paket_start
	for b in bloecke:
		if k + b.pakete > len(paket_groessen):
			raise Fehler("Archiv ist beschädigt")
		b.start, b.gepackt = pos, paket_groessen[k]
		pos += sum(paket_groessen[k:k + b.pakete])
		k += b.pakete
	return list(zip(bloecke, teile if teile is not None else [[(b.groesse, b.crc)] for b in bloecke], strict=True))


def _teile(r, bloecke):
	anzahl = [1] * len(bloecke)
	t = r.byte()
	if t == 0x0D:
		anzahl = [r.anzahl() for _b in bloecke]
		if sum(anzahl) > len(r.d):
			raise Fehler("Archiv ist beschädigt")
		t = r.byte()
	groessen = []
	for b, n in zip(bloecke, anzahl, strict=True):
		vorn = [r.zahl() for _i in range(n - 1)] if t == 0x09 and n else []
		if n and len(vorn) != n - 1:
			raise Fehler("Archiv ist beschädigt")
		rest = b.groesse - sum(vorn)
		if n and rest < 0:
			raise Fehler("Archiv ist beschädigt")
		groessen.append([*vorn, rest] if n else [])
	if t == 0x09:
		t = r.byte()
	# Prüfsummen stehen nur für Dateien, deren Prüfsumme nicht schon die des Blocks ist
	offen = [not (n == 1 and b.crc is not None) for b, n in zip(bloecke, anzahl, strict=True)]
	summen = []
	while t != 0:
		if t != 0x0A:
			raise Fehler("Archiv ist beschädigt")
		summen = r.pruefsummen(sum(n for n, o in zip(anzahl, offen, strict=True) if o))
		t = r.byte()
	it = iter(summen)
	return [[(g, next(it, None) if o else b.crc) for g in gr] for b, gr, o in zip(bloecke, groessen, offen, strict=True)]


class Eintrag:
	def __init__(self, archiv, pfad, groesse, block=None, ab=0, crc=None, ordner=False):
		self._archiv, self.pfad, self.groesse, self._block, self._ab, self._crc, self.ordner = archiv, pfad, groesse, block, ab, crc, ordner

	@property
	def verschluesselt(self):
		return bool(self._block) and any(k == AES for k, _e in self._block.coder)

	def lesen(self):
		if not self._block:
			return b""
		daten = self._archiv.block(self._block)[self._ab:self._ab + self.groesse]
		if self._crc is not None and zlib.crc32(daten) != self._crc:
			raise Fehler("Prüfsumme stimmt nicht")
		return daten


class _Archiv:
	def __init__(self, daten, grenze):
		self.daten, self.grenze = daten, grenze
		self._offen, self._inhalt = None, b""

	def block(self, b):
		"""Immer nur der zuletzt gebrauchte Block bleibt im Speicher."""
		if self._offen is not b:
			self._offen, self._inhalt = None, b""
			self._inhalt = b.entpacken(self.daten, self.grenze)
			self._offen = b
		return self._inhalt


def oeffnen(daten, grenze=500 * 1024 * 1024):
	"""Verzeichnis eines 7z-Archivs als Liste von Einträgen (auch Ordner); entpackt wird erst mit `lesen()`.
	`grenze`: so viele Bytes darf ein Block entpackt höchstens haben."""
	if daten[:6] != KENNUNG:
		raise Fehler("kein 7z-Archiv")
	kopf = _Leser(daten)
	kopf.bytes(12)
	ab, laenge = struct.unpack("<QQ", kopf.bytes(16))
	crc = kopf.u32()
	if not laenge:
		return []
	if laenge > MAX_KOPF or 32 + ab + laenge > len(daten):
		raise Fehler("Archiv ist unvollständig")
	roh = daten[32 + ab:32 + ab + laenge]
	if zlib.crc32(roh) != crc:
		raise Fehler("Archiv ist beschädigt")
	# das Verzeichnis ist meist selbst gepackt
	for _i in range(4):
		r = _Leser(roh)
		t = r.byte()
		if t == 0x01:
			return _verzeichnis(r, _Archiv(daten, grenze))
		if t != 0x17:
			break
		bloecke = _stroeme(r)
		if not bloecke:
			break
		roh = bloecke[0][0].entpacken(daten, MAX_KOPF)
	raise Fehler("Archiv ist beschädigt")


def _verzeichnis(r, archiv):
	stroeme, eintraege = [], []
	while (t := r.byte()) != 0:
		if t == 0x04:
			stroeme = _stroeme(r)
		elif t == 0x05:
			eintraege = _dateien(r)
		elif t == 0x02:
			while r.byte() != 0:
				r.bytes(r.zahl())
		else:
			raise Fehler("Aufbau des Archivs wird nicht unterstützt")
	lage = []
	for block, dateien in stroeme:
		ab = 0
		for groesse, crc in dateien:
			lage.append((block, ab, groesse, crc))
			ab += groesse
	it, out = iter(lage), []
	for pfad, leer, ordner in eintraege:
		if leer:
			out.append(Eintrag(archiv, pfad, 0, ordner=ordner))
			continue
		x = next(it, None)
		if x is None:
			raise Fehler("Archiv ist beschädigt")
		block, ab, groesse, crc = x
		out.append(Eintrag(archiv, pfad, groesse, block, ab, crc))
	return out


def _dateien(r):
	"""[(Pfad, ohne Inhalt, Ordner)]"""
	n = r.anzahl()
	namen, leer, datei = [""] * n, [False] * n, []
	while (t := r.zahl()) != 0:
		e = _Leser(r.bytes(r.zahl()))
		if t == 0x11:
			if e.byte():
				raise Fehler("Aufbau des Archivs wird nicht unterstützt")
			text = e.d[1:].decode("utf-16-le", "replace").split("\0")
			if len(text) < n:
				raise Fehler("Archiv ist beschädigt")
			namen = text[:n]
		elif t == 0x0E:
			leer = e.bits(n)
		elif t == 0x0F:
			datei = e.bits(sum(leer))
	it = iter(datei)
	return [(name, x, x and not next(it, False)) for name, x in zip(namen, leer, strict=True)]
