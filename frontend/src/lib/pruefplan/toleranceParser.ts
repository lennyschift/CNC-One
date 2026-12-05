import { passungMm } from "./toleranz";

// Erkennung aus dem Übergabe-Werkzeug (Ballooning). Liefert die Form des Werkzeugs (tolerance.mode …);
// in ein Prüfmerkmal übersetzt wird es in merkmal.ts. Passungen kommen aus den gemeinsamen Normtabellen.
export type ToleranceMode = "symmetric" | "asymmetric" | "general" | "none";
export interface Tolerance {
  mode: ToleranceMode;
  symmetric?: number;
  upper?: number;
  lower?: number;
}

function lookupFitTolerance(nominal: number, fitCode: string): { upper: number; lower: number } | null {
  const p = passungMm(nominal, fitCode);
  return p ? { upper: p[0], lower: p[1] } : null;
}

export interface ParsedDimension {
  nominal: number;
  tolerance: Tolerance;
  unit: string;
  /** True for a "(123,4)" reference/theoretical dimension — by drawing convention these are never toleranced. */
  isReference?: boolean;
  /** "⌀" or "R" when the dimension carried a diameter/radius marker that survived text extraction. */
  symbol?: string;
  /** From a trailing "(4x)"/"(4×)" repeat-count marker, e.g. 4 holes of the same size. */
  quantity?: number;
  /** Set when this was recognized as a surface-roughness callout ("Ra 3,2" / "Rz 6,3") rather than a linear dimension. */
  roughnessType?: "Ra" | "Rz";
  /** Set when this was recognized as a chamfer callout ("4x45°"). `nominal` is the chamfer depth; the angle is kept here. */
  chamferAngle?: number;
  /** ISO 286 fit code ("H7", "js6", …) when the tolerance was resolved (or attempted) from a fit designation. */
  fitCode?: string;
  /** Set when this was recognized as a metric thread ("M4", "M8x1"). `nominal` is the thread's nominal diameter. */
  threadDesignation?: string;
  threadPitch?: number;
  /** Gewindetiefe und Kernlochtiefe aus „M8×12/18“. */
  threadDepth?: number;
  drillDepth?: number;
  /** Ein unbekanntes Zeichen (Symbolschrift der CAD, privater Unicode-Bereich) vor der Zahl wurde als Ø gedeutet. */
  symbolGeraten?: boolean;
}

/** Durchmesserzeichen kommen je nach CAD als Ø, ø, ⌀, ∅, Φ, φ, ϕ, ⌽ oder AutoCAD „%%c“ aus der Textschicht, aus
 * Symbolschriften ohne Unicode-Zuordnung als Zeichen im privaten Bereich (U+E000–U+F8FF). Alles wird zu „⌀“; ein
 * privates Zeichen direkt vor einer Zahl gilt als geraten (Hinweis in der Oberfläche). Steht das Zeichen hinter der
 * Zahl (gedrehter Text, andere Lesereihenfolge), wird es nach vorn geholt. */
const DURCHMESSER_ZEICHEN = /[ØøΦφϕ∅⌽\u2300]/g;
export function durchmesserVereinheitlichen(text: string): { text: string; geraten: boolean } {
  let t = text.replace(/%%[cC]/g, "⌀").replace(DURCHMESSER_ZEICHEN, "⌀");
  let geraten = false;
  if (/^[\uE000-\uF8FF]\s*\d/.test(t)) {
    t = t.replace(/^[\uE000-\uF8FF]\s*/, "⌀");
    geraten = true;
  }
  const hinten = /^(\d[^⌀]*?)\s*⌀$/.exec(t);
  if (hinten) t = `⌀${hinten[1]}`;
  return { text: t, geraten };
}

const NUM_UNSIGNED = String.raw`\d+(?:\.\d+)?`;
const NOMINAL = String.raw`-?${NUM_UNSIGNED}`;
const SIGNED = String.raw`[+-]\s*${NUM_UNSIGNED}`;
// optional leading GD&T-ish marker: diameter (Ø/⌀) or radius (R followed by a digit)
const PREFIX = String.raw`(?:[Ø⌀]|R(?=\d))?\s*`;
const UNIT = String.raw`(mm|cm|°|deg)?`;
const DEFAULT_UNIT = "mm";

