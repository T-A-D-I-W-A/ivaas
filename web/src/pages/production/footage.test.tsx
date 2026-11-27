import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it } from "vitest";
import { job, meAs, productionLine, site } from "../../test/fixtures";
import { renderPage } from "../../test/render";
import { server } from "../../test/server";
import ProductionFootage, { FootageReport } from "./ProductionFootage";

beforeEach(() => {
  server.use(
    http.get("/api/v1/sites", () => HttpResponse.json([site])),
    http.get("/api/v1/sessions", () => HttpResponse.json([])),
  );
});

const packets = (over = {}) =>
  job({
    id: "p1",
    filename: "belt.mp4",
    total_crates: 412,
    product_name: "Snack packets",
    unit_singular: "packet",
    unit_plural: "packets",
    flow: "horizontal",
    loads: [{ start_s: 3, end_s: 300, stacks: 412, crates: 412, low_confidence: 0, plate: null }],
    timeline: [
      { at_s: 3, kind: "unit_counted", detail: "Packet 1 counted", frame_url: "/api/v1/objects/f.jpg?x=1" },
      { at_s: 300, kind: "run_ended", detail: "412 packets counted", frame_url: null },
    ],
    summary: null,
    ...over,
  });

function serve({ jobs = [packets()], lines = [productionLine()] } = {}) {
  server.use(
    http.get("/api/v1/production/lines", () => HttpResponse.json(lines)),
    http.get("/api/v1/analysis", () => HttpResponse.json([...jobs, job({ id: "crate" })])),
    http.get("/api/v1/config", () => HttpResponse.json({ max_upload_mb: 5120 })),
  );
}

describe("footage", () => {
  it("lists only product footage, counted in the product's unit", async () => {
    serve();
    renderPage(<ProductionFootage me={meAs(["operator"])} />);
    expect(await screen.findByText("412 packets")).toBeInTheDocument();
    expect(screen.queryByText("loading.mp4")).not.toBeInTheDocument(); // the crate job
  });

  it("does not offer an upload before a line has a product", async () => {
    serve({ lines: [] });
    renderPage(<ProductionFootage me={meAs(["operator"])} />);
    expect(await screen.findByText(/no line has a product yet/i)).toBeInTheDocument();
  });

  it("offers a viewer reports but no upload", async () => {
    serve();
    renderPage(<ProductionFootage me={meAs(["viewer"])} />);
    expect(await screen.findByText(/can upload footage/i)).toBeInTheDocument();
  });
});

describe("footage report", () => {
  it("speaks of packets, with the caveat and no truck or crate wording", async () => {
    serve();
    server.use(http.get("/api/v1/analysis/p1", () => HttpResponse.json(packets())));
    renderPage(<FootageReport />, { path: "/production/footage/p1", route: "/production/footage/:id" });
    expect(await screen.findByText("Packets counted")).toBeInTheDocument();
    expect(screen.getByText("412")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/demonstration/i);
    expect(screen.queryByText(/crate|truck|stack/i)).not.toBeInTheDocument();
  });

  it("does not turn zero into a good result", async () => {
    server.use(http.get("/api/v1/analysis/p1", () => HttpResponse.json(packets({ total_crates: 0, loads: [], timeline: [] }))));
    renderPage(<FootageReport />, { path: "/production/footage/p1", route: "/production/footage/:id" });
    expect(await screen.findByText(/nothing crossed the line/i)).toBeInTheDocument();
  });
});
