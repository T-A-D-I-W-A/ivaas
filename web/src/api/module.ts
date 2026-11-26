/**
 * Which part of the product a tenant works in (ADR 0002).
 *
 * A bay that was given a product type is a counting line: it makes runs of units, with
 * no truck, no plate and nothing coming back. A bay with none loads trucks with crates,
 * as it always has. A tenant is one or the other, or in transition both, and the portal
 * shows the screens that fit rather than crate screens with the words changed.
 */
import { useMemo } from "react";
import { useScope } from "./scope";
import type { Bay } from "./types";

export type Module = "crates" | "production" | "both";

export const isLine = (bay: Pick<Bay, "product_assigned">) => !!bay.product_assigned;

export function moduleOf(bays: Pick<Bay, "product_assigned">[]): Module {
  const lines = bays.filter(isLine).length;
  if (lines === 0) return "crates";
  return lines === bays.length ? "production" : "both";
}

/** A tenant with no bays yet has nothing to count: it starts where Bakers Inn does. */
export function useModule(): Module {
  const { bays } = useScope();
  return useMemo(() => moduleOf(bays), [bays]);
}
