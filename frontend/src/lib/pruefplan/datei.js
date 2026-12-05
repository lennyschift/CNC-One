// Ausgaben vom Server ({ name, typ, inhalt (base64) }) herunterladen oder im neuen Tab zeigen.
export function blobAus(r) {
  const bin = atob(r.inhalt);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type: r.typ });
}

export function herunterladen(r) {
  const url = URL.createObjectURL(blobAus(r));
  const a = document.createElement('a');
  a.href = url;
  a.download = r.name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function ansehen(r) {
  const url = URL.createObjectURL(blobAus(r));
  window.open(url, '_blank', 'noopener');
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}

/** Zufälliger Schlüssel für ein neues Merkmal (12 Zeichen 0-9a-f), wie ihn der Server erwartet. */
export function neuerKey() {
  return Array.from(crypto.getRandomValues(new Uint8Array(6)), (b) => b.toString(16).padStart(2, '0')).join('');
}
