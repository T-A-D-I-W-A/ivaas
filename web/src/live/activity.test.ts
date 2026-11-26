import { describe, expect, it } from "vitest";
import { bay, camera, edgeNode, session } from "../test/fixtures";
import { type Known, attention, history, interpret, mergeActivity } from "./activity";

const msg = (subject: string, data: Record<string, unknown>, at = 1_000) => ({ subject, data, at });

describe("live events", () => {
  it("turns a running total into the crates just counted", () => {
    const known = new Map<string, Known>([["s1", { plate: "ABC 1234", ai_count: 40 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "s1", bay_id: bay.id, plate: "ABC 1234", ai_count: 49 }), known, bay.id);

    expect(r.items.map((i) => i.title)).toEqual(["+9 crates counted"]);
    expect(r.marks).toMatchObject([{ kind: "crates", label: "+9" }]);
    expect(known.get("s1")?.ai_count).toBe(49);
  });

  it("does not claim crates for a session it has not seen before", () => {
    const r = interpret(msg("ivaas.session.updated", { id: "new", bay_id: bay.id, plate: null, ai_count: 30 }), new Map(), bay.id);
    expect(r.items).toEqual([]);
  });

  it("reports a plate the first time it is read", () => {
    const known = new Map<string, Known>([["s1", { plate: null, ai_count: 0 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "s1", bay_id: bay.id, plate: "XYZ 9876", ai_count: 0 }), known, bay.id);
    expect(r.items[0].title).toBe("Plate XYZ 9876 read");
    expect(r.marks[0]).toMatchObject({ kind: "plate", label: "XYZ 9876" });
  });

  it("ignores events from another bay", () => {
    const r = interpret(msg("ivaas.session.opened", { id: "s9", bay_id: "other" }), new Map(), bay.id);
    expect(r.items).toEqual([]);
  });

  it("says an approval leaves the counts alone", () => {
    const r = interpret(msg("ivaas.session.approved", { id: "s1", bay_id: bay.id, plate: "ABC 1234", ai_count: 42 }), new Map(), bay.id);
    expect(r.items[0].detail).toMatch(/counts are unchanged/);
  });

  it("skips analysis progress and reports the outcome", () => {
    expect(interpret(msg("ivaas.analysis.updated", { id: "j", status: "running" }), new Map(), bay.id).items).toEqual([]);
    const done = interpret(msg("ivaas.analysis.updated", { id: "j", status: "done", filename: "a.mp4", total_crates: 16 }), new Map(), bay.id);
    expect(done.items[0].detail).toBe("a.mp4: 16 crates counted.");
  });
});

describe("attention", () => {
  it("does not show an all-clear when no cameras exist", () => {
    const items = attention({ cameras: [], mediaUp: true, sessions: [], insights: [] });
    expect(items.map((i) => i.title)).toEqual(["No cameras registered"]);
  });

  it("puts faults first and links them to the camera", () => {
    const items = attention({
      cameras: [camera({ id: "a", name: "Door 1", status: "offline" }), camera({ id: "b", status: "online" })],
      mediaUp: true,
      sessions: [session({ id: "d", status: "disputed", manual_count: 45, variance: -3 }), session({ id: "c", status: "closed" })],
      insights: [],
    });
    expect(items[0]).toMatchObject({ severity: "bad", title: "Door 1 has no signal", cameraId: "a" });
    expect(items.map((i) => i.title)).toContain("Load ABC 1234 disputed");
    expect(items.map((i) => i.title)).toContain("1 load waiting for a manual count");
  });
});

describe("activity", () => {
  it("does not repeat a close the live stream already reported", () => {
    const stored = history([session({ id: "s1", status: "closed" })]);
    const live = interpret(msg("ivaas.session.closed", { id: "s1", bay_id: bay.id, plate: "ABC 1234", ai_count: 42 }, Date.now()), new Map(), bay.id).items;
    const merged = mergeActivity(live, stored);
    expect(merged.filter((i) => i.title.startsWith("Load closed"))).toHaveLength(1);
  });
});

describe("edge node alerts", () => {
  const base = { cameras: [camera({ status: "online" })], mediaUp: true, sessions: [], insights: [] };

  it("raises nothing for a healthy node", () => {
    expect(attention({ ...base, nodes: [edgeNode()] })).toEqual([]);
  });

  it("calls a silent node offline, with when it last reported", () => {
    const [item] = attention({ ...base, nodes: [edgeNode({ health: "offline" })] });
    expect(item).toMatchObject({ severity: "bad", title: "Edge node Loading bay edge is offline" });
    expect(item.detail).toMatch(/queued on the node/);
  });

  it("never treats a node that has not reported as healthy", () => {
    const [item] = attention({
      ...base,
      nodes: [edgeNode({ health: "never_seen", last_seen_at: null, cameras: [] })],
    });
    expect(item).toMatchObject({ severity: "warn", title: "Edge node Loading bay edge has never reported" });
  });

  it("names the camera a running node cannot read", () => {
    const node = edgeNode({
      cameras: [{ api_camera_id: "c1", name: "Chokepoint 1", connected: false, fps: 0, lag_s: null }],
    });
    const [item] = attention({ ...base, nodes: [node] });
    expect(item).toMatchObject({ severity: "bad", title: "Loading bay edge cannot read Chokepoint 1", cameraId: "c1" });
  });

  it("says nothing while nodes are still unknown, and nothing about revoked ones", () => {
    expect(attention({ ...base, nodes: undefined })).toEqual([]);
    expect(attention({ ...base, nodes: [edgeNode({ health: "revoked", status: "revoked" })] })).toEqual([]);
  });
});

describe("edge node model alerts", () => {
  const base = { cameras: [camera({ status: "online" })], mediaUp: true, sessions: [], insights: [] };
  it("warns when a node refused a new model, and says it is still counting", () => {
    const [item] = attention({
      ...base,
      nodes: [edgeNode({ model_error: "stacks v2: checksum mismatch; kept stacks v1" })],
    });
    expect(item).toMatchObject({ severity: "warn", title: "Edge node Loading bay edge refused a new model" });
    expect(item.detail).toMatch(/still counting with the model it had/);
  });
});

describe("manifest exception alerts", () => {
  const base = { cameras: [camera({ status: "online" })], mediaUp: true, sessions: [], insights: [] };
  it("raises one alert while any exception is open, and none otherwise", () => {
    expect(attention({ ...base, openExceptions: 3 })[0]).toMatchObject({
      severity: "warn",
      title: "3 manifest exceptions to look at",
    });
    expect(attention({ ...base, openExceptions: 0 })).toEqual([]);
    expect(attention({ ...base })).toEqual([]);
  });
});

describe("the activity feed in the bay's unit (ADR 0002)", () => {
  const packets = { one: "packet", many: "packets" };

  it("says packets, not crates, for a packet bay's live count", () => {
    const known = new Map<string, Known>([["s1", { plate: "ABC 1234", ai_count: 10 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "s1", bay_id: bay.id, plate: "ABC 1234", ai_count: 19 }), known, bay.id, packets);
    expect(r.items.map((i) => i.title)).toEqual(["+9 packets counted"]);
  });

  it("agrees the word with the number", () => {
    const known = new Map<string, Known>([["s1", { plate: null, ai_count: 0 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "s1", bay_id: bay.id, plate: null, ai_count: 1 }), known, bay.id, packets);
    expect(r.items.map((i) => i.title)).toEqual(["+1 packet counted"]);
  });

  it("still says crates when no unit is given", () => {
    const known = new Map<string, Known>([["s1", { plate: null, ai_count: 0 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "s1", bay_id: bay.id, plate: null, ai_count: 2 }), known, bay.id);
    expect(r.items.map((i) => i.title)).toEqual(["+2 crates counted"]);
  });
});

describe("a production run is worded as a run (ADR 0002)", () => {
  const run = { direction: "produced", run_label: "Batch 4412", unit_singular: "packet", unit_plural: "packets" };
  const text = (items: { title: string; detail: string }[]) => items.map((i) => `${i.title} ${i.detail}`).join(" ");
  const truckWords = /\bcrates?\b|\btruck\b|\bplate\b|\bsheet\b|\bload\b|\bbay\b/i;

  it("counts packets for a run, naming the run and not a truck", () => {
    const known = new Map<string, Known>([["r1", { plate: null, ai_count: 100 }]]);
    const r = interpret(msg("ivaas.session.updated", { id: "r1", bay_id: bay.id, ai_count: 112, ...run }), known, bay.id);
    expect(r.items.map((i) => i.title)).toEqual(["+12 packets counted"]);
    expect(r.items[0].detail).toBe("112 in Batch 4412 so far.");
    expect(text(r.items)).not.toMatch(truckWords);
  });

  it("starts, closes, checks and signs off a run without a plate or a sheet", () => {
    const all = [
      interpret(msg("ivaas.session.opened", { id: "r1", bay_id: bay.id, planned_units: 5000, ...run }), new Map(), bay.id),
      interpret(msg("ivaas.session.closed", { id: "r1", bay_id: bay.id, ai_count: 4800, ...run }), new Map(), bay.id),
      interpret(
        msg("ivaas.session.reconciled", { id: "r1", bay_id: bay.id, ai_count: 4800, manual_count: 5000, variance: -200, accuracy: 0.96, ...run }),
        new Map(),
        bay.id,
      ),
      interpret(msg("ivaas.session.approved", { id: "r1", bay_id: bay.id, ai_count: 4800, ...run }), new Map(), bay.id),
    ].flatMap((r) => r.items);
    expect(all.map((i) => i.title)).toEqual([
      "Run started · Batch 4412",
      "Run closed · Batch 4412",
      "Reference count recorded · Batch 4412",
      "Difference signed off · Batch 4412",
    ]);
    expect(text(all)).toContain("Planned 5,000 packets.");
    expect(text(all)).toContain("Production record says 5,000, AI counted 4,800 (-200).");
    expect(text(all)).not.toMatch(truckWords);
    // every one leads to the production screens, not to truck-load reconciliation
    expect(all.every((i) => i.route === "/production/reconcile")).toBe(true);
  });

  it("does not call an unnamed run by a made-up name", () => {
    const r = interpret(msg("ivaas.session.closed", { id: "r2", bay_id: bay.id, ai_count: 9, direction: "produced" }), new Map(), bay.id);
    expect(r.items[0].title).toBe("Run closed · unnamed run");
  });

  it("raises run alerts in run words, and a truck load's are unchanged", () => {
    const runs = [
      session({ id: "r1", direction: "produced", status: "disputed", plate: null, run_label: "Batch 1", ai_count: 90, manual_count: 100, variance: -10, unit_singular: "packet", unit_plural: "packets" }),
      session({ id: "r2", direction: "produced", status: "closed", plate: null, run_label: "Batch 2", unit_singular: "packet", unit_plural: "packets" }),
      session({ id: "r3", direction: "produced", status: "open", plate: null, run_label: "Batch 3", ai_count: 5, unit_singular: "packet", unit_plural: "packets" }),
    ];
    const items = attention({ cameras: [camera({ status: "online" })], mediaUp: true, sessions: runs, insights: [] });
    expect(items.map((i) => i.title).sort()).toEqual([
      "1 run waiting for a reference count",
      "Run Batch 1 disputed",
      "Run counting",
    ]);
    expect(text(items)).not.toMatch(truckWords);
  });

  it("tells a run's history as a run", () => {
    const rows = history([
      session({ id: "r1", direction: "produced", status: "approved", plate: null, run_label: "Batch 1", approved_by: "boss", unit_singular: "packet", unit_plural: "packets", planned_units: 100 }),
    ]);
    expect(rows.map((i) => i.title).sort()).toEqual(["Run started · Batch 1", "Signed off · Batch 1"]);
    expect(text(rows)).not.toMatch(truckWords);
  });
});
