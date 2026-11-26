"""Product types: what a counting point counts, and how (ADR 0002).

Bakers Inn counts crates. NFL counts snacks on a belt. Detection, tracking, counting,
reconciliation and audit are the same code; what differs is the word on the screen,
the detector and the counting strategy. A product type names those three things.

A bay with no product type counts crates, as it always has, so a tenant that never
chooses one sees no change (`tests/test_bakers_inn_pinned.py`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid4

#: the most one crossing may carry, whatever the type: a detector fault must not post
#: an absurd count. The ingest schema enforces the same bound.
MAX_UNITS_PER_CROSSING = 40


class ProductTypeError(ValueError):
    pass


class CounterStrategy(StrEnum):
    """Which edge counter a point uses. The names are the pipeline's, so the node can
    be configured from a product type without a translation table."""

    STACK = "stack"  # one crossing per stack, carrying its layer count (crates)
    LINE = "line"  # one count per tracked item crossing a line (a conveyor)
    SETTLE = "settle"  # what is set down and stays put (a picking area)
    PRESENCE = "presence"  # what sits in a zone long enough


@dataclass
class ProductType:
    name: str
    unit_singular: str
    unit_plural: str
    counter: CounterStrategy = CounterStrategy.STACK
    #: a registered detector model, or None for the one the node already runs
    model_ref: str | None = None
    max_units_per_crossing: int = MAX_UNITS_PER_CROSSING
    id: UUID = field(default_factory=uuid4)

    def __post_init__(self) -> None:
        self.name = " ".join(self.name.split())
        self.unit_singular = " ".join(self.unit_singular.split()).lower()
        self.unit_plural = " ".join(self.unit_plural.split()).lower()
        if len(self.name) < 2:
            raise ProductTypeError("a product type needs a name")
        if not self.unit_singular or not self.unit_plural:
            raise ProductTypeError("name the unit, singular and plural (packet, packets)")
        if max(len(self.unit_singular), len(self.unit_plural)) > 24:
            raise ProductTypeError("a unit's name is at most 24 characters")
        if not 1 <= self.max_units_per_crossing <= MAX_UNITS_PER_CROSSING:
            raise ProductTypeError(
                f"one crossing carries 1 to {MAX_UNITS_PER_CROSSING} units at most"
            )

    def label(self, n: int) -> str:
        """`1 packet`, `12 packets`: the unit agreeing with the number."""
        return f"{n} {self.unit_singular if n == 1 else self.unit_plural}"


#: what a bay with no product type counts. Not stored: it is the behaviour before
#: product types existed, so it cannot be edited into something else by accident.
CRATE = ProductType(
    "Crates",
    "crate",
    "crates",
    CounterStrategy.STACK,
    id=UUID("00000000-0000-0000-0000-00000000c0a7"),
)


#: the config key that records which product type a node's counting came from
CONFIG_KEY = "product_type"


def stamped_config(config: dict, product: ProductType | None) -> dict:
    """The node's configuration with its bay's product type written in (ADR 0002).

    The type is stamped into the *stored* config rather than overlaid when it is served,
    so the config's version changes when the type does: a node notices, restarts onto
    it, and a rollback, a drift check and the signed offline snapshot all see it.

    With a type: `count` is its counter, the type's name and units are recorded, and
    its detector replaces the node's when it names one (keeping the architecture).
    With none (never assigned, or just returned to the default): a node that was
    stamped goes back to counting stacks, and one that never was is left untouched, so
    a Bakers Inn node's config is byte-for-byte what it was.
    """
    out = {k: v for k, v in config.items() if k != CONFIG_KEY}
    if product is None:
        if CONFIG_KEY in config and config.get("count") != CounterStrategy.STACK.value:
            out["count"] = CounterStrategy.STACK.value
        return out
    out["count"] = product.counter.value
    out[CONFIG_KEY] = {
        "id": str(product.id),
        "name": product.name,
        "unit_singular": product.unit_singular,
        "unit_plural": product.unit_plural,
    }
    if product.model_ref:
        arch = (config.get("model") or {}).get("arch", "rtdetr")
        out["model"] = {"version_id": product.model_ref, "arch": arch}
    return out
