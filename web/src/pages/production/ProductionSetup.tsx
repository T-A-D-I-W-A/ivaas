import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { api, type ProductTypeInput } from "../../api/client";
import { useScope } from "../../api/scope";
import type { Bay, CounterStrategy, ProductType } from "../../api/types";
import { type Me, can } from "../../auth/session";
import { EmptyState, PageHeader } from "../../components/ui";
import { useToast } from "../../components/toast";

const COUNTERS: { value: CounterStrategy; label: string; hint: string }[] = [
  { value: "line", label: "Crossing a line", hint: "Each item counts once as it passes a line: a conveyor or a counting point." },
  { value: "settle", label: "Set down and left", hint: "Counts what is put down and stays: a collection or picking area." },
  { value: "presence", label: "Sitting in a zone", hint: "Counts what stays in a drawn zone long enough. Needs a zone on the camera." },
  { value: "stack", label: "Stacked items", hint: "Counts each stack by its layers, as for crates on a trolley." },
];

const BLANK: ProductTypeInput = { name: "", unit_singular: "", unit_plural: "", counter: "line" };

/** Make or change a product: the unit it is counted in, and how it is counted. */
function ProductForm({ product, onDone }: { product?: ProductType; onDone: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [f, setF] = useState<ProductTypeInput>(
    product
      ? {
          name: product.name,
          unit_singular: product.unit_singular,
          unit_plural: product.unit_plural,
          counter: product.counter,
          model_ref: product.model_ref,
          max_units_per_crossing: product.max_units_per_crossing,
        }
      : BLANK,
  );
  const save = useMutation({
    mutationFn: () => (product ? api.updateProductType(product.id, f) : api.createProductType(f)),
    onSuccess: (p) => {
      toast({
        severity: "success",
        title: product ? `${p.name} updated` : `${p.name} added`,
        detail: product ? "Lines counting it pick the change up on their next check-in." : "Give a line this product to start counting it.",
      });
      qc.invalidateQueries({ queryKey: ["product-types"] });
      qc.invalidateQueries({ queryKey: ["bays"] });
      qc.invalidateQueries({ queryKey: ["production"] });
      onDone();
    },
  });
  const set = (patch: Partial<ProductTypeInput>) => setF((x) => ({ ...x, ...patch }));
  const hint = COUNTERS.find((c) => c.value === f.counter)?.hint;
  return (
    <form
      className="grid gap-3 border-b border-line bg-ground/50 p-5 sm:grid-cols-2 lg:grid-cols-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted lg:col-span-2">
        Product
        <input className="input h-9" required minLength={2} maxLength={80} placeholder="Cheese puffs 50 g" value={f.name} onChange={(e) => set({ name: e.target.value })} />
      </label>
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
        One is a…
        <input className="input h-9" required maxLength={24} placeholder="packet" value={f.unit_singular} onChange={(e) => set({ unit_singular: e.target.value })} />
      </label>
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
        Many are…
        <input className="input h-9" required maxLength={24} placeholder="packets" value={f.unit_plural} onChange={(e) => set({ unit_plural: e.target.value })} />
      </label>
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted lg:col-span-2">
        How it is counted
        <select className="input h-9" value={f.counter} onChange={(e) => set({ counter: e.target.value as CounterStrategy })}>
          {COUNTERS.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </select>
        <span className="font-normal text-muted">{hint}</span>
      </label>
      <label className="flex flex-col gap-1 text-xs font-semibold text-muted">
        Most in one crossing
        <input
          className="input num h-9"
          type="number"
          min={1}
          max={40}
          value={f.max_units_per_crossing ?? 40}
          onChange={(e) => set({ max_units_per_crossing: Number(e.target.value) })}
        />
        <span className="font-normal text-muted">A guard against a fault posting an absurd count.</span>
      </label>
      <div className="flex items-end gap-2">
        <button className="btn-primary h-9" disabled={save.isPending}>
          <Check size={14} /> {save.isPending ? "Saving…" : product ? "Save" : "Add product"}
        </button>
        <button type="button" className="btn-ghost h-9" onClick={onDone}>
          <X size={14} /> Cancel
        </button>
      </div>
      {save.isError && <p className="text-xs text-bad sm:col-span-2 lg:col-span-4">{(save.error as Error).message}</p>}
    </form>
  );
}

/** Which product a counting point makes: giving it one is what makes it a line. */
function LineRow({ bay, products, allowed }: { bay: Bay; products: ProductType[]; allowed: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const assign = useMutation({
    mutationFn: (id: string | null) => api.setBayProduct(bay.id, id),
    onSuccess: (r) => {
      toast({
        severity: "success",
        title: r.assigned ? `${bay.name} now counts ${r.product_type.name}` : `${bay.name} is no longer a production line`,
        detail: "Its edge node picks the change up on its next check-in.",
      });
      qc.invalidateQueries({ queryKey: ["bays"] });
      qc.invalidateQueries({ queryKey: ["production"] });
    },
  });
  const current = bay.product_assigned ? products.find((p) => p.name === bay.product_type)?.id ?? "" : "";
  return (
    <tr className="border-t border-line">
      <td className="td font-medium text-ink">{bay.name}</td>
      <td className="td">
        <select
          aria-label={`Product for ${bay.name}`}
          className="input h-9 min-w-[14rem]"
          disabled={!allowed || assign.isPending}
          value={current}
          onChange={(e) => assign.mutate(e.target.value || null)}
        >
          <option value="">Not a production line</option>
          {products.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.unit_plural})
            </option>
          ))}
        </select>
        {assign.isError && <div className="mt-1 text-xs text-bad">{(assign.error as Error).message}</div>}
      </td>
    </tr>
  );
}

