"""Uploaded video of a production line (ADR 0002): counted as the line's product, with
the detector chosen at upload, and a crate bay reading exactly as it always has."""

from __future__ import annotations

import time

import pytest
from conftest import login, make_client
from test_production import _line

from ivaas.adapters.analysis_runner import PipelineVideoAnalyser
from ivaas.domain.analysis import AnalysisJob, DetectedLoad, TimelineEvent


class UnitsAnalyser:
    seen: AnalysisJob | None = None

    async def analyse(self, job, local_path, save_frame, on_progress):
        type(self).seen = job
        return (
            [DetectedLoad(2.0, 30.0, 12, 12, 0, None)],
            [TimelineEvent(30.0, "run_ended", "12 packets counted")],
            45.0,
        )


def _wait(c, job):
    for _ in range(50):
        job = c.get(f"/api/v1/analysis/{job['id']}").json()
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.2)
    return job


def _as_line(c):
    """An admin gives the bay a product; an operator then uploads footage of it."""
    c.headers.update(login(c, "admin"))
    bay, _, _ = _line(c)
    c.headers.update(login(c, "operator"))
    return bay


def _upload(c, bay, **q):
    params = "&".join(f"{k}={v}" for k, v in {"bay_id": bay["id"], **q}.items())
    return c.post(
        f"/api/v1/analysis?{params}", files={"file": ("belt.mp4", b"\x00" * 100, "video/mp4")}
    )


def test_a_line_with_a_product_is_analysed_as_that_product(tmp_path):
    with make_client(objects="local", objects_dir=str(tmp_path)) as c:
        c.app.state.container.analyser = UnitsAnalyser()
        bay = _as_line(c)
        r = _upload(c, bay, flow="vertical")
        assert r.status_code == 202, r.text
        job = _wait(c, r.json())
        assert job["status"] == "done"
        assert job["total_crates"] == 12  # the field predates products; the unit says what
        assert (job["product_name"], job["unit_plural"]) == ("Snack packets", "packets")
        assert job["flow"] == "vertical"
        assert UnitsAnalyser.seen.options["product"]["counter"] == "line"


def test_a_crate_bay_reads_exactly_as_it_did(tmp_path):
    with make_client(objects="local", objects_dir=str(tmp_path)) as c:
        c.app.state.container.analyser = UnitsAnalyser()
        c.headers.update(login(c, "operator"))
        bay = c.get("/api/v1/bays").json()[0]
        job = _wait(c, _upload(c, bay).json())
        assert (job["product_name"], job["unit_plural"]) == (None, "crates")
        assert UnitsAnalyser.seen.options == {}


def test_a_real_clip_is_counted_through_the_analyser(tmp_path):
    """The analyser as the worker runs it, on an actual video file, with a scripted
    detector standing in for the model: packets crossing a belt come out as packets."""
    import asyncio

    import cv2
    import numpy as np
    from ivaas_pipeline.types import Box, Detection

    fps, w, h = 10, 320, 180
    path = str(tmp_path / "belt.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for _ in range(fps * 8):
        out.write(np.zeros((h, w, 3), np.uint8))
    out.release()

    class Belt:
        i = -1

        def detect(self, frame):
            self.i += 1
            t = self.i / fps
            return [
                Detection(Box(x, 70, x + 30, 100), "snack", 0.9)
                for k in range(4)
                if 0 <= (x := (t - k * 2.0) * 80.0) <= w - 30
            ]

    analyser = PipelineVideoAnalyser(Belt, None, unit_sample_fps=fps)
    job = AnalysisJob.__new__(AnalysisJob)
    job.options = {
        "product": {"name": "Snack packets", "unit_singular": "packet", "unit_plural": "packets"},
        "flow": "horizontal",
    }
    frames = []

    async def save_frame(name, jpeg):
        frames.append(name)
        return f"frames/{name}"

    async def progress(p):
        pass

    loads, timeline, duration = asyncio.run(analyser.analyse(job, path, save_frame, progress))
    assert loads[0].crates == 4 and duration == pytest.approx(8.0)
    assert [e.kind for e in timeline].count("unit_counted") == 4
    assert timeline[-1].detail == "4 packets counted" and len(frames) == 4
