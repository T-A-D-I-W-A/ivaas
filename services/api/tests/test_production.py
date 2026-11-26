"""Production runs (ADR 0002, N3): counting what a line makes.

A run is a session on a line that has a product. These pin what makes it a production
record rather than a truck load: it adds and never subtracts, it carries the product it
counted as it was when it opened, it stays out of the crate figures, and what was not
measured says so instead of reading zero.
"""

from __future__ import annotations

from datetime import UTC, datetime

from conftest import SERVICE, login, make_client

PACKETS = {
    "name": "Snack packets",
    "unit_singular": "packet",
    "unit_plural": "packets",
    "counter": "line",
}


def _chokepoint(client, bay) -> dict:
    cams = client.get(f"/api/v1/bays/{bay['id']}/cameras").json()
    return next(c for c in cams if c["role"] == "chokepoint")


def _line(client, product=PACKETS) -> tuple[dict, dict, dict]:
    """The demo bay, given a product: a counting line. Returns (bay, camera, product)."""
    bay = client.get("/api/v1/bays").json()[0]
    cam = next(
        c
        for c in client.get(f"/api/v1/bays/{bay['id']}/cameras").json()
        if c["role"] == "chokepoint"
    )
    made = client.post("/api/v1/product-types", json=product).json()
    r = client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": made["id"]})
    assert r.status_code == 200, r.text
    return bay, cam, made


def _cross(client, bay, cam, units=1, direction="loading", **extra):
    return client.post(
        "/api/v1/ingest/crossings",
        headers=SERVICE,
        json={
            "bay_id": bay["id"],
            "camera_id": cam["id"],
            "track_id": extra.pop("track_id", 1),
            "direction": direction,
            "confidence": 0.9,
            "crossed_at": datetime.now(UTC).isoformat(),
            "units": units,
            **extra,
        },
    )


def _runs(client, **q) -> list[dict]:
    return client.get("/api/v1/production/runs", params=q).json()


# --- opening a run -------------------------------------------------------------------


def test_a_line_must_say_what_it_counts_before_a_run_opens(client):
    bay = client.get("/api/v1/bays").json()[0]
    r = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]})
    assert r.status_code == 409 and "no product" in r.json()["detail"]


def test_a_run_carries_its_name_its_plan_and_the_product_it_counts(client):
    bay, _, _ = _line(client)
    r = client.post(
        "/api/v1/production/runs",
        json={"bay_id": bay["id"], "label": "  Batch 4412   shift A ", "planned_units": 5000},
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["run_label"] == "Batch 4412 shift A"
    assert (run["product_name"], run["unit_plural"]) == ("Snack packets", "packets")
    assert run["planned_units"] == 5000 and run["status"] == "open" and run["ai_count"] == 0


def test_only_one_run_is_open_on_a_line(client):
    bay, _, _ = _line(client)
    assert client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).status_code == 201
    again = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]})
    assert again.status_code == 409 and "already open" in again.json()["detail"]


def test_a_plan_of_nothing_is_refused(client):
    bay, _, _ = _line(client)
    r = client.post("/api/v1/production/runs", json={"bay_id": bay["id"], "planned_units": 0})
    assert r.status_code == 422


def test_a_run_cannot_be_opened_as_a_truck_load(client):
    bay, _, _ = _line(client)
    r = client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "produced"})
    assert r.status_code == 422


def test_a_viewer_cannot_open_or_rename_a_run(client):
    bay, _, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    viewer = login(client, "viewer")
    assert (
        client.post(
            "/api/v1/production/runs", json={"bay_id": bay["id"]}, headers=viewer
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/production/runs/{run['id']}", json={"label": "x"}, headers=viewer
        ).status_code
        == 403
    )
    assert client.get("/api/v1/production/lines", headers=viewer).status_code == 200


# --- counting ------------------------------------------------------------------------


def test_units_add_up_and_nothing_counts_backwards(client):
    """A truck load subtracts a crate carried back across the line. A production line has no
    back: whatever direction a node names, a crossing is output."""
    bay, cam, _ = _line(client)
    client.post("/api/v1/production/runs", json={"bay_id": bay["id"]})
    _cross(client, bay, cam, units=12, track_id=1)
    _cross(client, bay, cam, units=3, direction="offloading", track_id=2)
    (run,) = _runs(client)
    assert run["ai_count"] == 15


def test_a_line_opens_its_own_run_when_the_first_unit_arrives(client):
    bay, cam, _ = _line(client)
    assert _cross(client, bay, cam, units=7).status_code == 200
    (run,) = _runs(client)
    assert run["status"] == "open" and run["ai_count"] == 7
    assert run["run_label"] is None  # nobody named it; it is not given a made-up name
    assert run["product_name"] == "Snack packets"


