import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Pencil, Play, Square, X } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { ProductionLine, ProductionRun, SessionStatus } from "../../api/types";
import { type Me, can } from "../../auth/session";
import { EmptyState, PageHeader, dateTime, pct } from "../../components/ui";
import { useToast } from "../../components/toast";
import { MotionRow, Segmented, SkeletonRows } from "../../motion";
import { PlanProgress, Rate, RunBadge, count, duration, newestFirst, runName, unitOfRun } from "./shared";

const FILTERS: { value: SessionStatus | "all"; label: string }[] = [
  { value: "all", label: "All" },
  { value: "open", label: "Counting" },
  { value: "closed", label: "Needs reference" },
  { value: "disputed", label: "Disputed" },
  { value: "reconciled", label: "Matched" },
  { value: "approved", label: "Signed off" },
];

const WINDOWS: { value: "1" | "7" | "30"; label: string }[] = [
  { value: "1", label: "Today" },
  { value: "7", label: "7 days" },
  { value: "30", label: "30 days" },
];

/** Start a run on a line, naming it and saying what it is meant to make. */
function StartRun({ lines, onDone }: { lines: ProductionLine[]; onDone: () => void }) {
  const free = lines.filter((l) => !l.open_run);
  const [bay, setBay] = useState("");
  const [label, setLabel] = useState("");
  const [plan, setPlan] = useState("");
  const toast = useToast();
  const chosen = free.find((l) => l.bay_id === bay) ?? free[0];
  const start = useMutation({
    mutationFn: () => api.startRun(chosen!.bay_id, label.trim() || undefined, plan ? Number(plan) : undefined),
    onSuccess: (r) => {
      toast({ severity: "success", title: `Run started on ${chosen!.name}`, detail: runName(r) });
      setLabel("");
      setPlan("");
      onDone();
    },
  });

  if (!lines.length) return null;
  if (!free.length) {
    return (
      <p className="card mb-4 px-5 py-3 text-sm text-muted">
        Every line has a run open. Close one to start another.
      </p>
    );
  }
  return (
    <form
      className="card mb-4 flex flex-wrap items-end gap-3 p-4"
      onSubmit={(e) => {
        e.preventDefault();
        start.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
        Line
        <select className="input h-9 min-w-[10rem]" value={chosen?.bay_id} onChange={(e) => setBay(e.target.value)}>
          {free.map((l) => (
            <option key={l.bay_id} value={l.bay_id}>
              {l.name} · {l.product_name}
            </option>
          ))}
        </select>
      </label>
      <label className="flex min-w-[12rem] flex-1 flex-col gap-1 text-xs font-semibold text-muted">
        Name (a batch, order or shift)
        <input
          className="input h-9"
          maxLength={120}
          placeholder="Batch 4412, shift A"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
        />
      </label>
      <label className="flex w-36 flex-col gap-1 text-xs font-semibold text-muted">
        Planned {chosen?.unit_plural ?? "units"}
        <input
          className="input num h-9"
          inputMode="numeric"
          placeholder="Optional"
          value={plan}
          onChange={(e) => setPlan(e.target.value.replace(/\D/g, ""))}
        />
      </label>
      <button className="btn-primary h-9" disabled={start.isPending || plan === "0"}>
        <Play size={14} /> {start.isPending ? "Starting…" : "Start run"}
      </button>
      {start.isError && <span className="basis-full text-xs text-bad">{(start.error as Error).message}</span>}
    </form>
  );
}

/** Rename a run or change its plan. The count is not an input: nobody edits what the camera saw. */
function EditRun({ run, onClose }: { run: ProductionRun; onClose: () => void }) {
  const qc = useQueryClient();
  const [label, setLabel] = useState(run.run_label ?? "");
  const [plan, setPlan] = useState(run.planned_units?.toString() ?? "");
  const save = useMutation({
    mutationFn: () => api.editRun(run.id, label.trim() || null, plan ? Number(plan) : null),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["production"] });
      onClose();
    },
  });
  return (
    <form
      className="flex flex-wrap items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <input
        aria-label="Run name"
        className="input h-8 w-44 text-xs"
        maxLength={120}
        placeholder="Name"
        value={label}
        onChange={(e) => setLabel(e.target.value)}
      />
      <input
        aria-label="Planned units"
        className="input num h-8 w-24 text-xs"
        inputMode="numeric"
        placeholder="Plan"
        value={plan}
        onChange={(e) => setPlan(e.target.value.replace(/\D/g, ""))}
      />
      <button className="btn-primary btn-sm" disabled={save.isPending} aria-label="Save">
        <Check size={13} />
      </button>
      <button type="button" className="btn-ghost btn-sm" onClick={onClose} aria-label="Cancel">
        <X size={13} />
      </button>
      {save.isError && <span className="basis-full text-xs text-bad">{(save.error as Error).message}</span>}
    </form>
  );
}

