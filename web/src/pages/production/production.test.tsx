import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { meAs, packetsBay, productionLine, productionRun, productionSummary } from "../../test/fixtures";
import { renderPage } from "../../test/render";
import { server } from "../../test/server";
import ProductionAccuracy from "./ProductionAccuracy";
import ProductionOverview from "./ProductionOverview";
import ProductionReconcile from "./ProductionReconcile";
import ProductionRuns from "./ProductionRuns";
import ProductionSetup from "./ProductionSetup";

import { site } from "../../test/fixtures";

// what every page behind the shell asks for: the sites, and the live feed's backlog
beforeEach(() => {
  server.use(
    http.get("/api/v1/sites", () => HttpResponse.json([site])),
    http.get("/api/v1/sessions", () => HttpResponse.json([])),
  );
});

const admin = meAs(["admin"]);
const viewer = meAs(["viewer"]);

/** A tenant that makes snacks on one line. */
function floor({
  lines = [productionLine()],
  runs = [] as ReturnType<typeof productionRun>[],
  summary = productionSummary(),
} = {}) {
  server.use(
    http.get("/api/v1/bays", () => HttpResponse.json([packetsBay])),
    http.get("/api/v1/production/lines", () => HttpResponse.json(lines)),
    http.get("/api/v1/production/runs", () => HttpResponse.json(runs)),
    http.get("/api/v1/production/summary", () => HttpResponse.json(summary)),
  );
}

/** No page of the production floor may talk about trucks, plates or crates. */
const crateWords = /\bcrates?\b|\btrucks?\b|\bplates?\b|\bloads?\b|\bbays?\b/i;

