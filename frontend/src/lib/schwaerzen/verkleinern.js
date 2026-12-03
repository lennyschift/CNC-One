/** Breiten der Zwischenstufen beim Verkleinern: halbieren, solange die Hälfte noch mindestens so breit ist wie das Ziel.
 *  Ein Browser verkleinert in einem Schritt um mehr als Faktor 2 mit Aussetzern (dünne Linien und Schrift brechen weg);
 *  jede Halbierung mittelt dagegen 2×2 Pixel – so bleibt die Vorschau so scharf wie die Zeichnung. */
export function verkleinerungsStufen(breite, zielBreite) {
  const stufen = [];
  let w = breite;
  while (zielBreite > 0 && Math.ceil(w / 2) >= zielBreite) {
    w = Math.ceil(w / 2);
    stufen.push(w);
  }
  return stufen;
}
