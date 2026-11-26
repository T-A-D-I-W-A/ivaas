"""Which counter a camera runs for each `count` the node can be configured with.

The Bakers Inn rows (`stack`, `crate`, and any camera with a zone) are what `__main__`
did before product types, and must not move (ADR 0002).
"""

from __future__ import annotations

import pytest

from ivaas_pipeline.counters import COUNTS, CounterConfigError, build_counter
from ivaas_pipeline.stages.counting import LineCrossingCounter
from ivaas_pipeline.stages.layers import PeriodicityLayerCounter
from ivaas_pipeline.stages.presence_counting import StackPresenceCounter
from ivaas_pipeline.stages.settle_counting import StackSettleCounter
from ivaas_pipeline.stages.stack_counting import StackCrossingCounter

LAYERS = PeriodicityLayerCounter()
LINE = {"key": "cc2", "line": [[960, 0], [960, 1080]]}
ZONE = {"key": "door", "zone": [100, 100, 800, 600]}


@pytest.mark.parametrize(
    ("cam", "count", "expected"),
    [
        (LINE, "stack", StackCrossingCounter),  # Bakers Inn, the default
        (LINE, "crate", LineCrossingCounter),  # Bakers Inn, per-crate mode
        (ZONE, "stack", StackPresenceCounter),  # Bakers Inn door cameras
        (ZONE, "crate", StackPresenceCounter),  # a zone wins whatever `count` says
        (LINE, "line", LineCrossingCounter),  # a conveyor
        (LINE, "settle", StackSettleCounter),  # a picking area
        ({"key": "pick"}, "settle", StackSettleCounter),  # settle needs no geometry
        (ZONE, "presence", StackPresenceCounter),
    ],
)
def test_each_count_picks_its_counter(cam, count, expected):
    assert isinstance(build_counter(cam, count, LAYERS), expected)


def test_every_count_a_node_may_be_given_is_handled():
    for count in COUNTS:
        cam = ZONE if count == "presence" else LINE
        assert build_counter(cam, count, LAYERS) is not None


def test_an_unknown_count_is_refused_not_guessed():
    with pytest.raises(CounterConfigError, match="unknown counter 'teleport'"):
        build_counter(LINE, "teleport", LAYERS)


def test_presence_without_a_zone_and_a_camera_with_no_geometry_are_refused():
    with pytest.raises(CounterConfigError, match="no zone"):
        build_counter(LINE, "presence", LAYERS)
    with pytest.raises(CounterConfigError, match="line or a zone"):
        build_counter({"key": "x"}, "stack", LAYERS)
