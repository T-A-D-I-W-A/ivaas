import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Clock, Loader2, Printer, Timer } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type { AnalysisJob } from "../../api/types";
import { type Me, can } from "../../auth/session";
import { PrintBrand } from "../../components/PrintBrand";
import { EmptyState, PageHeader, StatCard, dateTime } from "../../components/ui";
import { MotionRow, Progress, Segmented, Skeleton, SkeletonRows } from "../../motion";
import { UploadCard, fmtSeconds } from "../Analysis";
import { count } from "./shared";

const unitOf = (j: Pick<AnalysisJob, "unit_singular" | "unit_plural">) => ({
  one: j.unit_singular,
  many: j.unit_plural,
});

/**
 * What a figure from footage is. Said on the screen, not in a manual: the number is the
 * system's count of a clip, not a validated one, until it has been reconciled against a
 * person's count of the same footage.
 */
export function Caveat({ job }: { job: Pick<AnalysisJob, "flow"> }) {
  return (
    <p className="rounded-lg bg-warn/10 px-3 py-2 text-xs text-warn" role="note">
      Counted by the platform&apos;s detector. Until it has been trained on this customer&apos;s footage and
      checked against a person&apos;s count, treat the figure as a demonstration. Items are counted once as they
      cross the middle of the picture
      {job.flow === "vertical" ? " (belt running top to bottom)" : " (belt running left to right)"}.
    </p>
  );
}

/** Upload recorded footage of a line and get its count: the demo path beside live streaming. */
export default function ProductionFootage({ me }: { me: Me | undefined }) {
  const navigate = useNavigate();
  const lines = useQuery({ queryKey: ["production", "lines"], queryFn: api.productionLines });
  const config = useQuery({ queryKey: ["platform-config"], queryFn: api.platformConfig });
  const jobs = useQuery({
    queryKey: ["analyses"],
    queryFn: api.analyses,
    refetchInterval: (q) =>
      q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 2000 : 15000,
  });
  const [bay, setBay] = useState("");
  const [flow, setFlow] = useState<"horizontal" | "vertical">("horizontal");

  const line = lines.data?.find((l) => l.bay_id === bay) ?? lines.data?.[0];
  const lineIds = new Set(lines.data?.map((l) => l.bay_id));
  const mine = jobs.data?.filter((j) => j.product_name !== null && lineIds.has(j.bay_id)) ?? [];

  return (
    <>
      <PageHeader
        title="Footage"
        subtitle="Upload a recording of a line and the platform counts what it makes, as a report you can check against the video"
      />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-1">
          {!can(me, "session.operate") ? (
            <div className="card p-5 text-sm text-muted">
              Operators and admins can upload footage. You can open finished reports.
            </div>
          ) : !lines.data?.length ? (
            <div className="card p-5 text-sm text-muted">
              No line has a product yet. Choose what a line counts under Lines &amp; products, then
              upload footage of it.
            </div>
          ) : (
            <>
              <div className="card space-y-4 p-5">
                <label className="block text-sm">
                  <span className="mb-1 block font-semibold text-ink">Line</span>
                  <select
                    className="input w-full"
                    value={line?.bay_id}
                    onChange={(e) => setBay(e.target.value)}
                  >
                    {lines.data.map((l) => (
                      <option key={l.bay_id} value={l.bay_id}>
                        {l.name} · {l.product_name}
                      </option>
                    ))}
                  </select>
                </label>
                <div>
                  <span className="mb-1 block text-sm font-semibold text-ink">Belt runs</span>
                  <Segmented
                    label="Belt direction"
                    size="md"
                    value={flow}
                    onChange={setFlow}
                    options={[
                      { value: "horizontal", label: "Left to right" },
                      { value: "vertical", label: "Top to bottom" },
                    ]}
                  />
                  <p className="mt-2 text-xs text-muted">
                    Each item is counted once as it crosses the middle of the picture.
                  </p>
                </div>
              </div>
              {line && (
                <UploadCard
                  key={line.bay_id}
                  bayId={line.bay_id}
                  maxMb={config.data?.max_upload_mb ?? 5120}
                  opts={{ flow }}
                  onDone={(job) => navigate(`/production/footage/${job.id}`)}
                />
              )}
            </>
          )}
        </div>

        <section className="card overflow-hidden xl:col-span-2">
          <div className="border-b border-line px-5 py-4">
            <h2 className="font-semibold text-ink">Footage reports</h2>
          </div>
          {jobs.isPending || lines.isPending ? (
            <table className="w-full">
              <SkeletonRows rows={4} cols={4} />
            </table>
          ) : mine.length ? (
            <table className="w-full">
              <thead>
                <tr className="border-b border-line">
                  <th className="th">Video</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Counted</th>
                  <th className="th">Submitted</th>
                </tr>
              </thead>
              <tbody>
                {mine.map((j, i) => (
                  <MotionRow key={j.id} index={i} className="border-b border-line last:border-0">
                    <td className="td">
                      <Link
                        to={`/production/footage/${j.id}`}
                        className="font-semibold text-ink hover:underline"
                      >
                        {j.filename}
                      </Link>
                      <div className="text-xs text-faint">
                        {j.product_name}
                      </div>
                    </td>
                    <td className="td">
                      <span className="inline-flex items-center gap-1.5 text-xs font-semibold capitalize">
                        {j.status === "running" && <Loader2 size={12} className="animate-spin" />}
                        {j.status}
                        {j.status === "running" && ` ${Math.round(j.progress * 100)}%`}
                      </span>
                      {j.error && <div className="mt-1 max-w-xs truncate text-xs text-bad">{j.error}</div>}
                    </td>
                    <td className="td text-right font-semibold tabular-nums">
                      {j.status === "done" ? count(j.total_crates, unitOf(j)) : "—"}
                    </td>
                    <td className="td text-muted">
                      {dateTime(j.created_at)}
                      <div className="text-xs text-faint">{j.created_by}</div>
                    </td>
                  </MotionRow>
                ))}
              </tbody>
            </table>
          ) : (
            <EmptyState
              title="No footage analysed yet"
              body="Upload a recording of a line to get a count and the frames it was counted on."
            />
          )}
        </section>
      </div>
    </>
  );
}

