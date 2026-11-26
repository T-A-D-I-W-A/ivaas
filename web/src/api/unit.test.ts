import { describe, expect, it } from "vitest";
import { CRATE, cap, counted, unitOf } from "./unit";

describe("what a bay counts", () => {
  it("is crates when the API sends no unit, as an API from before product types does", () => {
    expect(unitOf(undefined)).toEqual(CRATE);
    expect(unitOf(null)).toEqual(CRATE);
    expect(unitOf({})).toEqual(CRATE);
  });

  it("is crates when only half a unit arrives, never a half-built word", () => {
    expect(unitOf({ unit_singular: "packet" })).toEqual(CRATE);
    expect(unitOf({ unit_plural: "packets" })).toEqual(CRATE);
  });

  it("is the bay's own unit when both words are given", () => {
    expect(unitOf({ unit_singular: "packet", unit_plural: "packets" })).toEqual({
      one: "packet",
      many: "packets",
    });
  });

  it("agrees the word with the number, including for words that do not take an s", () => {
    const boxes = { one: "box", many: "boxes" };
    expect(counted(1, boxes)).toBe("1 box");
    expect(counted(0, boxes)).toBe("0 boxes");
    expect(counted(12, CRATE)).toBe("12 crates");
  });

  it("capitalises the first letter only", () => {
    expect(cap("crates")).toBe("Crates");
    expect(cap("snack packets")).toBe("Snack packets");
  });
});
