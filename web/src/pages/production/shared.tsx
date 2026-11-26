/**
 * What the production screens share: the words, and the rules for not inventing a figure.
 *
 * A run is spoken of in its own unit (the product it counted when it opened), never
 * "crates"; a figure that was not measured is a dash with a reason, never a zero.
 */
import { motion } from "framer-motion";
import type { ApprovalReason, ProductionRun, SessionStatus } from "../../api/types";

type Said = { one: string; many: string };
export const unitOfRun = (r: Pick<ProductionRun, "unit_singular" | "unit_plural">): Said => ({
  one: r.unit_singular,
  many: r.unit_plural,
});

/** "1 packet", "12,480 packets": the word agreeing with the number. */
export const count = (n: number, u: Said) => `${n.toLocaleString()} ${n === 1 ? u.one : u.many}`;

/** A run's name: what a person called it, else what it is. Never a made-up reference. */
export const runName = (r: Pick<ProductionRun, "run_label" | "opened_at">) =>
  r.run_label ?? `Unnamed run · ${new Date(r.opened_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}`;

export function duration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  if (m < 1) return "under a minute";
  const h = Math.floor(m / 60);
  return h ? `${h} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`;
}

/** Units a minute, or why there is no figure yet. */
export function Rate({ value, unit }: { value: number | null; unit?: string }) {
  if (value === null) {
    return (
      <span className="text-faint" title="Too early to say: a run needs a couple of minutes behind it">
        —
      </span>
    );
  }
  return (
    <span className="num">
      {value >= 10 ? Math.round(value).toLocaleString() : value.toFixed(1)}
      {unit ? ` ${unit}/min` : "/min"}
    </span>
  );
}

/** How far a run is through its plan; says so when there is no plan to be through. */
export function PlanProgress({ run }: { run: ProductionRun }) {
  if (run.planned_units === null || run.progress === null) {
    return <span className="text-xs text-faint">No plan set</span>;
  }
  const w = Math.min(100, run.progress * 100);
  return (
    <div className="min-w-[8rem]">
      <div
        role="progressbar"
        aria-label="Progress against plan"
        aria-valuenow={Math.round(run.progress * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
        className="h-1.5 overflow-hidden rounded-full bg-line"
      >
        <div className={`h-full rounded-full ${run.progress > 1 ? "bg-warn" : "bg-brand"}`} style={{ width: `${w}%` }} />
      </div>
      <div className="num mt-1 text-xs text-muted">
        {Math.round(run.progress * 100)}% of {run.planned_units.toLocaleString()}
      </div>
    </div>
  );
}

const CHIP: Record<SessionStatus, { cls: string; dot: string; text: string }> = {
  open: { cls: "bg-accent-tint text-accent", dot: "bg-accent animate-pulse", text: "Counting" },
  closed: { cls: "bg-ground text-muted", dot: "bg-faint", text: "Needs reference count" },
  reconciled: { cls: "bg-good/10 text-good", dot: "bg-good", text: "Matched" },
  disputed: { cls: "bg-warn/10 text-warn", dot: "bg-warn", text: "Disputed" },
  approved: { cls: "bg-brand-tint text-brand", dot: "bg-brand", text: "Signed off" },
};

export function RunBadge({ status }: { status: SessionStatus }) {
  const s = CHIP[status];
  return (
    <motion.span
      key={status}
      initial={{ scale: 0.85 }}
      animate={{ scale: 1 }}
      transition={{ type: "spring", bounce: 0.4, duration: 0.4 }}
      className={`chip whitespace-nowrap transition-colors ${s.cls}`}
    >
      <span className={`dot ${s.dot}`} />
      {s.text}
    </motion.span>
  );
}

/** The fixed reasons a discrepancy can be accepted under, said for a production floor. */
export const RUN_APPROVAL_REASONS: { value: ApprovalReason; label: string }[] = [
  { value: "damaged_removed", label: "Damaged or rejected product removed" },
  { value: "camera_blocked", label: "Camera view blocked" },
  { value: "sheet_error", label: "Error in the production record" },
  { value: "ai_miscount", label: "AI miscount" },
  { value: "other", label: "Other" },
];

export const runReason = (r: ApprovalReason | null) =>
  RUN_APPROVAL_REASONS.find((x) => x.value === r)?.label ?? "—";

/** Sorted so the screen never shuffles under someone's hand: newest first. */
export const newestFirst = (a: ProductionRun, b: ProductionRun) =>
  b.opened_at.localeCompare(a.opened_at);

/** Output over a set of runs, kept per product: units of different products never add. */
export function perProduct<T extends { product_name: string | null; unit_singular: string; unit_plural: string }>(
  rows: T[],
  value: (r: T) => number,
) {
  const out = new Map<string, { name: string; unit: Said; total: number }>();
  for (const r of rows) {
    const key = r.product_name ?? "";
    const entry = out.get(key) ?? { name: r.product_name ?? "Unnamed product", unit: unitOfRun(r), total: 0 };
    entry.total += value(r);
    out.set(key, entry);
  }
  return [...out.values()];
}
