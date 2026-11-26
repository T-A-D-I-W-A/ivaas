/**
 * What a bay counts, as a word (ADR 0002).
 *
 * Crates until a product type says otherwise, and also when the API is older than
 * product types and sends no unit at all, so a Bakers Inn portal reads as it always did.
 */
export interface Unit {
  one: string;
  many: string;
}

export const CRATE: Unit = { one: "crate", many: "crates" };

export function unitOf(x?: { unit_singular?: string; unit_plural?: string } | null): Unit {
  return x?.unit_singular && x?.unit_plural ? { one: x.unit_singular, many: x.unit_plural } : CRATE;
}

/** "Crates", "Packets": for a label that starts a line. */
export function cap(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

/** "1 crate", "12 packets": the word agreeing with the number. */
export function counted(n: number, unit: Unit): string {
  return `${n} ${n === 1 ? unit.one : unit.many}`;
}
