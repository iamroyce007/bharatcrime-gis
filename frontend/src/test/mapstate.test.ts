import { describe, expect, it } from "vitest";
import { clusterColor, legendItems, makeColorScale, NOISE_COLOR, SEQUENTIAL } from "@/utils/colors";
import { featureBbox } from "@/maps/GeoMap";
import { fmtMetric, fmtP, fmtPopulation } from "@/utils/format";

describe("choropleth colour scale", () => {
  const breaks = [0, 10, 20, 30, 40];
  it("maps low and high values to the ends of the ramp", () => {
    const s = makeColorScale(breaks, "dark");
    expect(s(1)).toBe(s(5));
    expect(s(1)).not.toBe(s(39));
    expect(s.range()).toHaveLength(4);
  });
  it("diverging scale separates decreases from increases around zero", () => {
    const s = makeColorScale([-50, 0, 50], "dark", true);
    expect(s(-40)).not.toBe(s(40));
    expect(s(-40)).toBe(s(-45));
  });
  it("legend covers every class contiguously", () => {
    const items = legendItems(breaks, "light", false);
    expect(items[0].from).toBe(0);
    expect(items[items.length - 1].to).toBe(40);
    for (let i = 1; i < items.length; i++) expect(items[i].from).toBe(items[i - 1].to);
  });
  it("uses theme-specific ramps", () => {
    expect(SEQUENTIAL.dark[0]).not.toBe(SEQUENTIAL.light[0]);
  });
});

describe("map helpers", () => {
  it("computes a feature bbox over multipolygons", () => {
    const f: GeoJSON.Feature = { type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: [[[[70, 10], [71, 10], [71, 12], [70, 10]]], [[[80, 20], [82, 21], [80, 21], [80, 20]]]] } };
    expect(featureBbox(f)).toEqual([70, 10, 82, 21]);
  });
  it("noise points get the neutral colour", () => {
    expect(clusterColor(-1)).toBe(NOISE_COLOR);
    expect(clusterColor(0)).not.toBe(clusterColor(1));
  });
});

describe("formatting", () => {
  it("never renders missing values as zero", () => {
    expect(fmtMetric("rate", null)).toBe("—");
    expect(fmtPopulation(undefined)).toBe("—");
  });
  it("uses Indian units and signed changes", () => {
    expect(fmtPopulation(2_500_000)).toBe("25.00 lakh");
    expect(fmtPopulation(31_000_000)).toBe("3.10 crore");
    expect(fmtMetric("yoy", 4.2)).toBe("+4.2%");
    expect(fmtP(0.0001)).toBe("< 0.001");
  });
});
