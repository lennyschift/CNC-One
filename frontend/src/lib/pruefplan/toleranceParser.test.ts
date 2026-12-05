import { describe, expect, it } from "vitest";
import { parseDimensionText } from "./toleranceParser";

describe("parseDimensionText", () => {
  it("parses a plain number", () => {
    expect(parseDimensionText("50")).toEqual({
      nominal: 50,
      unit: "mm",
      tolerance: { mode: "none" },
    });
  });

  it("parses a plain number with explicit unit", () => {
    expect(parseDimensionText("12.5 mm")).toEqual({
      nominal: 12.5,
      unit: "mm",
      tolerance: { mode: "none" },
    });
  });

  it("parses symmetric tolerance with ± symbol", () => {
    expect(parseDimensionText("50 ±0.1")).toEqual({
      nominal: 50,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.1 },
    });
  });

  it("parses symmetric tolerance with German decimal comma", () => {
    expect(parseDimensionText("30±0,05")).toEqual({
      nominal: 30,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.05 },
    });
  });

  it("parses symmetric tolerance written as +/-", () => {
    expect(parseDimensionText("20 +/- 0.2")).toEqual({
      nominal: 20,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.2 },
    });
  });

  it("parses a diameter prefix", () => {
    expect(parseDimensionText("Ø20±0,05")).toEqual({
      nominal: 20,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.05 },
      symbol: "⌀",
    });
  });

  it("captures a leading radius marker separately from the nominal value ('R6')", () => {
    expect(parseDimensionText("R6")).toEqual({
      nominal: 6,
      unit: "mm",
      tolerance: { mode: "none" },
      symbol: "R",
    });
  });

  it("still captures the radius marker when it extracted as a separate glyph with a gap ('R 6')", () => {
    expect(parseDimensionText("R 6")).toEqual({
      nominal: 6,
      unit: "mm",
      tolerance: { mode: "none" },
      symbol: "R",
    });
  });

  it("resolves a chamfer whose '×' vanished entirely, leaving two bare numbers ('0.75 45')", () => {
    // Real case: "0,75×45°" where the "×" left no trace at all (not even a
    // literal "x"), so this must be told apart from an implicit-symmetric
    // "45 ±0,75" reading via the angle being a canonical chamfer angle.
    expect(parseDimensionText("0.75 45")).toEqual({
      nominal: 0.75,
      unit: "mm",
      tolerance: { mode: "none" },
      chamferAngle: 45,
    });
  });

  it("does not misread an ordinary implicit-symmetric pair as a chamfer when the depth is implausibly large ('45 12')", () => {
    // 45 is a canonical angle, but 12 is far too deep for a real chamfer —
    // falls back to the implicit-symmetric reading instead.
    expect(parseDimensionText("45 12")).toEqual({
      nominal: 45,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 12 },
    });
  });

  it("parses a one-sided tolerance ('8 -0.5') without confusing it for a min-max range", () => {
    expect(parseDimensionText("8 -0,5")).toEqual({
      nominal: 8,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0, lower: -0.5 },
    });
  });

  it("parses a one-sided tolerance with the hyphen touching the nominal ('1,5- 0,2')", () => {
    expect(parseDimensionText("1,5- 0,2")).toEqual({
      nominal: 1.5,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0, lower: -0.2 },
    });
  });

  it("parses a one-sided tolerance with a leading plus sign ('12,2 + 0,05')", () => {
    expect(parseDimensionText("12,2 + 0,05")).toEqual({
      nominal: 12.2,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.05, lower: 0 },
    });
  });

  it("parses stacked asymmetric tolerance", () => {
    expect(parseDimensionText("12.5 +0.1 -0.05")).toEqual({
      nominal: 12.5,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: -0.05 },
    });
  });

  it("parses an asymmetric tolerance with the untoleranced side written as a bare '0' ('7 +0.1 0')", () => {
    expect(parseDimensionText("7 +0.1 0")).toEqual({
      nominal: 7,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: 0 },
    });
  });

  it("resolves the same bare-zero asymmetric tolerance combined with a repeat-count marker ('7 +0.1 0 (5x)')", () => {
    expect(parseDimensionText("7 +0.1 0 (5x)")).toEqual({
      nominal: 7,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: 0 },
      quantity: 5,
    });
  });

  it("parses stacked asymmetric tolerance with a slash", () => {
    expect(parseDimensionText("12.5+0.10/-0.05")).toEqual({
      nominal: 12.5,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: -0.05 },
    });
  });

  it("parses stacked asymmetric tolerance regardless of sign order", () => {
    expect(parseDimensionText("12.5 -0.05 +0.1")).toEqual({
      nominal: 12.5,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: -0.05 },
    });
  });

  it("parses asymmetric with German decimal comma", () => {
    expect(parseDimensionText("20 +0,1 -0,05")).toEqual({
      nominal: 20,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.1, lower: -0.05 },
    });
  });

  it("parses a min-max range as a centered nominal with asymmetric bounds", () => {
    const result = parseDimensionText("19.98-20.00");
    expect(result?.nominal).toBeCloseTo(19.99);
    expect(result?.tolerance.mode).toBe("asymmetric");
    expect(result?.tolerance.upper).toBeCloseTo(0.01);
    expect(result?.tolerance.lower).toBeCloseTo(-0.01);
  });

  it("infers a symmetric tolerance when the ± symbol failed to extract (bare nominal + small number)", () => {
    expect(parseDimensionText("51 0,05")).toEqual({
      nominal: 51,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.05 },
    });
  });

  it("does not misread two unrelated similarly-sized numbers as a dimension", () => {
    // e.g. two separate values accidentally caught in one drag-select
    expect(parseDimensionText("18 22")).toBeNull();
  });

  it("parses a parenthesized reference/theoretical dimension and flags it as such", () => {
    expect(parseDimensionText("(166,5)")).toEqual({
      nominal: 166.5,
      unit: "mm",
      tolerance: { mode: "none" },
      isReference: true,
    });
  });

  it("strips any tolerance from a reference dimension — reference dims are never toleranced", () => {
    expect(parseDimensionText("(50 ±0.1)")).toEqual({
      nominal: 50,
      unit: "mm",
      tolerance: { mode: "none" },
      isReference: true,
    });
  });

  it("strips a standalone datum reference letter before parsing a plain number", () => {
    expect(parseDimensionText("18 B")).toEqual({
      nominal: 18,
      unit: "mm",
      tolerance: { mode: "none" },
    });
  });

  it("strips an interleaved datum letter and infers tolerance regardless of number order", () => {
    // Real extraction order from a dimension chain with a nearby datum
    // callout: tolerance sub-text, then the datum letter, then the nominal.
    expect(parseDimensionText("0,05 B 24,5")).toEqual({
      nominal: 24.5,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.05 },
    });
  });

  it("captures a leading diameter symbol separately from the nominal value", () => {
    expect(parseDimensionText("⌀20±0,05")).toEqual({
      nominal: 20,
      unit: "mm",
      tolerance: { mode: "symmetric", symmetric: 0.05 },
      symbol: "⌀",
    });
  });

  it("captures a trailing repeat-count marker like '(4x)'", () => {
    expect(parseDimensionText("⌀5,5 (4x)")).toEqual({
      nominal: 5.5,
      unit: "mm",
      tolerance: { mode: "none" },
      symbol: "⌀",
      quantity: 4,
    });
  });

  it("captures a repeat-count marker combined with an explicit tolerance", () => {
    expect(parseDimensionText("8 -0,5 (2x)")).toEqual({
      nominal: 8,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0, lower: -0.5 },
      quantity: 2,
    });
  });

  it("recognizes an Ra surface-roughness callout as a 0..max range", () => {
    expect(parseDimensionText("Ra 3,2")).toEqual({
      nominal: 3.2,
      unit: "µm",
      tolerance: { mode: "asymmetric", upper: 0, lower: -3.2 },
      roughnessType: "Ra",
    });
  });

  it("recognizes an Rz surface-roughness callout", () => {
    const result = parseDimensionText("Rz 6.3");
    expect(result?.roughnessType).toBe("Rz");
    expect(result?.nominal).toBe(6.3);
  });

  it("finds a roughness callout even when a surface-treatment note is selected alongside it", () => {
    const result = parseDimensionText("glasperlengestrahlt Ra 3,2");
    expect(result?.roughnessType).toBe("Ra");
    expect(result?.nominal).toBe(3.2);
  });

  it("does not misfire on an unrelated word that merely contains 'ra' before a digit", () => {
    expect(parseDimensionText("Reparatur5")).toBeNull();
  });

  it("recognizes a plain metric thread ('M4')", () => {
    expect(parseDimensionText("M 4")).toEqual({
      nominal: 4,
      unit: "mm",
      tolerance: { mode: "none" },
      threadDesignation: "M4",
    });
  });

  it("recognizes a metric thread with pitch ('M8x1')", () => {
    expect(parseDimensionText("M8x1")).toEqual({
      nominal: 8,
      unit: "mm",
      tolerance: { mode: "none" },
      threadDesignation: "M8x1",
      threadPitch: 1,
    });
  });

  it("strips a trailing datum letter from a thread callout ('M8x1 A')", () => {
    const result = parseDimensionText("M8x1 A");
    expect(result?.threadDesignation).toBe("M8x1");
    expect(result?.nominal).toBe(8);
  });

  it("recognizes a thread combined with a repeat-count marker ('M4 (8x)')", () => {
    expect(parseDimensionText("M4 (8x)")).toEqual({
      nominal: 4,
      unit: "mm",
      tolerance: { mode: "none" },
      threadDesignation: "M4",
      quantity: 8,
    });
  });

  it("does not confuse a lowercase 'm' (millimetres) with a thread designation", () => {
    expect(parseDimensionText("4 m")).toEqual({
      nominal: 4,
      unit: "mm",
      tolerance: { mode: "none" },
    });
  });

  it("strips a stray lowercase note letter next to a dimension ('15 a P' from a circled note reference)", () => {
    expect(parseDimensionText("15 a P")).toEqual({
      nominal: 15,
      unit: "mm",
      tolerance: { mode: "none" },
    });
  });

  it("recognizes a chamfer callout ('4x45°'), keeping the depth as nominal", () => {
    expect(parseDimensionText("4x45°")).toEqual({
      nominal: 4,
      unit: "mm",
      tolerance: { mode: "none" },
      chamferAngle: 45,
    });
  });

  it("recognizes a chamfer callout even when the ° glyph decoded to something else ('4x45n')", () => {
    expect(parseDimensionText("4x45n")).toEqual({
      nominal: 4,
      unit: "mm",
      tolerance: { mode: "none" },
      chamferAngle: 45,
    });
  });

  it("reads a leading 'Nx' quantity marker glued to a shallow angle as a repeat count, not a chamfer ('2x 7.5')", () => {
    // Real case: the ° glyph failed to extract, and 7.5° is far too shallow
    // to plausibly be a chamfer angle — this is "2 of a 7.5° angle".
    expect(parseDimensionText("2x 7.5")).toEqual({
      nominal: 7.5,
      unit: "mm",
      tolerance: { mode: "none" },
      quantity: 2,
    });
  });

  it("resolves a leading quantity marker plus a separator-less chamfer ('4x 0.5 45')", () => {
    // Real case: "4x 0.5×45°" where *both* the "×" and "°" glyphs failed to
    // extract, leaving just three bare tokens.
    expect(parseDimensionText("4x 0.5 45")).toEqual({
      nominal: 0.5,
      unit: "mm",
      tolerance: { mode: "none" },
      chamferAngle: 45,
      quantity: 4,
    });
  });

  it("reads a leading quantity marker plus a plain angle, picking up a literal ° unit when it did extract ('2x7°')", () => {
    expect(parseDimensionText("2x7°")).toEqual({
      nominal: 7,
      unit: "°",
      tolerance: { mode: "none" },
      quantity: 2,
    });
  });

  it("resolves an ISO 286 hole fit ('10 H7') to its upper/lower deviation", () => {
    expect(parseDimensionText("10 H7")).toEqual({
      nominal: 10,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.015, lower: 0 },
      fitCode: "H7",
    });
  });

  it("resolves an ISO 286 shaft fit ('6 js6') symmetrically", () => {
    expect(parseDimensionText("6 js6")).toEqual({
      nominal: 6,
      unit: "mm",
      tolerance: { mode: "asymmetric", upper: 0.004, lower: -0.004 },
      fitCode: "js6",
    });
  });

  it("resolves a fit combined with a repeat-count marker followed by a trailing datum letter ('12 H7 (2x) P')", () => {
    const result = parseDimensionText("12 H7 (2x) P");
    expect(result?.nominal).toBe(12);
    expect(result?.fitCode).toBe("H7");
    expect(result?.quantity).toBe(2);
  });

  it("strips a trailing datum letter and still resolves the fit code ('10 H7 P')", () => {
    const result = parseDimensionText("10 H7 P");
    expect(result?.fitCode).toBe("H7");
    expect(result?.nominal).toBe(10);
  });

  it("pre-fills the nominal for a fit-shaped but unsupported class, without guessing a tolerance", () => {
    const result = parseDimensionText("10 Z9");
    expect(result?.nominal).toBe(10);
    expect(result?.fitCode).toBe("Z9");
    expect(result?.tolerance.mode).toBe("none");
  });

  it("normalizes reversed reference-dimension parentheses (') 1,75 (' -> '(1,75)')", () => {
    expect(parseDimensionText(") 1,75 (")).toEqual({
      nominal: 1.75,
      unit: "mm",
      tolerance: { mode: "none" },
      isReference: true,
    });
  });

  it("returns null for empty input", () => {
    expect(parseDimensionText("")).toBeNull();
    expect(parseDimensionText("   ")).toBeNull();
  });

  it("returns null for text that isn't a single dimension callout", () => {
    expect(parseDimensionText("Material: 1.4301")).toBeNull();
    expect(parseDimensionText("siehe Zeichnung Detail A")).toBeNull();
  });

  it("returns null for multiple unrelated numbers in the selection", () => {
    expect(parseDimensionText("12.5 mm 30 mm 45 mm")).toBeNull();
  });
});
