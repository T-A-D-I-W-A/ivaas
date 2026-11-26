"""Bakers Inn reads as it does today (ADR 0002, slice N0).

NFL arrives as a product type, and that refactor renames things the Bakers Inn
portal, edge nodes and reports depend on. These tests fail if a rename changes what a
tenant that never chose a product type sees, or what an edge node already in the field
posts and reads back. They are written against the code *before* the refactor and must
pass unchanged after it.

If one of these has to change, that is a deliberate break for Bakers Inn: say so in the
commit, and tell the customer.
"""

from __future__ import annotations

import io
from datetime import UTC, date, datetime

from conftest import SERVICE
from openpyxl import load_workbook

from ivaas.adapters.tally_template import tally_template


def _bay_and_camera(client) -> tuple[dict, dict]:
    bay = client.get("/api/v1/bays").json()[0]
    cams = client.get(f"/api/v1/bays/{bay['id']}/cameras").json()
    return bay, next(c for c in cams if c["role"] == "chokepoint")


def _cross(client, bay, cam, **extra) -> object:
    return client.post(
        "/api/v1/ingest/crossings",
        headers=SERVICE,
        json={
            "bay_id": bay["id"],
            "camera_id": cam["id"],
            "track_id": extra.pop("track_id", 1),
            "direction": "loading",
            "confidence": 0.9,
            "crossed_at": datetime.now(UTC).isoformat(),
            **extra,
        },
    )


def test_an_edge_node_posting_crates_is_counted_in_crates(client):
    """The shape every edge node in the field posts today: `crates`, 1 to 40 a crossing."""
    bay, cam = _bay_and_camera(client)
    s = client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"}).json()
    assert _cross(client, bay, cam, track_id=1, crates=14).status_code == 200
    assert _cross(client, bay, cam, track_id=2).status_code == 200  # no field: one crate
    closed = client.post(f"/api/v1/sessions/{s['id']}/close").json()
    assert closed["ai_count"] == 15


def test_a_crossing_of_more_than_forty_crates_is_still_refused(client):
    bay, cam = _bay_and_camera(client)
    client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"})
    assert _cross(client, bay, cam, crates=41).status_code == 422
    assert _cross(client, bay, cam, crates=0).status_code == 422


def test_the_summary_and_overview_still_name_crates(client):
    bay, cam = _bay_and_camera(client)
    s = client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"}).json()
    _cross(client, bay, cam, crates=7)
    client.post(f"/api/v1/sessions/{s['id']}/close")

    summary = client.get("/api/v1/summary").json()
    assert summary["crates_today"] == 7

    overview = client.get("/api/v1/analytics/overview?days=7").json()
    assert "crates" in overview and "crates" in overview["daily"][-1]
    assert overview["daily"][-1]["crates"] == 7


def test_a_session_reports_its_count_as_ai_count_and_variance(client):
    bay, cam = _bay_and_camera(client)
    s = client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"}).json()
    _cross(client, bay, cam, crates=10)
    client.post(f"/api/v1/sessions/{s['id']}/close")
    done = client.post(
        f"/api/v1/sessions/{s['id']}/reconcile", json={"manual_count": 12}
    ).json()
    assert done["ai_count"] == 10 and done["manual_count"] == 12 and done["variance"] == -2


def test_the_tally_sheet_is_still_the_bakers_inn_crate_tally_sheet():
    wb = load_workbook(
        io.BytesIO(
            tally_template("Bakers Inn", ["Bay 1"], target=0.95, made=date(2026, 11, 26))
        )
    )
    text = {
        str(c.value)
        for ws in wb.worksheets
        for row in ws.iter_rows()
        for c in row
        if isinstance(c.value, str)
    }
    for label in (
        "Bakers Inn crate tally sheet: instructions",
        "CRATE TALLY SHEET",
        "Damaged crates",
        "TOTAL CRATES FOR THE TRUCK (all pages)",
    ):
        assert label in text, label
    assert wb["Entry - Stacks"]["C1"].value == "crates"