def test_a_bay_with_no_product_still_makes_truck_loads(client):
    bay = client.get("/api/v1/bays").json()[0]
    cam = next(
        c
        for c in client.get(f"/api/v1/bays/{bay['id']}/cameras").json()
        if c["role"] == "chokepoint"
    )
    _cross(client, bay, cam, units=5)
    assert _runs(client) == []
    (s,) = client.get("/api/v1/sessions").json()
    assert s["direction"] == "loading" and s["run_label"] is None


def test_a_run_keeps_the_product_it_counted_when_the_line_moves_on(client):
    bay, cam, first = _line(client)
    client.post("/api/v1/production/runs", json={"bay_id": bay["id"], "label": "Morning"})
    _cross(client, bay, cam, units=4)
    (run,) = _runs(client)
    client.post(f"/api/v1/sessions/{run['id']}/close")
    cartons = client.post(
        "/api/v1/product-types",
        json={"name": "Cartons", "unit_singular": "carton", "unit_plural": "cartons"},
    ).json()
    client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": cartons["id"]})
    (old,) = _runs(client)
    assert (old["product_name"], old["unit_plural"]) == ("Snack packets", "packets")


# --- reconciling a run ---------------------------------------------------------------


def test_a_run_is_closed_reconciled_and_signed_off_like_any_session(client):
    bay, cam, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    for track in range(5):  # one crossing carries at most 40
        _cross(client, bay, cam, units=20, track_id=track)
    assert client.post(f"/api/v1/sessions/{run['id']}/close").status_code == 200
    done = client.post(f"/api/v1/sessions/{run['id']}/reconcile", json={"manual_count": 120})
    assert done.json()["status"] == "disputed"
    approved = client.post(
        f"/api/v1/sessions/{run['id']}/approve", json={"reason": "sheet_error", "note": "recount"}
    ).json()
    assert approved["status"] == "approved"
    assert approved["ai_count"] == 100 and approved["manual_count"] == 120  # untouched
    (after,) = _runs(client)
    assert after["accuracy"] is not None and after["variance"] == -20


def test_the_audit_log_names_a_run_by_its_label_not_a_plate(client):
    bay, _, _ = _line(client)
    run = client.post(
        "/api/v1/production/runs", json={"bay_id": bay["id"], "label": "Batch 9"}
    ).json()
    client.post(f"/api/v1/sessions/{run['id']}/close")
    rows = client.get("/api/v1/audit").json()
    targets = {r["subject"] for r in rows if r["action"] in ("session_opened", "session_closed")}
    assert "Batch 9" in targets and "no plate" not in targets


def test_renaming_a_run_leaves_its_count_alone_and_is_audited(client):
    bay, cam, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    _cross(client, bay, cam, units=9)
    r = client.patch(
        f"/api/v1/production/runs/{run['id']}", json={"label": "Order 77", "planned_units": 900}
    ).json()
    assert (r["run_label"], r["planned_units"], r["ai_count"]) == ("Order 77", 900, 9)
    assert any(a["action"] == "run_updated" for a in client.get("/api/v1/audit").json())


# --- what is not measured says so ----------------------------------------------------


def test_no_plan_means_no_progress_and_a_short_run_has_no_rate(client):
    bay, cam, _ = _line(client)
    client.post("/api/v1/production/runs", json={"bay_id": bay["id"]})
    _cross(client, bay, cam, units=30)
    (run,) = _runs(client)
    assert run["progress"] is None and run["rate_per_min"] is None
    client.patch(f"/api/v1/production/runs/{run['id']}", json={"planned_units": 60})
    assert _runs(client)[0]["progress"] == 0.5


def test_a_line_with_no_run_today_has_no_output_figure_rather_than_zero(client):
    _line(client)
    (line,) = client.get("/api/v1/production/lines").json()
    assert line["units_today"] is None and line["open_run"] is None and line["runs_today"] == 0
    assert line["product_name"] == "Snack packets" and line["counter"] == "line"


def test_the_overview_of_lines_reports_what_each_is_doing(client):
    bay, cam, _ = _line(client)
    client.post("/api/v1/production/runs", json={"bay_id": bay["id"], "label": "A"})
    _cross(client, bay, cam, units=25)
    (line,) = client.get("/api/v1/production/lines").json()
    assert line["units_today"] == 25 and line["open_run"]["ai_count"] == 25
    assert line["cameras_total"] >= 1


