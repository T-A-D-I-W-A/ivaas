import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { EmptyState, PageHeader, VarianceBar, pct } from "../../components/ui";
import { MotionRow, Segmented } from "../../motion";
import { count, newestFirst, runName, unitOfRun } from "./shared";

const WINDOWS = [
  { value: "7", label: "7 days" },
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
] as const;

/**
 * Accuracy is the AI's count against the reference count, per product. A person's sign-off
 * is not an input: a figure that could be improved by agreeing with it would not be one.
 */
export default function ProductionAccuracy() {
  const [days, setDays] = useState<"7" | "30" | "90">("30");
  const summary = useQuery({ queryKey: ["production", "summary", Number(days)], queryFn: () => api.productionSummary(Number(days)) });
  const runs = useQuery({ queryKey: ["production", "runs", "accuracy", days], queryFn: () => api.productionRuns({ days: Number(days) }) });
  const sums = summary.data;
  const checked = (runs.data ?? []).filter((r) => r.accuracy !== null).sort((a, b) => (a.accuracy ?? 1) - (b.accuracy ?? 1));
  const unchecked = (runs.data ?? []).filter((r) => r.accuracy === null && r.status !== "open").length;

  return (
    <>
      <PageHeader
        title="Accuracy"
        subtitle="How closely the cameras' count matches the reference count, product by product."
        actions={<Segmented label="Window" options={[...WINDOWS]} value={days} onChange={setDays} />}
      />

      {sums && sums.products.length ? (
        <div className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {sums.products.map((p) => (
            <article key={p.product_name} className="card p-5">
              <div className="eyebrow">{p.product_name}</div>
              {p.mean_accuracy === null ? (
                <>
                  <div className="num mt-3 text-3xl font-bold text-faint">—</div>
                  <p className="mt-2 text-xs text-muted">
                    Not measured: none of its {p.runs} {p.runs === 1 ? "run has" : "runs have"} a reference count yet.
                  </p>
                </>
              ) : (
                <>
                  <div className={`num mt-3 text-3xl font-bold ${p.mean_accuracy >= sums.target ? "text-good" : "text-warn"}`}>
                    {pct(p.mean_accuracy)}
                  </div>
                  <p className="mt-2 text-xs text-muted">
                    Target {pct(sums.target)} · {p.verified_runs} of {p.runs} {p.runs === 1 ? "run" : "runs"} checked
                    {p.runs_below_target ? ` · ${p.runs_below_target} below target` : ""}
                  </p>
                  {p.aggregate_error !== null && (
                    <p className="mt-1 text-xs text-muted">
                      Over everything checked the totals differ by {pct(p.aggregate_error)}.
                    </p>
                  )}
                </>
              )}
              <div className="mt-3 text-xs text-muted">
                {p.units.toLocaleString()} {p.unit_plural} counted
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="card mb-6">
          <EmptyState title="No runs in this window" body="Accuracy needs closed runs with a reference count." />
        </div>
      )}

      {unchecked > 0 && (
        <p role="status" className="mb-4 rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">
          {unchecked} closed {unchecked === 1 ? "run has" : "runs have"} no reference count and {unchecked === 1 ? "is" : "are"} left out of these figures, not counted as correct.
        </p>
      )}

      <section className="card overflow-hidden">
        <h2 className="border-b border-line px-5 py-3 text-sm font-bold text-ink">Checked runs, least accurate first</h2>
        {checked.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Run</th>
                <th className="th text-right">Counted</th>
                <th className="th text-right">Reference</th>
                <th className="th">Difference</th>
                <th className="th text-right">Accuracy</th>
              </tr>
            </thead>
            <tbody>
              {[...checked].sort((a, b) => (a.accuracy! - b.accuracy!) || newestFirst(a, b)).map((r, i) => (
                <MotionRow key={r.id} index={i}>
                  <td className="td">
                    <div className="font-medium text-ink">{runName(r)}</div>
                    <div className="text-xs text-muted">{r.product_name}</div>
                  </td>
                  <td className="td num text-right">{count(r.ai_count, unitOfRun(r))}</td>
                  <td className="td num text-right">{r.manual_count?.toLocaleString()}</td>
                  <td className="td">
                    <VarianceBar variance={r.variance} manual={r.manual_count} />
                  </td>
                  <td className="td num text-right font-semibold">{pct(r.accuracy)}</td>
                </MotionRow>
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="No run has a reference count yet" body="Record one under Reference counts and it will be measured here." />
        )}
      </section>
    </>
  );
}