describe("production overview", () => {
  it("shows each line, and says 'not measured' rather than 0 where nothing was counted", async () => {
    floor();
    renderPage(<ProductionOverview me={admin} />);

    expect(await screen.findByText("Line 2")).toBeInTheDocument();
    expect(screen.getByText("Not measured")).toBeInTheDocument();
    expect(screen.getByText("No run open")).toBeInTheDocument();
    // no reference count anywhere: accuracy is a dash with its reason, not 0%
    expect(screen.getByText(/No run has a reference count yet/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(crateWords);
  });

  it("shows a counting run in its own unit, with progress against its plan", async () => {
    floor({
      lines: [
        productionLine({
          units_today: 1200,
          runs_today: 1,
          open_run: productionRun({
            status: "open",
            ai_count: 1200,
            planned_units: 4800,
            progress: 0.25,
            rate_per_min: 20,
            elapsed_s: 3600,
            closed_at: null,
          }),
        }),
      ],
      summary: productionSummary({ open_runs: 1 }),
    });
    renderPage(<ProductionOverview me={admin} />);

    expect(await screen.findByLabelText("Counted this run: 1,200 packets")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Progress against plan" })).toHaveAttribute("aria-valuenow", "25");
    expect(screen.getByText("Batch 4412")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Close run/ })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(crateWords);
  });

  it("keeps products apart: each gets its own accuracy card, and none is invented", async () => {
    floor({
      summary: productionSummary({
        products: [
          {
            product_name: "Snack packets",
            unit_singular: "packet",
            unit_plural: "packets",
            units: 9000,
            runs: 3,
            verified_runs: 2,
            runs_below_target: 0,
            mean_accuracy: 0.97,
            aggregate_error: 0.02,
            awaiting_reference: 1,
            disputed: 0,
          },
        ],
      }),
    });
    renderPage(<ProductionOverview me={admin} />);
    expect(await screen.findByText("Snack packets accuracy")).toBeInTheDocument();
    expect(screen.getByText("97.0%")).toBeInTheDocument();
    expect(screen.getByText("1")).toBeInTheDocument(); // one run needs a reference count
  });

  it("warns when a line has no camera, instead of showing a calm zero", async () => {
    floor({
      lines: [productionLine({ cameras_total: 0, cameras_online: 0 })],
      summary: productionSummary({ lines_without_camera: 1 }),
    });
    renderPage(<ProductionOverview me={admin} />);
    expect((await screen.findAllByText(/No camera registered/)).length).toBeGreaterThan(0);
    expect(screen.getByText(/nothing can be counted there yet/)).toBeInTheDocument();
  });

  it("does not offer to start or close a run to someone who may not operate", async () => {
    floor();
    renderPage(<ProductionOverview me={viewer} />);
    await screen.findByText("Line 2");
    expect(screen.queryByRole("button", { name: /Start run/ })).not.toBeInTheDocument();
  });

  it("starts a run on a line", async () => {
    let body: unknown;
    floor();
    server.use(
      http.post("/api/v1/production/runs", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(productionRun({ status: "open" }), { status: 201 });
      }),
    );
    renderPage(<ProductionOverview me={admin} />);
    await userEvent.click(await screen.findByRole("button", { name: /Start run/ }));
    await waitFor(() => expect(body).toMatchObject({ bay_id: packetsBay.id }));
  });
});

describe("runs", () => {
  it("starts a named run with a plan", async () => {
    let body: unknown;
    floor();
    server.use(
      http.post("/api/v1/production/runs", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(productionRun({ status: "open" }), { status: 201 });
      }),
    );
    renderPage(<ProductionRuns me={admin} />);
    await userEvent.type(await screen.findByPlaceholderText("Batch 4412, shift A"), "Order 77");
    await userEvent.type(screen.getByPlaceholderText("Optional"), "6000");
    await userEvent.click(screen.getByRole("button", { name: /Start run/ }));
    await waitFor(() =>
      expect(body).toEqual({ bay_id: packetsBay.id, label: "Order 77", planned_units: 6000 }),
    );
  });

  it("names a run by what it is, never by a made-up reference", async () => {
    floor({ runs: [productionRun({ run_label: null })] });
    renderPage(<ProductionRuns me={admin} />);
    expect(await screen.findByText(/^Unnamed run/)).toBeInTheDocument();
  });

  it("filters by status and counts what each filter holds", async () => {
    floor({
      runs: [
        productionRun({ id: "a", status: "closed" }),
        productionRun({ id: "b", status: "disputed", run_label: "Batch 4413" }),
      ],
    });
    renderPage(<ProductionRuns me={admin} />);
    await screen.findByText("Batch 4412");
    await userEvent.click(screen.getByRole("button", { name: /Disputed/ }));
    expect(screen.queryByText("Batch 4412")).not.toBeInTheDocument();
    expect(screen.getByText("Batch 4413")).toBeInTheDocument();
  });

  it("edits a run's name and plan, and nothing else", async () => {
    let body: unknown;
    floor({ runs: [productionRun()] });
    server.use(
      http.patch("/api/v1/production/runs/r1", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(productionRun({ run_label: "Order 9" }));
      }),
    );
    renderPage(<ProductionRuns me={admin} />);
    await userEvent.click(await screen.findByRole("button", { name: /Edit Batch 4412/ }));
    const name = screen.getByLabelText("Run name");
    await userEvent.clear(name);
    await userEvent.type(name, "Order 9");
    await userEvent.type(screen.getByLabelText("Planned units"), "5000");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(body).toEqual({ label: "Order 9", planned_units: 5000 }));
  });
});