export default function ProductionSetup({ me }: { me: Me | undefined }) {
  const qc = useQueryClient();
  const toast = useToast();
  const { bays } = useScope();
  const types = useQuery({ queryKey: ["product-types"], queryFn: api.productTypes });
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const allowed = can(me, "site.manage");
  const products = (types.data ?? []).filter((p) => !p.builtin);
  const remove = useMutation({
    mutationFn: (p: ProductType) => api.deleteProductType(p.id),
    onSuccess: (_, p) => {
      toast({ severity: "success", title: `${p.name} removed` });
      qc.invalidateQueries({ queryKey: ["product-types"] });
    },
  });

  return (
    <>
      <PageHeader
        title="Lines & products"
        subtitle="Say what each counting point makes. A point with a product is a production line."
      />

      <section className="card mb-6 overflow-hidden">
        <div className="flex items-center justify-between border-b border-line px-5 py-3">
          <h2 className="text-sm font-bold text-ink">Products</h2>
          {allowed && editing === null && (
            <button className="btn-primary btn-sm" onClick={() => setEditing("new")}>
              <Plus size={13} /> Add a product
            </button>
          )}
        </div>
        {editing === "new" && <ProductForm onDone={() => setEditing(null)} />}
        {products.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Product</th>
                <th className="th">Counted in</th>
                <th className="th">How</th>
                <th className="th">Detector</th>
                <th className="th">
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {products.map((p) =>
                editing === p.id ? (
                  <tr key={p.id}>
                    <td colSpan={5} className="p-0">
                      <ProductForm product={p} onDone={() => setEditing(null)} />
                    </td>
                  </tr>
                ) : (
                  <tr key={p.id} className="border-t border-line">
                    <td className="td font-medium text-ink">{p.name}</td>
                    <td className="td text-sm text-muted">{p.unit_plural}</td>
                    <td className="td text-sm text-muted">{COUNTERS.find((c) => c.value === p.counter)?.label}</td>
                    <td className="td text-sm text-muted">{p.model_ref ? "Own model" : "The node's current model"}</td>
                    <td className="td text-right">
                      {allowed && (
                        <div className="flex justify-end gap-1.5">
                          <button className="btn-ghost btn-sm" aria-label={`Edit ${p.name}`} onClick={() => setEditing(p.id)}>
                            <Pencil size={13} />
                          </button>
                          <button
                            className="btn-ghost btn-sm"
                            aria-label={`Remove ${p.name}`}
                            disabled={remove.isPending}
                            onClick={() => remove.mutate(p)}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ),
              )}
            </tbody>
          </table>
        ) : (
          editing !== "new" && (
            <EmptyState
              title="No product yet"
              body="Add what you make, in the unit you count it in, and give it to a counting point."
            />
          )
        )}
        {remove.isError && <p className="px-5 pb-3 text-xs text-bad">{(remove.error as Error).message}</p>}
      </section>

      <section className="card overflow-hidden">
        <h2 className="border-b border-line px-5 py-3 text-sm font-bold text-ink">Counting points</h2>
        {bays.length ? (
          <table className="w-full">
            <thead className="bg-ground">
              <tr>
                <th className="th">Point</th>
                <th className="th">Makes</th>
              </tr>
            </thead>
            <tbody>
              {bays.map((b) => (
                <LineRow key={b.id} bay={b} products={products} allowed={allowed} />
              ))}
            </tbody>
          </table>
        ) : (
          <EmptyState title="No counting point yet" body="Register one under Cameras, then give it a product here." />
        )}
      </section>
    </>
  );
}
