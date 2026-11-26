import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleOff, ClipboardCheck, Factory, Gauge, Play, Square, Timer } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { ProductionLine } from "../../api/types";
import { type Me, can } from "../../auth/session";
import { CameraDot, EmptyState, PageHeader, StatCard, pct } from "../../components/ui";
import { useToast } from "../../components/toast";
import { MotionRow, SkeletonRows } from "../../motion";
import { PlanProgress, Rate, RunBadge, count, duration, newestFirst, perProduct, runName, unitOfRun } from "./shared";

/** Cameras on a line, said plainly: "not measured" is not the same as "none online". */
function Cameras({ line }: { line: ProductionLine }) {
  if (!line.cameras_total) {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs text-warn">
        <CircleOff size={13} /> No camera registered
      </span>
    );
  }
  const status = line.cameras_online === line.cameras_total ? "online" : line.cameras_online ? "degraded" : "offline";
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-muted">
      <CameraDot status={status} />
      {line.cameras_online} of {line.cameras_total} online
    </span>
  );
}

function LineRow({ line, index, canOperate }: { line: ProductionLine; index: number; canOperate: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const run = line.open_run;
  const unit = { one: line.unit_singular, many: line.unit_plural };
  const done = () => qc.invalidateQueries({ queryKey: ["production"] });
  const start = useMutation({
    mutationFn: () => api.startRun(line.bay_id),
    onSuccess: () => {
      toast({ severity: "success", title: `Run started on ${line.name}`, detail: "Name it and set a plan from Runs." });
      done();
    },
  });
  const close = useMutation({
    mutationFn: () => api.closeSession(run!.id),
    onSuccess: () => {
      toast({
        severity: "success",
        title: `Run closed on ${line.name}`,
        detail: "It now needs a reference count under Reference counts.",
      });
      done();
    },
  });
  const failure = (start.error ?? close.error) as Error | null;

  return (
    <MotionRow index={index}>
      <td className="td">
        <div className="font-semibold text-ink">{line.name}</div>
        <div className="text-xs text-muted">{line.product_name}</div>
      </td>
      <td className="td">
        <Cameras line={line} />
      </td>
      <td className="td">
        {run ? (
          <div className="flex flex-col gap-1">
            <div className="flex items-center gap-2">
              <RunBadge status="open" />
              <span className="text-sm font-medium text-ink">{runName(run)}</span>
            </div>
            <div className="num text-lg font-bold text-ink" aria-label={`Counted this run: ${count(run.ai_count, unit)}`}>
              {run.ai_count.toLocaleString()}
              <span className="ml-1.5 text-xs font-medium text-muted">{unit.many}</span>
            </div>
            <div className="text-xs text-muted">
              {duration(run.elapsed_s)} · <Rate value={run.rate_per_min} />
            </div>
          </div>
        ) : (
          <span className="text-sm text-muted">No run open</span>
        )}
      </td>
      <td className="td">{run ? <PlanProgress run={run} /> : <span className="text-faint">—</span>}</td>
      <td className="td text-right">
        {line.units_today === null ? (
          <span className="text-xs text-faint" title="No run was open on this line today, so nothing was measured">
            Not measured
          </span>
        ) : (
          <div>
            <div className="num font-semibold text-ink">{line.units_today.toLocaleString()}</div>
            <div className="text-xs text-muted">
              {line.runs_today} {line.runs_today === 1 ? "run" : "runs"}
            </div>
          </div>
        )}
      </td>
      <td className="td text-right">
        {canOperate &&
          (run ? (
            <button className="btn-ghost btn-sm" disabled={close.isPending} onClick={() => close.mutate()}>
              <Square size={13} /> {close.isPending ? "Closing…" : "Close run"}
            </button>
          ) : (
            <button className="btn-primary btn-sm" disabled={start.isPending} onClick={() => start.mutate()}>
              <Play size={13} /> {start.isPending ? "Starting…" : "Start run"}
            </button>
          ))}
        {failure && <div className="mt-1 text-xs text-bad">{failure.message}</div>}
      </td>
    </MotionRow>
  );
}

/** The factory floor at a glance: every line, what it is making, and how well it is counted. */
export default function ProductionOverview({ me }: { me: Me | undefined }) {
  const lines = useQuery({ queryKey: ["production", "lines"], queryFn: api.productionLines, refetchInterval: 15_000 });
  const summary = useQuery({ queryKey: ["production", "summary", 7], queryFn: () => api.productionSummary(7) });
  const recent = useQuery({ queryKey: ["production", "runs", "recent"], queryFn: () => api.productionRuns({ days: 7 }) });
  const canOperate = can(me, "session.operate");

  const rows = lines.data ?? [];
  const todayByProduct = perProduct(
    rows.filter((l) => l.units_today !== null),
    (l) => l.units_today ?? 0,
  ).map((p) => ({ ...p }));
  const sums = summary.data;
  const awaiting = sums?.products.reduce((n, p) => n + p.awaiting_reference, 0) ?? 0;
  const disputed = sums?.products.reduce((n, p) => n + p.disputed, 0) ?? 0;
  const open = rows.filter((l) => l.open_run).length;
  const measured = sums?.products.filter((p) => p.mean_accuracy !== null) ?? [];

  return (
    <>
      <PageHeader
        title="Production"
        subtitle="What each line is making right now, and how far the count can be trusted."
        actions={
          <Link to="/production/runs" className="btn-ghost">
            <Timer size={15} /> All runs
          </Link>
        }
      />

      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {todayByProduct.length ? (
          todayByProduct.map((p) => (
            <StatCard
              key={p.name}
              label={`${p.name} today`}
              value={p.total.toLocaleString()}
              hint={`${p.unit.many} counted by runs opened today`}
              icon={Factory}
              accent
            />
          ))
        ) : (
          <StatCard
            label="Output today"
            value="—"
            hint={rows.length ? "No run has been open on any line today" : "No production line is set up yet"}
            icon={Factory}
            accent
          />
        )}
        <StatCard
          label="Runs counting"
          value={String(open)}
          hint={rows.length ? `${rows.length} ${rows.length === 1 ? "line" : "lines"} in all` : "—"}
          icon={Timer}
        />
        <StatCard
          label="Needing a reference count"
          value={String(awaiting)}
          hint={disputed ? `${disputed} disputed, awaiting sign-off` : "Closed runs not yet checked"}
          icon={ClipboardCheck}
        />
        {measured.length ? (
          measured.map((p) => (
            <StatCard
              key={p.product_name}
              label={`${p.product_name} accuracy`}
              value={pct(p.mean_accuracy)}
              hint={`${p.verified_runs} ${p.verified_runs === 1 ? "run" : "runs"} checked, last ${sums!.days} days · target ${pct(sums!.target)}`}
              icon={Gauge}
            />
          ))
        ) : (
          <StatCard
            label="Accuracy"
            value="—"
            hint="No run has a reference count yet, so there is nothing to measure against"
            icon={Gauge}
          />
        )}
      </div>

      {sums && sums.lines_without_camera > 0 && (
        <p role="status" className="mb-4 rounded-lg bg-warn/10 px-3 py-2 text-sm text-warn">
          {sums.lines_without_camera} {sums.lines_without_camera === 1 ? "line has" : "lines have"} no camera
          registered, so nothing can be counted there yet.
        </p>
      )}

      <section className="card mb-6 overflow-hidden">
        <h2 className="border-b border-line px-5 py-3 text-sm font-bold text-ink">Lines</h2>
        {lines.isPending ? (
          <table className="w-full">
            <SkeletonRows rows={3} cols={6} />
          </table>
        ) : rows.length ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-ground">
                <tr>
                  <th className="th">Line</th>
                  <th className="th">Cameras</th>
                  <th className="th">Current run</th>
                  <th className="th">Plan</th>
                  <th className="th text-right">Today</th>
                  <th className="th">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((l, i) => (
                  <LineRow key={l.bay_id} line={l} index={i} canOperate={canOperate} />
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title="No production line yet"
            body="A line is a counting point that has been given a product. Set one up under Lines & products."
          />
        )}
      </section>

      <section className="card overflow-hidden">
        <h2 className="border-b border-line px-5 py-3 text-sm font-bold text-ink">Recent runs</h2>
        {recent.data?.length ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-ground">
                <tr>
                  <th className="th">Run</th>
                  <th className="th">Status</th>
                  <th className="th text-right">Counted</th>
                  <th className="th text-right">Reference</th>
                  <th className="th text-right">Accuracy</th>
                </tr>
              </thead>
              <tbody>
                {[...recent.data].sort(newestFirst).slice(0, 8).map((r, i) => (
                  <MotionRow key={r.id} index={i}>
                    <td className="td">
                      <div className="font-medium text-ink">{runName(r)}</div>
                      <div className="text-xs text-muted">{r.product_name}</div>
                    </td>
                    <td className="td">
                      <RunBadge status={r.status} />
                    </td>
                    <td className="td num text-right">{count(r.ai_count, unitOfRun(r))}</td>
                    <td className="td num text-right">
                      {r.manual_count === null ? <span className="text-faint">—</span> : r.manual_count.toLocaleString()}
                    </td>
                    <td className="td num text-right">{pct(r.accuracy)}</td>
                  </MotionRow>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState title="No runs yet" body="Runs appear here as soon as a line is started, by a person or by its first count." />
        )}
      </section>
    </>
  );
}