describe("reference counts", () => {
  it("takes the reference count blind: the camera's figure is not on screen until it is recorded", async () => {
    let body: unknown;
    floor({ runs: [productionRun({ ai_count: 4800 })] });
    server.use(
      http.post("/api/v1/sessions/r1/reconcile", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ status: "reconciled" });
      }),
    );
    renderPage(<ProductionReconcile me={admin} />);
    const input = await screen.findByLabelText("Reference count for Batch 4412");
    expect(screen.queryByText(/4,800/)).not.toBeInTheDocument();
    await userEvent.type(input, "4790");
    await userEvent.click(screen.getByRole("button", { name: /Record/ }));
    await waitFor(() => expect(body).toEqual({ manual_count: 4790 }));
  });

  it("will not record an empty reference count", async () => {
    floor({ runs: [productionRun()] });
    renderPage(<ProductionReconcile me={admin} />);
    await screen.findByLabelText("Reference count for Batch 4412");
    expect(screen.getByRole("button", { name: /Record/ })).toBeDisabled();
  });

  it("signs a disputed run off with a reason, leaving the counts alone", async () => {
    let body: unknown;
    floor({
      runs: [
        productionRun({
          status: "disputed",
          ai_count: 4800,
          manual_count: 5200,
          variance: -400,
          accuracy: 0.923,
        }),
      ],
    });
    server.use(
      http.post("/api/v1/sessions/r1/approve", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ status: "approved" });
      }),
    );
    renderPage(<ProductionReconcile me={admin} />);
    await userEvent.click(await screen.findByRole("button", { name: /Sign off/ }));
    await userEvent.selectOptions(screen.getByLabelText("Reason"), "sheet_error");
    await userEvent.click(screen.getByRole("button", { name: /Confirm/ }));
    await waitFor(() => expect(body).toEqual({ reason: "sheet_error", note: null }));
    expect(document.body.textContent).not.toMatch(/damaged crates/i);
  });

  it("leaves recording and sign-off to people who hold the permission", async () => {
    floor({ runs: [productionRun(), productionRun({ id: "r2", status: "disputed", manual_count: 5000, variance: -200, accuracy: 0.96 })] });
    renderPage(<ProductionReconcile me={viewer} />);
    expect(await screen.findByText("Awaiting sign-off")).toBeInTheDocument();
    expect(screen.getByText("Awaiting a reference count")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Record/ })).not.toBeInTheDocument();
  });

  it("shows who accepted a difference, and why", async () => {
    floor({
      runs: [
        productionRun({
          status: "approved",
          manual_count: 5200,
          accuracy: 0.92,
          approval_reason: "damaged_removed",
          approved_by: "site-manager",
          approval_note: "Two trays binned",
        }),
      ],
    });
    renderPage(<ProductionReconcile me={admin} />);
    expect(await screen.findByText("Damaged or rejected product removed")).toBeInTheDocument();
    expect(screen.getByText("site-manager")).toBeInTheDocument();
    expect(screen.getByText(/Two trays binned/)).toBeInTheDocument();
  });
});

describe("accuracy", () => {
  it("says 'not measured' for a product with no reference count, and does not call it correct", async () => {
    floor({
      runs: [productionRun()],
      summary: productionSummary({
        products: [
          {
            product_name: "Snack packets",
            unit_singular: "packet",
            unit_plural: "packets",
            units: 4800,
            runs: 1,
            verified_runs: 0,
            runs_below_target: 0,
            mean_accuracy: null,
            aggregate_error: null,
            awaiting_reference: 1,
            disputed: 0,
          },
        ],
      }),
    });
    renderPage(<ProductionAccuracy />);
    expect(await screen.findByText(/Not measured: none of its 1 run has a reference count yet/)).toBeInTheDocument();
    expect(screen.getByText(/left out of these figures, not counted as correct/)).toBeInTheDocument();
    expect(screen.queryByText("100.0%")).not.toBeInTheDocument();
  });

  it("measures against the target and lists the least accurate run first", async () => {
    floor({
      runs: [
        productionRun({ id: "a", run_label: "Good", status: "reconciled", manual_count: 4800, variance: 0, accuracy: 1 }),
        productionRun({ id: "b", run_label: "Poor", status: "disputed", manual_count: 5400, variance: -600, accuracy: 0.889 }),
      ],
      summary: productionSummary({
        products: [
          {
            product_name: "Snack packets",
            unit_singular: "packet",
            unit_plural: "packets",
            units: 9600,
            runs: 2,
            verified_runs: 2,
            runs_below_target: 1,
            mean_accuracy: 0.9445,
            aggregate_error: 0.05,
            awaiting_reference: 0,
            disputed: 1,
          },
        ],
      }),
    });
    renderPage(<ProductionAccuracy />);
    expect(await screen.findByText("94.5%")).toBeInTheDocument();
    expect(screen.getByText(/1 below target/)).toBeInTheDocument();
    const rows = screen.getAllByRole("row").slice(1);
    expect(within(rows[0]).getByText("Poor")).toBeInTheDocument();
  });
});

