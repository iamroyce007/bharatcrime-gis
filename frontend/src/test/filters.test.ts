import { beforeEach, describe, expect, it } from "vitest";
import { useFilters } from "@/store/filters";

describe("filter store", () => {
  beforeEach(() => useFilters.getState().reset());

  it("defaults to the population-normalised rate", () => {
    expect(useFilters.getState().metric).toBe("rate");
  });

  it("switching dataset clears year and district so values never leak between datasets", () => {
    const s = useFilters.getState();
    s.setYear(2020);
    s.setDistrict("MH-pune", "MH");
    s.setDataset("other");
    const after = useFilters.getState();
    expect(after.dataset).toBe("other");
    expect(after.year).toBeNull();
    expect(after.districtId).toBeNull();
  });

  it("changing state drops a district from another state", () => {
    const s = useFilters.getState();
    s.setDistrict("MH-pune", "MH");
    s.setState("KA");
    expect(useFilters.getState().districtId).toBeNull();
    s.setDistrict("KA-mysore", "KA");
    s.setState("KA");
    expect(useFilters.getState().districtId).toBe("KA-mysore");
  });

  it("state level clears district selection", () => {
    const s = useFilters.getState();
    s.setDistrict("MH-pune", "MH");
    s.setLevel("state");
    expect(useFilters.getState().districtId).toBeNull();
  });
});