function Row({ run, line, index, canOperate }: { run: ProductionRun; line?: string; index: number; canOperate: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const close = useMutation({
    mutationFn: () => api.closeSession(run.id),
    onSuccess: () => {
      toast({
        severity: "success",
        title: `Run closed · ${runName(run)}`,
        detail: "It now needs a reference count under Reference counts.",
      });
      qc.invalidateQueries({ queryKey: ["production"] });
    },
  });
  const unit = unitOfRun(run);
  return (
    <MotionRow index={index}>
      <td className="td">
        {editing ? (
          <EditRun run={run} onClose={() => setEditing(false)} />
        ) : (
          <>
            <div className="font-medium text-ink">{runName(run)}</div>
            <div className="text-xs text-muted">
              {line ?? "Line"} · {run.product_name}
            </div>
          </>
        )}
      </td>
      <td className="td text-sm text-muted">{dateTime(run.opened_at)}</td>
      <td className="td text-sm text-muted">{duration(run.elapsed_s)}</td>
      <td className="td num text-right font-semibold text-ink">{count(run.ai_count, unit)}</td>
      <td className="td">
        <PlanProgress run={run} />
      </td>
      <td className="td text-right text-sm">
        <Rate value={run.rate_per_min} />
      </td>
      <td className="td num text-right">
        {run.manual_count === null ? <span className="text-faint">—</span> : run.manual_count.toLocaleString()}
        {run.accuracy !== null && <div className="text-xs text-muted">{pct(run.accuracy)}</div>}
      </td>
      <td className="td">
        <RunBadge status={run.status} />
      </td>
      <td className="td text-right">
        {canOperate && !editing && (
          <div className="flex justify-end gap-1.5">
            <button className="btn-ghost btn-sm" onClick={() => setEditing(true)} aria-label={`Edit ${runName(run)}`}>
              <Pencil size={13} />
            </button>
            {run.status === "open" && (
              <button className="btn-ghost btn-sm" disabled={close.isPending} onClick={() => close.mutate()}>
                <Square size={13} /> Close
              </button>
            )}
          </div>
        )}
        {close.isError && <div className="mt-1 text-xs text-bad">{(close.error as Error).message}</div>}
      </td>
    </MotionRow>
  );
}

export default function ProductionRuns({ me }: { me: Me | undefined }) {
  const qc = useQueryClient();
  const [filter, setFilter] = useState<SessionStatus | "all">("all");
  const [win, setWin] = useState<"1" | "7" | "30">("7");
  const lines = useQuery({ queryKey: ["production", "lines"], queryFn: api.productionLines });
  const runs = useQuery({
    queryKey: ["production", "runs", win],
    queryFn: () => api.productionRuns({ days: Number(win) }),
  });
  const canOperate = can(me, "session.operate");
  const nameOf = (id: string) => lines.data?.find((l) => l.bay_id === id)?.name;
  const all = [...(runs.data ?? [])].sort(newestFirst);
  const shown = filter === "all" ? all : all.filter((r) => r.status === filter);
  const refresh = () => qc.invalidateQueries({ queryKey: ["production"] });

  return (
    <>
      <PageHeader
        title="Runs"
        subtitle="Each run is what one line made over one stretch: a batch, an order or a shift."
        actions={<Segmented label="Window" options={WINDOWS} value={win} onChange={setWin} />}
      />
      {canOperate && <StartRun lines={lines.data ?? []} onDone={refresh} />}
      <div className="mb-3">
        <Segmented
          label="Status"
          options={FILTERS.map((f) => ({
            ...f,
            count: f.value === "all" ? undefined : all.filter((r) => r.status === f.value).length,
          }))}
          value={filter}
          onChange={setFilter}
        />
      </div>
      <div className="card overflow-hidden">
        {runs.isPending ? (
          <table className="w-full">
            <SkeletonRows rows={5} cols={9} />
          </table>
        ) : shown.length ? (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-ground">
                <tr>
                  <th className="th">Run</th>
                  <th className="th">Opened</th>
                  <th className="th">Duration</th>
                  <th className="th text-right">Counted</th>
                  <th className="th">Plan</th>
                  <th className="th text-right">Rate</th>
                  <th className="th text-right">Reference</th>
                  <th className="th">Status</th>
                  <th className="th">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r, i) => (
                  <Row key={r.id} run={r} line={nameOf(r.bay_id)} index={i} canOperate={canOperate} />
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title={filter === "all" ? "No runs in this window" : "No runs match this filter"}
            body="A run opens when someone starts it, or when a line counts its first unit."
          />
        )}
      </div>
    </>
  );
}
