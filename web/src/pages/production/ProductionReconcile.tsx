import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import type { ApprovalReason, ProductionRun } from "../../api/types";
import { type Me, can } from "../../auth/session";
import { EmptyState, PageHeader, VarianceBar, dateTime, pct } from "../../components/ui";
import { useToast } from "../../components/toast";
import { MotionRow } from "../../motion";
import { RUN_APPROVAL_REASONS, RunBadge, count, newestFirst, runName, runReason, unitOfRun } from "./shared";

/**
 * The reference count goes in without the camera's figure beside it. Typing a number in
 * after seeing the other one is a correction, not a check, and it would flatter the very
 * accuracy this screen exists to report.
 */
function Reference({ run }: { run: ProductionRun }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [value, setValue] = useState("");
  const unit = unitOfRun(run);
  const save = useMutation({
    mutationFn: (n: number) => api.reconcile(run.id, n),
    onSuccess: (s) => {
      toast({
        severity: s.status === "reconciled" ? "success" : "warning",
        title: `${runName(run)}: ${s.status === "reconciled" ? "matched" : "disputed"}`,
        detail:
          s.status === "reconciled"
            ? "The camera's count agrees with the reference."
            : "The two counts differ by more than the target allows. Someone needs to sign it off.",
      });
      setValue("");
      qc.invalidateQueries({ queryKey: ["production"] });
    },
  });
  return (
    <form
      className="flex items-center gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        if (value !== "") save.mutate(Number(value));
      }}
    >
      <input
        aria-label={`Reference count for ${runName(run)}`}
        className="input num h-9 w-32"
        inputMode="numeric"
        placeholder={`${unit.many} made`}
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))}
      />
      <button className="btn-primary btn-sm" disabled={value === "" || save.isPending}>
        <Check size={13} /> {save.isPending ? "Saving…" : "Record"}
      </button>
      {save.isError && <span className="text-xs text-bad">{(save.error as Error).message}</span>}
    </form>
  );
}

/**
 * Accepting a discrepancy. The counts stay exactly as they were: this records that a
 * person looked at the difference and took it, and why.
 */