const ASYMMETRIC_RE = new RegExp(
  `^${PREFIX}(${NOMINAL})\\s*(${SIGNED})\\s*/?\\s*(${SIGNED})\\s*${UNIT}\\s*$`,
  "i",
);
// A drawing sometimes writes the untoleranced side of an asymmetric
// tolerance as a bare "0" instead of "+0"/"-0" ("7 +0.1 0" -> upper +0.1,
// lower 0). Deliberately its own anchored pattern rather than folding a
// bare-zero option into SIGNED above: doing that once let the regex engine
// backtrack a bare "0" out of the *tail* of an unrelated larger number,
// misreading a plain min-max range like "19.98-20.00" as delta "-20" plus a
// stray bare "0". Requiring mandatory whitespace (`\s+`, not `\s*`) around
// the "0" here rules that out — a token starting right after whitespace can
// never be a suffix carved out of the previous token.
const ASYMMETRIC_BARE_ZERO_RE = new RegExp(
  `^${PREFIX}(${NOMINAL})\\s+(?:(${SIGNED})\\s+0(?:\\.0+)?|0(?:\\.0+)?\\s+(${SIGNED}))\\s*${UNIT}\\s*$`,
  "i",
);
const SYMMETRIC_RE = new RegExp(
  `^${PREFIX}(${NOMINAL})\\s*(?:±|\\+/-|\\+-)\\s*(${NUM_UNSIGNED})\\s*${UNIT}\\s*$`,
  "i",
);
// A hyphen-separated pair of numbers — ambiguous on its own between a
// min-max range ("19.98-20.00") and a one-sided tolerance written without a
// space before the sign ("1,5-0,2" meaning 1.5 with upper=0/lower=-0.2).
// Resolved by magnitude in tryRange: a "delta" is always much smaller than
// its nominal, which a genuine range's two endpoints never are.
const RANGE_RE = new RegExp(`^${PREFIX}(${NOMINAL})\\s*-\\s*(${NUM_UNSIGNED})\\s*${UNIT}\\s*$`, "i");
// Two bare numbers with nothing but whitespace between them and no other
// text — this is what's left after normalizing "51 ±0,05" once the ± glyph
// itself failed to extract from the PDF's text layer (see below), *or* when
// the tolerance sub-text happens to have been read before the nominal
// (order in the extracted string isn't reliable for tightly stacked CAD
// text, so both orders are tried — see tryImplicitSymmetric).
const TWO_NUM_RE = new RegExp(`^${PREFIX}(${NOMINAL})\\s+(${NOMINAL})\\s*${UNIT}\\s*$`, "i");
const PLAIN_RE = new RegExp(`^${PREFIX}(${NOMINAL})\\s*${UNIT}\\s*$`, "i");
// A one-sided tolerance written with a single leading "+" and nothing else
// ("12,2 + 0,05" -> nominal 12.2, upper +0.05, lower 0). Distinct from
// ASYMMETRIC_RE, which requires *two* signed deltas ("+0.1 -0.05") — this is
// the plus-sign mirror of the hyphen-based one-sided case already handled
// inside tryRange ("1,5- 0,2" -> upper 0, lower -0.2).
const PLUS_ONE_SIDED_RE = new RegExp(`^${PREFIX}(${NOMINAL})\\s*\\+\\s*(${NUM_UNSIGNED})\\s*${UNIT}\\s*$`, "i");
// Not anchored to the whole string — a roughness spec is often drag-selected
// together with a neighbouring surface-treatment note ("glasperlengestrahlt
// Ra 3,2"), so this looks for the pattern anywhere. The lookbehind (reject
// if immediately preceded by a letter) keeps it from firing on an unrelated
// word that merely contains "ra"/"rz" followed by a digit (e.g. "Reparatur5").
const ROUGHNESS_RE = /(?<![A-Za-z])(Ra|Rz)\s*(\d+(?:\.\d+)?)\s*(µm|um|μm)?/i;
// "M4" / "M 4" / "M8x1" / "M6x0,75" — a metric thread designation. The "M"
// is intentionally uppercase-only and NOT case-insensitive: lowercase "m"
// means millimetres, not "metric thread". Tried before the generic datum-
// letter stripping below, which would otherwise treat a standalone "M" as a
// stray datum reference and silently drop it. An optional single trailing
// letter is consumed here too, since a datum ref can immediately follow a
// thread callout ("M8x1 A").
// Erweitert: Tiefenangaben „M8×12/18“ (Gewindetiefe 12, Kernlochtiefe 18), „M8x1x15“, Toleranzklasse „M8x1-6H“.
// Die erste Zahl nach „x“ ist die Steigung, wenn sie klein ist (≤ 6 und kleiner als der halbe Durchmesser), sonst eine Tiefe.
const THREAD_RE = /^M\s*(\d+(?:\.\d+)?)((?:\s*[x×]\s*\d+(?:\.\d+)?){0,3})\s*(?:\/\s*(\d+(?:\.\d+)?))?\s*(?:-?\s*(\d[A-Za-z]{1,2}(?:\d[A-Za-z])?))?\s*(?:[A-Za-z])?$/;
// "4x45°" / "4x45n" (chamfer: depth × angle) — the trailing angle-unit
// character is matched loosely (`.?`) rather than requiring "°" literally,
// since that glyph is one CAD symbol-font subsets frequently mis-encode or
// drop entirely during text extraction (the digits around it still come
// through fine).
const CHAMFER_RE = /^(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*.?$/i;
// A nominal followed directly by an ISO 286 fit code, e.g. "10 H7" / "10H7"
// / "8js6". Letter case matters (H7 ≠ h7), so — unlike every other pattern
// here — this one is intentionally case-sensitive.
const FIT_RE = new RegExp(`^${PREFIX}(${NOMINAL})\\s*([A-Za-z]{1,2}\\d{1,2})\\s*$`);

/**
 * Matches a standalone single letter (either case) — almost always a GD&T
 * datum reference or a stray note-circle callout sitting next to a
 * dimension's leader/arrow, never part of the value itself. Runs after the
 * thread check above, since that already consumes a leading "M" together
 * with any trailing datum letter when it's genuinely a thread callout.
 */
const DATUM_LETTER_RE = /(^|\s)[A-Za-z](?=\s|$)/g;
/** A leading diameter or radius marker, kept separate from PREFIX so it can
 * be captured (as `symbol`) rather than just discarded. Radius only matches
 * when a digit follows — possibly after some whitespace, since a radius
 * symbol drawn in its own little font run and later re-attached by
 * textExtraction's adjacent-symbol matching always comes back with a space
 * in between (the join between separate text items is never tight) — so it
 * can't be confused with a bare "R" used as a datum reference elsewhere,
 * which is never immediately followed by a number at all. */
const LEADING_SYMBOL_RE = /^(?:([Ø⌀])|(R)\s*(?=\d))\s*/;
/** A trailing "(4x)" / "(4×)" repeat-count marker, e.g. "Ø5,5 (4x)" for four
 * identical holes — with an optional single trailing datum/note letter after
 * it ("12 H7 (2x) P"), which would otherwise block the match entirely since
 * it sits between the marker and the end of the string. */
const QUANTITY_SUFFIX_RE = /\s*\((\d+)\s*[x×]\)\s*(?:[A-Za-z]\s*)?$/i;
/** A *leading* "Nx" repeat-count marker without parentheses ("2x 7.5°",
 * "4x 0.5x45°") — a separate convention from the trailing "(Nx)" form above.
 * Only tried once a plain chamfer reading of the whole string has already
 * failed (see parseDimensionText), so "4x45°" alone still reads as a
 * chamfer(4, 45), not quantity 4 × plain "45". */
const LEADING_QUANTITY_RE = /^(\d+)\s*[x×]\s*/i;
/** Real chamfer angles are essentially always one of these — used to accept
 * a *second*, separator-less "depth angle" pair (tryImplicitChamfer) only
 * when the larger number unambiguously looks like a chamfer angle rather
 * than risk misreading an ordinary "nominal tolerance" pair whose ± symbol
 * also failed to extract (already handled by tryImplicitSymmetric). */
const CANONICAL_CHAMFER_ANGLES = [15, 30, 45, 60, 75];
/** ")…(": a reference dimension's parentheses read back-to-front — see the comment where it's used. */
const REVERSED_PARENS_RE = /^\)\s*(.+?)\s*\($/;

/** Replaces a German decimal comma ("12,5") with a dot, without touching thousands-style text. */
function normalizeDecimalComma(input: string): string {
  return input.replace(/(\d),(\d)/g, "$1.$2");
}

function parseSigned(value: string): number {
  return parseFloat(value.replace(/\s+/g, ""));
}

/**
 * Extracts a nominal value + tolerance from raw text pulled out of a PDF's
 * text layer (see textExtraction.ts). Pure, local, no network/AI involved.
 * Tries the most specific pattern first; returns null if nothing matches,
 * which the UI treats as "needs manual entry" rather than guessing.
 */
export function parseDimensionText(raw: string): ParsedDimension | null {
  const vereinheitlicht = durchmesserVereinheitlichen(raw.trim().replace(/\s+/g, " "));
  let text = normalizeDecimalComma(vereinheitlicht.text);
  if (!text) return null;

  // Some drawings' reference-dimension parentheses extract in reversed
  // order — ") 1,75 (" instead of "(1,75)" — most likely because the two
  // parenthesis glyphs are placed via the leader-line's own geometry rather
  // than following normal left-to-right text flow, so their bounding boxes
  // don't sort the way running text would. Normalized back to "(1,75)"
  // before the usual reference-dimension check below.
  const reversedParens = REVERSED_PARENS_RE.exec(text);
  if (reversedParens) text = `(${reversedParens[1]})`;

  // "(166,5)" — a reference/theoretical dimension. By drawing convention
  // these carry no tolerance at all (not even the general tolerance), so
  // this is tracked separately rather than just treated as "no tolerance
  // specified yet".
  const referenceMatch = /^\((.+)\)$/.exec(text);
  const isReference = referenceMatch !== null;
  if (referenceMatch) text = referenceMatch[1].trim();

  // A trailing repeat-count marker ("(8x)") and a leading diameter/radius
  // symbol are stripped up front, before any of the more specific callout
  // checks below — thread/chamfer/fit patterns are anchored to the *whole*
  // remaining string, so a marker stuck to the end (as in "M4 (8x)") would
  // otherwise make them fail to match at all, not just fail to see the marker.
  let quantity: number | undefined;
  const quantityMatch = QUANTITY_SUFFIX_RE.exec(text);
  if (quantityMatch) {
    quantity = parseInt(quantityMatch[1], 10);
    text = text.slice(0, quantityMatch.index).trim();
  }

  let symbol: string | undefined;
  const leadingSymbolMatch = LEADING_SYMBOL_RE.exec(text);
  if (leadingSymbolMatch) {
    symbol = leadingSymbolMatch[1] ? "⌀" : "R";
    text = text.slice(leadingSymbolMatch[0].length);
  }

  // Every return path below funnels through this so isReference/symbol/
  // quantity are merged consistently regardless of which specific callout
  // type matched (previously the thread/roughness/chamfer early-returns
  // skipped this merge entirely, silently dropping a combined quantity).
  function finish(parsed: ParsedDimension): ParsedDimension {
    return {
      ...parsed,
      ...(isReference ? { tolerance: { mode: "none" } as Tolerance, isReference: true } : {}),
      ...(symbol ? { symbol } : {}),
      ...(quantity ? { quantity } : {}),
      ...(vereinheitlicht.geraten && symbol ? { symbolGeraten: true } : {}),
    };
  }

  // A metric thread ("M4", "M8x1") must be checked before the datum-letter
  // stripping below, which would otherwise treat the "M" as a stray datum
  // reference and silently discard it.
  const thread = tryThread(text);
  if (thread) return finish(thread);

  // Datum reference letters (A, B, C, …) frequently sit right next to a
  // dimension's leader/arrow and get swept into the same drag-select — they
  // are never part of the numeric value, so strip them before parsing.
  text = text.replace(DATUM_LETTER_RE, "$1").replace(/\s+/g, " ").trim();
  if (!text) return null;

  // Surface roughness ("Ra 3,2") and chamfers ("4x45°") are different kinds
  // of callout entirely — not a nominal±tolerance dimension — so they're
  // tried before the numeric patterns rather than folded into them.
  const roughness = tryRoughness(text);
  if (roughness) return finish(roughness);
  const chamfer = tryChamfer(text);
  if (chamfer) return finish(chamfer);

  // A leading "Nx" without parentheses ("2x 7.5°", "4x 0.5x45°") — the
  // reported real-world case is a quantity marker glued to a value whose
  // own separator character(s) also failed to extract, so what's left after
  // stripping it needs the *full* callout cascade tried again, not just a
  // plain number.
  const leadingQty = LEADING_QUANTITY_RE.exec(text);
  if (leadingQty) {
    const rest = text.slice(leadingQty[0].length).trim();
    const restParsed =
      tryChamfer(rest) ??
      tryImplicitChamfer(rest) ??
      tryRoughness(rest) ??
      tryFit(rest) ??
      tryAsymmetric(rest) ??
      trySymmetric(rest) ??
      tryPlusOneSided(rest) ??
      tryRange(rest) ??
      tryImplicitSymmetric(rest) ??
      tryPlain(rest);
    if (restParsed) {
      quantity = parseInt(leadingQty[1], 10);
      return finish(restParsed);
    }
  }

  const parsed =
    tryFit(text) ??
    tryAsymmetric(text) ??
    tryAsymmetricBareZero(text) ??
    trySymmetric(text) ??
    tryPlusOneSided(text) ??
    tryRange(text) ??
    // Tried before tryImplicitSymmetric: a chamfer whose "×" glyph vanished
    // *entirely* (not even leaving a literal "x" behind, unlike the leading-
    // quantity case above) looks exactly like "nominal tolerance" with the ±
    // missing too — tryImplicitChamfer only claims it when the larger number
    // is a canonical chamfer angle, but that can still occasionally outrank
    // a genuine "45 ±0.1"-style dimension where the nominal happens to be a
    // round number in the same set. Reviewed in the popover either way.
    tryImplicitChamfer(text) ??
    tryImplicitSymmetric(text) ??
    tryPlain(text);
  if (!parsed) return null;

  return finish(parsed);
}

/**
 * Finds the first plain number inside free text (German-comma aware),
 * e.g. "M8" -> 8, "12H7" -> 12, "0,5x45°" -> 0.5, "⌀20" -> 20. Used to keep
 * the numeric nominal (needed for tolerance math) in sync with a Nennmaß
 * field that displays the full designation as editable text.
 */
export function extractFirstNumber(text: string): number | null {
  const m = /-?\d+(?:[.,]\d+)?/.exec(text);
  if (!m) return null;
  const n = parseFloat(m[0].replace(",", "."));
  return Number.isNaN(n) ? null : n;
}

function tryRoughness(text: string): ParsedDimension | null {
  const m = ROUGHNESS_RE.exec(text);
  if (!m) return null;
  const value = parseFloat(m[2]);
  if (Number.isNaN(value)) return null;
  // Roughness call-outs specify a maximum, not a nominal±tolerance — actual
  // must fall between 0 and the specified value.
  return {
    nominal: value,
    unit: "µm",
    tolerance: { mode: "asymmetric", upper: 0, lower: -value },
    roughnessType: (m[1].charAt(0).toUpperCase() + m[1].slice(1).toLowerCase()) as "Ra" | "Rz",
  };
}

function tryChamfer(text: string): ParsedDimension | null {
  const m = CHAMFER_RE.exec(text);
  if (!m) return null;
  const depth = parseFloat(m[1]);
  const angle = parseFloat(m[2]);
  if (Number.isNaN(depth) || Number.isNaN(angle)) return null;
  // Angle is conventionally 15/30/45/60/75° — reject anything much shallower
  // so a leading repeat-count marker glued to an unrelated small value
  // ("2x 7.5°": 2 of a 7.5° angle) isn't misread as a 2mm×7.5° chamfer. Real
  // chamfers steeper than this are rare enough that 15° is a safe floor.
  if (angle < 15 || angle > 90) return null;
  return {
    nominal: depth,
    unit: "mm",
    tolerance: { mode: "none" },
    chamferAngle: angle,
  };
}

/**
 * A chamfer's "depth × angle" with the "×" itself also missing from
 * extraction, leaving just two bare numbers ("0.5 45") — tried only as a
 * fallback after a leading quantity marker ("4x 0.5x45°"), and only when the
 * larger number is unambiguously a canonical chamfer angle, so an ordinary
 * "nominal tolerance" pair whose ± also failed to extract (already handled
 * by tryImplicitSymmetric) isn't misread as a chamfer instead.
 */
function tryImplicitChamfer(text: string): ParsedDimension | null {
  const m = TWO_NUM_RE.exec(text);
  if (!m) return null;
  const a = parseFloat(m[1]);
  const b = parseFloat(m[2]);
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  const depth = Math.min(a, b);
  const angle = Math.max(a, b);
  const isCanonicalAngle = CANONICAL_CHAMFER_ANGLES.some((v) => Math.abs(angle - v) < 0.01);
  // A real chamfer depth is essentially always under 5mm — tighter than just
  // "smaller than the angle", which would happily accept an implausible
  // depth like 40 against a 45° angle.
  if (!isCanonicalAngle || depth <= 0 || depth > 5) return null;
  return {
    nominal: depth,
    unit: "mm",
    tolerance: { mode: "none" },
    chamferAngle: angle,
  };
}

function tryThread(text: string): ParsedDimension | null {
  const m = THREAD_RE.exec(text);
  if (!m) return null;
  const diameter = parseFloat(m[1]);
  if (Number.isNaN(diameter)) return null;
  const zahlen = (m[2] ?? "").split(/[x×]/).map((s) => s.trim()).filter(Boolean);
  let pitchText: string | undefined;
  if (zahlen.length && parseFloat(zahlen[0]) <= 6 && parseFloat(zahlen[0]) < diameter / 2) pitchText = zahlen.shift();
  const pitch = pitchText !== undefined ? parseFloat(pitchText) : undefined;
  const tiefe = zahlen.length ? parseFloat(zahlen[0]) : undefined;
  const bohrtiefe = m[3] !== undefined ? parseFloat(m[3]) : undefined;
  // Metric thread fit (6g/6H etc.) isn't a simple ±-on-diameter tolerance —
  // it's normally checked with go/no-go thread gauges — so this is left
  // untoleranced rather than guessing, exactly like a GD&T callout.
  return {
    nominal: diameter,
    unit: "mm",
    tolerance: { mode: "none" },
    threadDesignation: `M${m[1]}${pitchText !== undefined ? `x${pitchText}` : ""}${m[4] ? `-${m[4]}` : ""}`,
    ...(pitch !== undefined ? { threadPitch: pitch } : {}),
    ...(tiefe !== undefined ? { threadDepth: tiefe } : {}),
    ...(bohrtiefe !== undefined ? { drillDepth: bohrtiefe } : {}),
  };
}

function tryFit(text: string): ParsedDimension | null {
  const m = FIT_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  if (Number.isNaN(nominal)) return null;
  const fitCode = m[2];
  const fit = lookupFitTolerance(nominal, fitCode);
  if (fit) {
    return { nominal, unit: DEFAULT_UNIT, tolerance: { mode: "asymmetric", upper: fit.upper, lower: fit.lower }, fitCode };
  }
  // Shape matches "number + letter + grade" but this specific class/size
  // isn't in the supported table — still worth pre-filling the nominal
  // rather than failing outright.
  return { nominal, unit: DEFAULT_UNIT, tolerance: { mode: "none" }, fitCode };
}

function tryAsymmetric(text: string): ParsedDimension | null {
  const m = ASYMMETRIC_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  const d1 = parseSigned(m[2]);
  const d2 = parseSigned(m[3]);
  if (Number.isNaN(nominal) || Number.isNaN(d1) || Number.isNaN(d2)) return null;
  return {
    nominal,
    unit: m[4]?.toLowerCase() || DEFAULT_UNIT,
    tolerance: { mode: "asymmetric", upper: Math.max(d1, d2), lower: Math.min(d1, d2) },
  };
}

function tryAsymmetricBareZero(text: string): ParsedDimension | null {
  const m = ASYMMETRIC_BARE_ZERO_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  const signedRaw = m[2] ?? m[3];
  if (signedRaw === undefined) return null;
  const delta = parseSigned(signedRaw);
  if (Number.isNaN(nominal) || Number.isNaN(delta)) return null;
  return {
    nominal,
    unit: m[4]?.toLowerCase() || DEFAULT_UNIT,
    tolerance: { mode: "asymmetric", upper: Math.max(delta, 0), lower: Math.min(delta, 0) },
  };
}

function trySymmetric(text: string): ParsedDimension | null {
  const m = SYMMETRIC_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  const tol = parseFloat(m[2]);
  if (Number.isNaN(nominal) || Number.isNaN(tol)) return null;
  return {
    nominal,
    unit: m[3]?.toLowerCase() || DEFAULT_UNIT,
    tolerance: { mode: "symmetric", symmetric: Math.abs(tol) },
  };
}

function tryPlusOneSided(text: string): ParsedDimension | null {
  const m = PLUS_ONE_SIDED_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  const delta = parseFloat(m[2]);
  if (Number.isNaN(nominal) || Number.isNaN(delta)) return null;
  return {
    nominal,
    unit: m[3]?.toLowerCase() || DEFAULT_UNIT,
    tolerance: { mode: "asymmetric", upper: delta, lower: 0 },
  };
}

function tryRange(text: string): ParsedDimension | null {
  const m = RANGE_RE.exec(text);
  if (!m) return null;
  const a = parseFloat(m[1]);
  const b = parseFloat(m[2]);
  if (Number.isNaN(a) || Number.isNaN(b)) return null;
  const unit = m[3]?.toLowerCase() || DEFAULT_UNIT;

  // A one-sided tolerance's delta is always small relative to its nominal —
  // the same magnitude heuristic used everywhere else here — whereas a
  // genuine min-max range's two endpoints are close to each other in size.
  // "1,5-0,2" (no space before the hyphen, so it isn't caught by an
  // explicit-sign pattern) resolves as nominal 1.5 / upper 0 / lower -0.2;
  // "19.98-20.00" resolves as the range it visually is.
  if (b < Math.abs(a) * 0.5) {
    return { nominal: a, unit, tolerance: { mode: "asymmetric", upper: 0, lower: -b } };
  }

  const min = Math.min(a, b);
  const max = Math.max(a, b);
  const nominal = (min + max) / 2;
  return {
    nominal,
    unit,
    tolerance: { mode: "asymmetric", upper: max - nominal, lower: min - nominal },
  };
}

function tryImplicitSymmetric(text: string): ParsedDimension | null {
  const m = TWO_NUM_RE.exec(text);
  if (!m) return null;
  const a = parseFloat(m[1]);
  const b = parseFloat(m[2]);
  if (Number.isNaN(a) || Number.isNaN(b)) return null;

  // Reading order in the extracted text isn't reliable for tightly stacked
  // CAD text (the tolerance sub-text can come out before or after the
  // nominal) — so the larger-magnitude number is assumed to be the nominal
  // and the smaller one the tolerance, rather than trusting text order.
  const nominal = Math.abs(a) >= Math.abs(b) ? a : b;
  const tol = Math.abs(a) >= Math.abs(b) ? b : a;

  // A real tolerance is always small relative to its nominal — this is what
  // keeps two coincidentally-selected, unrelated numbers from being read as
  // one dimension.
  if (tol === 0 || Math.abs(tol) >= Math.abs(nominal) * 0.5) return null;
  return {
    nominal,
    unit: m[3]?.toLowerCase() || DEFAULT_UNIT,
    tolerance: { mode: "symmetric", symmetric: Math.abs(tol) },
  };
}

function tryPlain(text: string): ParsedDimension | null {
  const m = PLAIN_RE.exec(text);
  if (!m) return null;
  const nominal = parseFloat(m[1]);
  if (Number.isNaN(nominal)) return null;
  return { nominal, unit: m[2]?.toLowerCase() || DEFAULT_UNIT, tolerance: { mode: "none" } };
}