def test_the_summary_has_no_accuracy_until_a_run_has_a_reference_count(client):
    bay, cam, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    _cross(client, bay, cam, units=40)
    client.post(f"/api/v1/sessions/{run['id']}/close")
    s = client.get("/api/v1/production/summary").json()
    (p,) = s["products"]
    assert p["units"] == 40 and p["runs"] == 1
    assert p["mean_accuracy"] is None and p["verified_runs"] == 0
    assert p["awaiting_reference"] == 1
    client.post(f"/api/v1/sessions/{run['id']}/reconcile", json={"manual_count": 40})
    (p,) = client.get("/api/v1/production/summary").json()["products"]
    assert p["mean_accuracy"] == 1.0 and p["verified_runs"] == 1 and p["awaiting_reference"] == 0


# --- NFL's output never lands in the crate figures -----------------------------------


def test_production_is_not_crates_out_or_crates_back(client):
    bay, cam, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    _cross(client, bay, cam, units=40)
    client.post(f"/api/v1/sessions/{run['id']}/close")
    client.post(f"/api/v1/sessions/{run['id']}/reconcile", json={"manual_count": 40})
    assert client.get("/api/v1/summary").json()["crates_today"] == 0
    balances = client.get("/api/v1/balances?days=7&by=truck").json()
    assert all(b["dispatched"] == 0 and b["returned"] == 0 for b in balances)


# --- tenants -------------------------------------------------------------------------


def test_one_tenant_never_sees_anothers_runs():
    with make_client() as c:
        admin = login(c, "admin")
        bay = c.get("/api/v1/bays", headers=admin).json()[0]
        made = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()
        c.put(
            f"/api/v1/bays/{bay['id']}/product-type",
            json={"product_type_id": made["id"]},
            headers=admin,
        )
        c.post("/api/v1/production/runs", json={"bay_id": bay["id"]}, headers=admin)
        assert len(c.get("/api/v1/production/runs", headers=admin).json()) == 1


# --- what is said about a run, beyond the portal --------------------------------------


def test_a_runs_event_carries_its_name_and_unit_so_it_is_not_worded_as_a_truck(client):
    from ivaas.application.sessions import session_payload
    from ivaas.domain.models import LoadingSession, SessionDirection

    run = LoadingSession(
        bay_id=__import__("uuid").uuid4(),
        direction=SessionDirection.PRODUCED,
        opened_at=datetime.now(UTC),
        run_label="Batch 9",
        planned_units=100,
        product_name="Snack packets",
        unit_singular="packet",
        unit_plural="packets",
    )
    p = session_payload(run)
    assert (p["run_label"], p["unit_plural"], p["direction"]) == ("Batch 9", "packets", "produced")
    truck = LoadingSession(
        bay_id=run.bay_id, direction=SessionDirection.LOADING, opened_at=datetime.now(UTC)
    )
    assert "run_label" not in session_payload(truck)  # a truck load's event is unchanged


def test_the_overview_judges_runs_by_run_rules_not_truck_rules(client):
    """A run never has a plate, so 'loads without a number plate' would be a false alarm
    on every run. It is told in its own words, in its own unit."""
    bay, cam, _ = _line(client)
    run = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    _cross(client, bay, cam, units=30)
    client.post(f"/api/v1/sessions/{run['id']}/close")
    client.post(f"/api/v1/sessions/{run['id']}/reconcile", json={"manual_count": 40})
    second = client.post("/api/v1/production/runs", json={"bay_id": bay["id"]}).json()
    client.post(f"/api/v1/sessions/{second['id']}/close")

    insights = client.get("/api/v1/analytics/overview?days=7").json()["insights"]
    keys = {i["key"] for i in insights}
    assert {"runs_disputed", "runs_awaiting_reference", "runs_accuracy_below_target"} <= keys
    assert not keys & {"missing_plates", "disputed", "awaiting_verification"}
    said = " ".join(f"{i['title']} {i['detail']}" for i in insights)
    for truck_word in ("plate", "truck", "load", "crate", "manual count", " bay"):
        assert truck_word not in said.lower(), truck_word
    assert "-10 packets" in said and "line" in said


def test_a_truck_loads_insights_are_untouched_by_runs_existing_elsewhere(client):
    bay = client.get("/api/v1/bays").json()[0]
    client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"})
    sid = client.get("/api/v1/sessions").json()[0]["id"]
    client.post(f"/api/v1/sessions/{sid}/close")
    keys = {i["key"] for i in client.get("/api/v1/analytics/overview?days=7").json()["insights"]}
    assert {"missing_plates", "awaiting_verification"} <= keys