function SignOff({ run, allowed }: { run: ProductionRun; allowed: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ApprovalReason>("damaged_removed");
  const [note, setNote] = useState("");
  const approve = useMutation({
    mutationFn: () => api.approve(run.id, reason, note),
    onSuccess: () => {
      setOpen(false);
      toast({
        severity: "success",
        title: `Signed off · ${runName(run)}`,
        detail: "The difference is accepted; neither count has changed.",
      });
      qc.invalidateQueries({ queryKey: ["production"] });
    },
  });
  if (!allowed) return <span className="text-xs text-faint">Awaiting sign-off</span>;
  if (!open) {
    return (
      <button className="btn-ghost btn-sm" onClick={() => setOpen(true)}>
        <ShieldCheck size={13} /> Sign off
      </button>
    );
  }
  return (
    <form
      className="flex flex-col gap-1.5"
      onSubmit={(e) => {
        e.preventDefault();
        approve.mutate();
      }}
    >
      <select
        aria-label="Reason"
        className="input h-8 text-xs"
        value={reason}
        onChange={(e) => setReason(e.target.value as ApprovalReason)}
      >
        {RUN_APPROVAL_REASONS.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </select>
      <input
        aria-label="Note"
        className="input h-8 text-xs"
        placeholder="Note (optional)"
        maxLength={280}
        value={note}
        onChange={(e) => setNote(e.target.value)}
      />
      <div className="flex gap-1.5">
        <button className="btn-primary btn-sm" disabled={approve.isPending}>
          <Check size={13} /> {approve.isPending ? "Saving…" : "Confirm"}
        </button>
        <button type="button" className="btn-ghost btn-sm" onClick={() => setOpen(false)} aria-label="Cancel">
          <X size={13} />
        </button>
      </div>
      {approve.isError && <span className="text-xs text-bad">{(approve.error as Error).message}</span>}
    </form>
  );
}

function Section({ title, hint, children }: { title: string; hint: string; children: React.ReactNode }) {
  return (
    <section className="card mb-6 overflow-hidden">
      <div className="border-b border-line px-5 py-3">
        <h2 className="text-sm font-bold text-ink">{title}</h2>
        <p className="text-xs text-muted">{hint}</p>
      </div>
      {children}
    </section>
  );
}

export default function ProductionReconcile({ me }: { me: Me | undefined }) {
  const runs = useQuery({
    queryKey: ["production", "runs", "reconcile"],
    queryFn: () => api.productionRuns({ days: 30 }),
  });
  const mayRecord = can(me, "reconciliation.resolve");
  const all = [...(runs.data ?? [])].sort(newestFirst);
  const waiting = all.filter((r) => r.status === "closed");
  const disputed = all.filter((r) => r.status === "disputed");
  const settled = all.filter((r) => r.status === "reconciled" || r.status === "approved").slice(0, 10);

  return (
    <>
      <PageHeader
        title="Reference counts"
        subtitle="Check what the cameras counted against what the production record says was made."
      />
      <Section
        title="Needs a reference count"
        hint="Enter the figure from the production record. The camera's count stays hidden until you have."
      >
        {waiting.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Run</th>
                <th className="th">Closed</th>
                <th className="th">Reference count</th>
              </tr>
            </thead>
            <tbody>
              {waiting.map((r, i) => (
                <MotionRow key={r.id} index={i}>
                  <td className="td">
                    <div className="font-medium text-ink">{runName(r)}</div>
                    <div className="text-xs text-muted">{r.product_name}</div>
                  </td>
                  <td className="td text-sm text-muted">{r.closed_at ? dateTime(r.closed_at) : "—"}</td>
                  <td className="td">
                    {mayRecord ? <Reference run={r} /> : <span className="text-xs text-faint">Awaiting a reference count</span>}
                  </td>
                </MotionRow>
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="Nothing waiting" body="Every closed run has a reference count." />
        )}
      </Section>

      <Section
        title="Disputed"
        hint="The two counts differ by more than the target allows. Signing off accepts the difference and leaves both counts as they are."
      >
        {disputed.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Run</th>
                <th className="th text-right">Counted</th>
                <th className="th text-right">Reference</th>
                <th className="th">Difference</th>
                <th className="th text-right">Accuracy</th>
                <th className="th">Sign-off</th>
              </tr>
            </thead>
            <tbody>
              {disputed.map((r, i) => (
                <MotionRow key={r.id} index={i}>
                  <td className="td font-medium text-ink">{runName(r)}</td>
                  <td className="td num text-right">{count(r.ai_count, unitOfRun(r))}</td>
                  <td className="td num text-right">{r.manual_count?.toLocaleString()}</td>
                  <td className="td">
                    <VarianceBar variance={r.variance} manual={r.manual_count} />
                  </td>
                  <td className="td num text-right text-warn">{pct(r.accuracy)}</td>
                  <td className="td">
                    <SignOff run={r} allowed={mayRecord} />
                  </td>
                </MotionRow>
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="Nothing disputed" body="No run is waiting for a sign-off." />
        )}
      </Section>

      <Section title="Recently settled" hint="Matched, or signed off by a person with their reason on record.">
        {settled.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Run</th>
                <th className="th">Status</th>
                <th className="th text-right">Counted</th>
                <th className="th text-right">Reference</th>
                <th className="th text-right">Accuracy</th>
                <th className="th">Signed off</th>
              </tr>
            </thead>
            <tbody>
              {settled.map((r, i) => (
                <MotionRow key={r.id} index={i}>
                  <td className="td font-medium text-ink">{runName(r)}</td>
                  <td className="td">
                    <RunBadge status={r.status} />
                  </td>
                  <td className="td num text-right">{count(r.ai_count, unitOfRun(r))}</td>
                  <td className="td num text-right">{r.manual_count?.toLocaleString()}</td>
                  <td className="td num text-right">{pct(r.accuracy)}</td>
                  <td className="td text-xs">
                    {r.status === "approved" ? (
                      <>
                        <div className="font-semibold text-ink">{runReason(r.approval_reason)}</div>
                        <div className="text-muted">{r.approved_by}</div>
                        {r.approval_note && <div className="italic text-faint">“{r.approval_note}”</div>}
                      </>
                    ) : (
                      <span className="text-faint">—</span>
                    )}
                  </td>
                </MotionRow>
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="Nothing settled yet" body="Settled runs appear here once a reference count has been recorded." />
        )}
      </Section>
    </>
  );
}
