"""Offline analysis of a video of a production line: count units, whatever they are.

`analyse.py` counts stacks of crates onto a truck and reads the plate. This counts
items on a belt: detect, track, and count each item once as it crosses a line drawn
through the middle of the frame. It is what the portal runs for a product type that is
not crates (ADR 0002), so an uploaded clip of a snack line can be demonstrated before
the customer's own footage exists to train a detector on.

Two assumptions are the demo's, not facts about the footage, and the report says so:

* the line is the frame's centre, perpendicular to the direction the belt runs
  (`flow`), because an upload has no camera setup to draw one in;
* every detector label is treated as the product, because a general detector or a
  vision model has no label of its own for "NFL snack".

The counted number is the AI's count and is reconciled against a person's like any
other. Nothing here makes it more than that.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import timedelta

import cv2
import numpy as np

from ivaas_pipeline.analyse import EPOCH, AnalysisResult, Event, Load
from ivaas_pipeline.ports import Detector
from ivaas_pipeline.stages.counting import Line, LineCrossingCounter
from ivaas_pipeline.stages.tracking import IouTracker
from ivaas_pipeline.types import Detection, Frame

log = logging.getLogger(__name__)

ITEM = "item"
FLOWS = ("horizontal", "vertical")
#: frames saved as evidence: enough to check the count by eye, bounded so a long clip
#: does not write thousands of images
MAX_FRAMES = 60

SaveFrame = Callable[[str, np.ndarray], str]


class AsItem:
    """Whatever the detector calls what it found, it is the product here."""

    def __init__(self, inner: Detector) -> None:
        self._inner = inner

    def detect(self, frame: Frame) -> Sequence[Detection]:
        return [Detection(d.box, ITEM, d.confidence) for d in self._inner.detect(frame)]


def centre_line(width: int, height: int, flow: str) -> Line:
    """The line items cross: through the middle, square to the way the belt runs."""
    if flow not in FLOWS:
        raise ValueError(f"flow is one of {', '.join(FLOWS)}")
    if flow == "horizontal":  # belt runs left to right, the line stands upright
        return Line((width / 2, 0.0), (width / 2, float(height)))
    return Line((0.0, height / 2), (float(width), height / 2))


def annotate(image: np.ndarray, box, label: str, line: Line) -> np.ndarray:
    out = image.copy()
    cv2.line(out, tuple(int(v) for v in line.a), tuple(int(v) for v in line.b), (0, 200, 255), 3)
    x1, y1, x2, y2 = (int(v) for v in (box.x1, box.y1, box.x2, box.y2))
    cv2.rectangle(out, (x1, y1), (x2, y2), (125, 24, 200), 4)
    cv2.putText(
        out, label, (x1 + 6, max(30, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3
    )
    cv2.putText(
        out, label, (x1 + 6, max(30, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (125, 24, 200), 2
    )
    return out


def analyse_units(
    path: str,
    *,
    detector: Detector,
    unit_singular: str = "unit",
    unit_plural: str = "units",
    flow: str = "horizontal",
    sample_fps: float = 8.0,
    save_frame: SaveFrame | None = None,
    progress: Callable[[float], None] | None = None,
) -> AnalysisResult:
    """Count the items that cross the centre line, once each.

    One run covers the whole clip: `loads` holds a single entry whose `crates` field
    carries the unit count (the field predates product types; the job says which unit
    it is).
    """
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        raise ValueError(f"cannot open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 20.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    stride = max(1, round(fps / max(sample_fps, 0.1)))
    sampled_fps = fps / stride
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    line = centre_line(width, height, flow)
    items = AsItem(detector)
    # a track survives about a second without being seen, whatever the sample rate
    tracker = IouTracker(0.2, max(2, int(sampled_fps)))
    counter = LineCrossingCounter(line, frozenset({ITEM}))

    result = AnalysisResult(duration_s=total / fps)
    counted: set[int] = set()
    first_s: float | None = None
    last_s = 0.0
    saved = 0
    i = 0
    while True:
        ok, img = cap.read()
        if not ok:
            break
        i += 1
        if i % stride:
            continue
        t = i / fps
        frame = Frame("upload", img, EPOCH + timedelta(seconds=t))
        tracks = tracker.update(items.detect(frame))
        for c in counter.update(frame, tracks):
            if c.track_id in counted:  # one item is one unit, however it wobbles over the line
                continue
            counted.add(c.track_id)
            n = len(counted)
            first_s = t if first_s is None else first_s
            last_s = t
            key = None
            if save_frame is not None and saved < MAX_FRAMES:
                track = next((tr for tr in tracks if tr.track_id == c.track_id), None)
                if track is not None:
                    saved += 1
                    key = save_frame(
                        f"unit-{n:05d}-{int(t)}s.jpg",
                        annotate(img, track.box, f"#{n}", line),
                    )
            result.timeline.append(
                Event(t, "unit_counted", f"{unit_singular.capitalize()} {n} counted", key)
            )
        if progress is not None and total and i % (stride * 25) == 0:
            progress(i / total)
    cap.release()

    n = len(counted)
    if n:
        result.loads = [Load(start_s=first_s or 0.0, end_s=last_s, stacks=n, crates=n)]
        result.timeline.append(
            Event(last_s, "run_ended", f"{n} {unit_singular if n == 1 else unit_plural} counted")
        )
    result.timeline.sort(key=lambda e: e.at_s)
    return result