/** One footage report: what was counted, in the product's own unit, and the proof frames. */
export function FootageReport() {
  const { id = "" } = useParams();
  const job = useQuery({
    queryKey: ["analysis", id],
    queryFn: () => api.analysis(id),
    refetchInterval: (q) =>
      q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running")
        ? 2000
        : false,
  });
  const j = job.data;
  if (job.isError) {
    return (
      <div className="card">
        <EmptyState title="This report could not be loaded" body={(job.error as Error).message} />
      </div>
    );
  }
  if (!j) {
    return (
      <div aria-busy="true" aria-label="Loading report">
        <Skeleton className="mb-6 h-7 w-72" />
        <Skeleton className="h-28 rounded-xl" />
      </div>
    );
  }
  const u = unitOf(j);
  const frames = j.timeline.filter((e) => e.frame_url);
  const span = j.loads[0];
  const perMin =
    span && span.end_s - span.start_s >= 120 ? (j.total_crates / (span.end_s - span.start_s)) * 60 : null;

  return (
    <div className="print:text-black">
      <PrintBrand title="Footage report" product="IVaaS production counting" />
      <PageHeader
        title={`Report · ${j.filename}`}
        subtitle={`${j.product_name ?? "Product"} · submitted ${dateTime(j.created_at)} by ${j.created_by}${
          j.finished_at ? ` · analysed ${dateTime(j.finished_at)}` : ""
        }`}
        actions={
          <div className="flex gap-2 print:hidden">
            <Link to="/production/footage" className="btn-ghost">
              <ArrowLeft size={16} /> All footage
            </Link>
            {j.status === "done" && (
              <button className="btn-primary" onClick={() => window.print()}>
                <Printer size={16} /> Print / PDF
              </button>
            )}
          </div>
        }
      />

      {j.status !== "done" ? (
        <div className="card mb-6 p-5">
          {j.status === "failed" ? (
            <p className="text-sm text-bad">Analysis failed: {j.error}</p>
          ) : (
            <>
              <div className="mb-1 flex justify-between text-sm">
                <span className="font-semibold capitalize text-ink">{j.status}</span>
                <span className="text-muted">{Math.round(j.progress * 100)}%</span>
              </div>
              <Progress value={j.progress} label="Analysis progress" />
            </>
          )}
        </div>
      ) : (
        <>
          <div className="mb-4 print:mb-2">
            <Caveat job={j} />
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard
              label={`${j.unit_plural.charAt(0).toUpperCase()}${j.unit_plural.slice(1)} counted`}
              value={j.total_crates.toLocaleString()}
              hint={j.total_crates === 0 ? "Nothing crossed the line: check the detector and the belt direction" : undefined}
              icon={Timer}
              accent
            />
            <StatCard
              label="Rate"
              value={perMin === null ? "—" : `${Math.round(perMin).toLocaleString()}/min`}
              hint={perMin === null ? "Needs two minutes of counting to say" : `${j.unit_plural} a minute`}
              icon={Timer}
            />
            <StatCard label="Video length" value={fmtSeconds(j.duration_s)} icon={Clock} />
          </div>

          {j.summary && (
            <section className="card mt-6 p-5">
              <h2 className="mb-2 font-semibold text-ink">Summary</h2>
              <p className="whitespace-pre-wrap text-sm leading-relaxed text-ink">{j.summary}</p>
            </section>
          )}

          {frames.length > 0 && (
            <section className="mt-6">
              <h2 className="mb-1 font-semibold text-ink">Counted frames</h2>
              <p className="mb-3 text-xs text-muted">
                The first {frames.length} of {count(j.total_crates, u)}, each drawn where it crossed
                the line, so the count can be checked against the picture.
              </p>
              <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
                {frames.map((e, i) => (
                  <figure key={i} className="card overflow-hidden">
                    <img src={e.frame_url!} alt={e.detail} className="aspect-video w-full object-cover" />
                    <figcaption className="px-2 py-1.5 text-xs">
                      <span className="font-semibold text-ink">{fmtSeconds(e.at_s)}</span>
                      <span className="ml-1 text-muted">{e.detail}</span>
                    </figcaption>
                  </figure>
                ))}
              </div>
            </section>
          )}

          {j.video_url && (
            <section className="card mt-6 overflow-hidden print:hidden">
              <div className="border-b border-line px-5 py-4">
                <h2 className="font-semibold text-ink">Video</h2>
              </div>
              <video src={j.video_url} controls className="w-full bg-black" />
            </section>
          )}
        </>
      )}
    </div>
  );
}
