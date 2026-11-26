"""Which counter a camera runs, from the node's configuration (ADR 0002).

`count` comes from the bay's product type (the API stamps it into the node's config),
or is the node's own setting where no product type was chosen. The rules here are the
ones `__main__` used inline before product types, moved so they can be tested:

- a camera drawn with a **zone** counts what sits in it (`StackPresenceCounter`),
  whatever `count` says: a door camera sees stacks only once inside the truck;
- `stack`: one crossing per stack, carrying its layer count (the default, crates);
- `settle`: a stack counts once it has been set down and stays put;
- `line`, and the older `crate`: one count per tracked item crossing the line, which is
  what a conveyor needs.
"""

from __future__ import annotations

from ivaas_pipeline.ports import LayerCounter
from ivaas_pipeline.stages.counting import Line, LineCrossingCounter
from ivaas_pipeline.stages.presence_counting import PresenceZone, StackPresenceCounter
from ivaas_pipeline.stages.settle_counting import StackSettleCounter
from ivaas_pipeline.stages.stack_counting import StackCrossingCounter

COUNTS = ("stack", "crate", "line", "settle", "presence")


class CounterConfigError(ValueError):
    pass


def build_counter(cam: dict, count: str, layers: LayerCounter):
    if count not in COUNTS:
        raise CounterConfigError(f"unknown counter {count!r}; one of {', '.join(COUNTS)}")
    if "zone" in cam:
        return StackPresenceCounter(PresenceZone(*cam["zone"]), layers)
    if count == "presence":
        raise CounterConfigError(f"camera {cam.get('key')!r} counts presence but has no zone")
    if count == "settle":
        return StackSettleCounter(layers)
    if "line" not in cam:
        raise CounterConfigError(f"camera {cam.get('key')!r} needs a line or a zone")
    (ax, ay), (bx, by) = cam["line"]
    line = Line((ax, ay), (bx, by))
    if count == "stack":
        return StackCrossingCounter(line, layers)
    return LineCrossingCounter(line)
