import cv2
import numpy as np
import pytest

from ivaas_pipeline.analyse_units import analyse_units, centre_line
from ivaas_pipeline.types import Box, Detection

FPS, W, H = 10, 320, 180


def write_clip(path, seconds):
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    for _ in range(FPS * seconds):
        w.write(np.zeros((H, W, 3), np.uint8))
    w.release()


class Belt:
    """Packets enter at the left every 2 s and ride right at 80 px/s; sample every frame."""

    def __init__(self, label="snack"):
        self.i, self.label = -1, label

    def detect(self, frame):
        self.i += 1
        t = self.i / FPS
        out = []
        for k in range(10):
            x = (t - k * 2.0) * 80.0
            if 0 <= x <= W - 30:
                out.append(Detection(Box(x, 70, x + 30, 100), self.label, 0.9))
        return out


def test_each_item_that_crosses_the_centre_is_counted_once(tmp_path):
    path = str(tmp_path / "belt.mp4")
    write_clip(path, 12)
    saved = []
    res = analyse_units(
        path,
        detector=Belt(),
        unit_singular="packet",
        unit_plural="packets",
        sample_fps=FPS,
        save_frame=lambda name, img: saved.append(name) or f"k/{name}",
    )
    # a packet spawned at 2k s reaches the centre (x=145) about 1.9 s later: six cross in 12 s
    counted = [e for e in res.timeline if e.kind == "unit_counted"]
    assert len(counted) == 6 and res.loads[0].crates == 6
    assert counted[0].detail == "Packet 1 counted" and counted[0].frame_key
    assert res.timeline[-1].kind == "run_ended" and "6 packets" in res.timeline[-1].detail
    assert len(saved) == 6


def test_whatever_the_detector_calls_the_item_it_is_the_product(tmp_path):
    path = str(tmp_path / "belt.mp4")
    write_clip(path, 4)
    res = analyse_units(path, detector=Belt(label="stack"), sample_fps=FPS)
    assert res.loads[0].crates >= 1


def test_nothing_crossing_is_zero_loads_not_an_invented_run(tmp_path):
    class Empty:
        def detect(self, frame):
            return []

    path = str(tmp_path / "empty.mp4")
    write_clip(path, 3)
    res = analyse_units(path, detector=Empty(), sample_fps=FPS)
    assert res.loads == [] and res.timeline == []


def test_a_vertical_belt_is_counted_across_a_horizontal_line():
    assert centre_line(320, 180, "vertical").a == (0.0, 90.0)
    assert centre_line(320, 180, "horizontal").a == (160.0, 0.0)
    with pytest.raises(ValueError):
        centre_line(320, 180, "diagonal")


def test_an_unreadable_file_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        analyse_units(str(tmp_path / "missing.mp4"), detector=Belt())
