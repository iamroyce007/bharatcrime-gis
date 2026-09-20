import { describe, expect, it } from "vitest";
import { fmtInt, fmtLakh, fmtPct, fmtPopulation } from "@/utils/format";

describe("Indian numbering", () => {
  it("groups digits the Indian way", () => {
    expect(fmtInt(242859000)).toBe("24,28,59,000");     // not 242,859,000
    expect(fmtInt(1423435000)).toBe("1,42,34,35,000");
  });

  it("switches to lakh and crore at the right thresholds", () => {
    expect(fmtPopulation(99999)).toBe("99,999");
    expect(fmtPopulation(1e5)).toBe("1.00 lakh");
    expect(fmtPopulation(9999999)).toBe("100.00 lakh");
    expect(fmtPopulation(1e7)).toBe("1.00 crore");
    expect(fmtPopulation(242859000)).toBe("24.29 crore");
  });

  it("expresses any figure in lakh", () => {
    expect(fmtLakh(22540000)).toBe("225.4 lakh");
    expect(fmtLakh(1e5)).toBe("1 lakh");
  });

  it("returns an em dash rather than NaN for missing values", () => {
    for (const f of [fmtInt, fmtLakh, fmtPopulation]) {
      expect(f(null)).toBe("—");
      expect(f(undefined)).toBe("—");
      expect(f(NaN)).toBe("—");
    }
    expect(fmtPct(null)).toBe("—");
  });
});