describe("lines & products", () => {
  it("gives a counting point a product, which is what makes it a line", async () => {
    let body: unknown;
    server.use(
      http.get("/api/v1/bays", () => HttpResponse.json([{ ...packetsBay, product_assigned: false, product_type: "Crates", unit_singular: "crate", unit_plural: "crates" }])),
      http.get("/api/v1/product-types", () =>
        HttpResponse.json([
          { id: "c", name: "Crates", unit_singular: "crate", unit_plural: "crates", counter: "stack", model_ref: null, max_units_per_crossing: 40, builtin: true },
          { id: "p1", name: "Snack packets", unit_singular: "packet", unit_plural: "packets", counter: "line", model_ref: null, max_units_per_crossing: 40, builtin: false },
        ]),
      ),
      http.put(`/api/v1/bays/${packetsBay.id}/product-type`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ bay_id: packetsBay.id, assigned: true, product_type: {} });
      }),
    );
    renderPage(<ProductionSetup me={admin} />);
    const pick = await screen.findByLabelText("Product for Line 2");
    await waitFor(() => expect(within(pick).getByRole("option", { name: /Snack packets/ })).toBeInTheDocument());
    await userEvent.selectOptions(pick, "p1");
    await waitFor(() => expect(body).toEqual({ product_type_id: "p1" }));
  });

  it("adds a product with its unit and how it is counted", async () => {
    let body: unknown;
    server.use(
      http.get("/api/v1/bays", () => HttpResponse.json([packetsBay])),
      http.get("/api/v1/product-types", () => HttpResponse.json([])),
      http.post("/api/v1/product-types", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ id: "n", builtin: false, name: "Cheese puffs", unit_singular: "packet", unit_plural: "packets", counter: "settle", model_ref: null, max_units_per_crossing: 40 }, { status: 201 });
      }),
    );
    renderPage(<ProductionSetup me={admin} />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a product/ }));
    await userEvent.type(screen.getByPlaceholderText("Cheese puffs 50 g"), "Cheese puffs");
    await userEvent.type(screen.getByPlaceholderText("packet"), "packet");
    await userEvent.type(screen.getByPlaceholderText("packets"), "packets");
    await userEvent.selectOptions(screen.getByLabelText(/How it is counted/), "settle");
    await userEvent.click(screen.getByRole("button", { name: /Add product/ }));
    await waitFor(() =>
      expect(body).toMatchObject({ name: "Cheese puffs", unit_singular: "packet", unit_plural: "packets", counter: "settle" }),
    );
  });

  it("shows why a product cannot be removed while a line still counts it", async () => {
    server.use(
      http.get("/api/v1/bays", () => HttpResponse.json([packetsBay])),
      http.get("/api/v1/product-types", () =>
        HttpResponse.json([{ id: "p1", name: "Snack packets", unit_singular: "packet", unit_plural: "packets", counter: "line", model_ref: null, max_units_per_crossing: 40, builtin: false }]),
      ),
      http.delete("/api/v1/product-types/p1", () =>
        HttpResponse.json({ detail: "1 bay(s) still count this product; move them first" }, { status: 409 }),
      ),
    );
    renderPage(<ProductionSetup me={admin} />);
    await userEvent.click(await screen.findByRole("button", { name: "Remove Snack packets" }));
    expect(await screen.findByText(/still count this product/)).toBeInTheDocument();
  });

  it("is read-only without permission to manage sites", async () => {
    server.use(
      http.get("/api/v1/bays", () => HttpResponse.json([packetsBay])),
      http.get("/api/v1/product-types", () => HttpResponse.json([])),
    );
    renderPage(<ProductionSetup me={viewer} />);
    await screen.findByText("Counting points");
    expect(screen.queryByRole("button", { name: /Add a product/ })).not.toBeInTheDocument();
  });
});
