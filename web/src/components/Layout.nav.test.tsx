import { describe, expect, it } from "vitest";
import { moduleOf } from "../api/module";
import { meAs } from "../test/fixtures";
import { visible } from "./Layout";

const admin = meAs(["admin"]);
const labels = (module: Parameters<typeof visible>[1]) =>
  visible(admin, module).flatMap((g) => g.items.map((i) => i.label));
const groups = (module: Parameters<typeof visible>[1]) => visible(admin, module).map((g) => g.group);

describe("what a tenant works in (ADR 0002)", () => {
  it("is crates until a bay is given a product, and has no production screens", () => {
    expect(moduleOf([])).toBe("crates");
    expect(moduleOf([{ product_assigned: false }, {}])).toBe("crates");
    expect(groups("crates")).not.toContain("Production");
    expect(labels("crates")).toEqual(expect.arrayContaining(["Dashboard", "Balances", "Crate Control", "Fleet"]));
  });

  it("is production when every bay is a line, and then has no crate or truck screens", () => {
    expect(moduleOf([{ product_assigned: true }])).toBe("production");
    expect(groups("production")[0]).toBe("Production");
    const l = labels("production");
    expect(l).toEqual(expect.arrayContaining(["Overview", "Runs", "Reference counts", "Accuracy", "Lines & products"]));
    for (const crateOnly of ["Dashboard", "Command", "Balances", "Crate Control", "Fleet", "Drivers", "Bay Kiosk", "Tally Sheets", "Daily Reports", "Exceptions"]) {
      expect(l).not.toContain(crateOnly);
    }
    // what is shared stays
    expect(l).toEqual(expect.arrayContaining(["Alerts", "Live View", "Cameras", "Edge Nodes", "Audit Log"]));
  });

  it("shows both while a tenant has lines and truck bays side by side", () => {
    expect(moduleOf([{ product_assigned: true }, { product_assigned: false }])).toBe("both");
    expect(labels("both")).toEqual(expect.arrayContaining(["Overview", "Runs", "Balances", "Crate Control"]));
  });

  it("does not advertise production setup to someone who cannot read the topology", () => {
    const nobody = { ...admin, permissions: ["count.read"] };
    const l = visible(nobody, "production").flatMap((g) => g.items.map((i) => i.label));
    expect(l).not.toContain("Lines & products");
    expect(l).toContain("Runs");
  });
});
