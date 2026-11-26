"""Product types (ADR 0002, slice N1): what a counting point counts, per bay.

Pins what is refused as much as what is accepted. The Bakers Inn behaviour that must
not move is in test_bakers_inn_pinned.py.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from conftest import SERVICE, login, make_client

from ivaas.domain.product_type import CRATE, CounterStrategy, ProductType, ProductTypeError

PACKETS = {
    "name": "Snack packets",
    "unit_singular": "Packet",
    "unit_plural": "Packets",
    "counter": "line",
}


# --- the rules ---------------------------------------------------------------------------


def test_a_unit_is_named_in_singular_and_plural_and_agrees_with_its_number():
    p = ProductType("Snack packets", " Packet ", "PACKETS", CounterStrategy.LINE)
    assert (p.unit_singular, p.unit_plural) == ("packet", "packets")
    assert p.label(1) == "1 packet" and p.label(12) == "12 packets" and p.label(0) == "0 packets"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "x"},
        {"unit_singular": " "},
        {"unit_plural": ""},
        {"unit_plural": "p" * 25},
        {"max_units_per_crossing": 0},
        {"max_units_per_crossing": 41},
    ],
)
def test_a_product_type_that_would_mislead_is_refused(kwargs):
    base = {"name": "Packets", "unit_singular": "packet", "unit_plural": "packets"}
    with pytest.raises(ProductTypeError):
        ProductType(**{**base, **kwargs})


def test_the_default_counts_crates_in_stacks():
    assert (CRATE.unit_singular, CRATE.unit_plural, CRATE.counter) == (
        "crate",
        "crates",
        CounterStrategy.STACK,
    )


# --- over HTTP ---------------------------------------------------------------------------


def _bay(client) -> dict:
    return client.get("/api/v1/bays").json()[0]


def test_the_list_always_starts_with_the_builtin_crate_type(client):
    (only,) = client.get("/api/v1/product-types").json()
    assert only["name"] == "Crates" and only["builtin"] is True
    assert only["unit_plural"] == "crates" and only["counter"] == "stack"


def test_a_bay_with_no_product_type_counts_crates_and_says_it_was_never_assigned(client):
    bay = _bay(client)
    body = client.get(f"/api/v1/bays/{bay['id']}/product-type").json()
    assert body["product_type"]["builtin"] is True and body["assigned"] is False


def test_a_product_type_is_created_assigned_and_read_back(client):
    bay = _bay(client)
    made = client.post("/api/v1/product-types", json=PACKETS)
    assert made.status_code == 201, made.text
    pid = made.json()["id"]
    assert made.json()["unit_singular"] == "packet"  # stored lower case

    put = client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": pid})
    assert put.status_code == 200, put.text
    assert put.json()["assigned"] is True and put.json()["product_type"]["id"] == pid
    got = client.get(f"/api/v1/bays/{bay['id']}/product-type").json()
    assert got["product_type"]["unit_plural"] == "packets"

    back = client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": None})
    assert back.json()["assigned"] is False and back.json()["product_type"]["builtin"] is True


def test_assigning_the_builtin_stores_nothing(client):
    bay = _bay(client)
    r = client.put(
        f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": str(CRATE.id)}
    )
    assert r.status_code == 200 and r.json()["assigned"] is False


def test_the_builtin_cannot_be_edited_or_removed(client):
    assert client.put(f"/api/v1/product-types/{CRATE.id}", json=PACKETS).status_code == 409
    assert client.delete(f"/api/v1/product-types/{CRATE.id}").status_code == 409


def test_names_are_unique_whatever_the_case_and_the_builtin_name_is_taken(client):
    assert client.post("/api/v1/product-types", json=PACKETS).status_code == 201
    assert (
        client.post("/api/v1/product-types", json={**PACKETS, "name": "snack PACKETS"}).status_code
        == 409
    )
    assert (
        client.post("/api/v1/product-types", json={**PACKETS, "name": "crates"}).status_code == 409
    )


def test_a_type_still_in_use_cannot_be_removed(client):
    bay = _bay(client)
    pid = client.post("/api/v1/product-types", json=PACKETS).json()["id"]
    client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": pid})
    r = client.delete(f"/api/v1/product-types/{pid}")
    assert r.status_code == 409 and "1 bay" in r.text
    client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": None})
    assert client.delete(f"/api/v1/product-types/{pid}").status_code == 204


def test_an_unknown_product_type_is_a_404_and_an_invalid_one_a_422(client):
    bay = _bay(client)
    r = client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": str(uuid4())})
    assert r.status_code == 404
    assert (
        client.post("/api/v1/product-types", json={**PACKETS, "unit_plural": ""}).status_code == 422
    )
    assert (
        client.post(
            "/api/v1/product-types", json={**PACKETS, "max_units_per_crossing": 41}
        ).status_code
        == 422
    )


def test_changes_are_audited_with_who_made_them(client):
    bay = _bay(client)
    pid = client.post("/api/v1/product-types", json=PACKETS).json()["id"]
    client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": pid})
    actions = {e["action"] for e in client.get("/api/v1/audit").json()}
    assert {"product_type_saved", "bay_product_type_set"} <= actions


def test_only_site_managers_change_product_types():
    with make_client() as anon:
        anon.headers.update(login(anon, "operator"))
        assert anon.get("/api/v1/product-types").status_code == 200
        assert anon.post("/api/v1/product-types", json=PACKETS).status_code == 403
        bay = anon.get("/api/v1/bays").json()[0]
        r = anon.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": None})
        assert r.status_code == 403


# --- the ingest field --------------------------------------------------------------------


def _count(client, **extra) -> int:
    bay = _bay(client)
    cam = next(
        c
        for c in client.get(f"/api/v1/bays/{bay['id']}/cameras").json()
        if c["role"] == "chokepoint"
    )
    s = client.post("/api/v1/sessions", json={"bay_id": bay["id"], "direction": "loading"}).json()
    r = client.post(
        "/api/v1/ingest/crossings",
        headers=SERVICE,
        json={
            "bay_id": bay["id"],
            "camera_id": cam["id"],
            "track_id": 1,
            "direction": "loading",
            "confidence": 0.9,
            "crossed_at": datetime.now(UTC).isoformat(),
            **extra,
        },
    )
    assert r.status_code == 200, r.text
    return client.post(f"/api/v1/sessions/{s['id']}/close").json()["ai_count"]


def test_units_counts_the_same_as_the_crates_it_replaces(client):
    assert _count(client, units=9) == 9


def test_the_old_crates_field_still_counts(client):
    assert _count(client, crates=9) == 9


def test_both_fields_agreeing_count_once_and_disagreeing_is_refused(client):
    assert _count(client, units=9, crates=9) == 9
    bay = _bay(client)
    cam = client.get(f"/api/v1/bays/{bay['id']}/cameras").json()[0]
    r = client.post(
        "/api/v1/ingest/crossings",
        headers=SERVICE,
        json={
            "bay_id": bay["id"],
            "camera_id": cam["id"],
            "track_id": 2,
            "direction": "loading",
            "confidence": 0.9,
            "crossed_at": datetime.now(UTC).isoformat(),
            "units": 5,
            "crates": 6,
        },
    )
    assert r.status_code == 422 and "disagree" in r.text


def test_no_count_field_at_all_is_one_unit(client):
    assert _count(client) == 1


# --- unit labels (ADR 0002) ----------------------------------------------------------------


def _assign_packets(client) -> dict:
    bay = _bay(client)
    pid = client.post("/api/v1/product-types", json=PACKETS).json()["id"]
    client.put(f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": pid})
    return bay


def test_a_bay_says_what_it_counts_and_defaults_to_crates(client):
    bay = _bay(client)
    assert (bay["product_type"], bay["unit_singular"], bay["unit_plural"]) == (
        "Crates",
        "crate",
        "crates",
    )
    _assign_packets(client)
    again = _bay(client)
    assert (again["product_type"], again["unit_plural"]) == ("Snack packets", "packets")


def test_the_overview_names_its_unit(client):
    default = client.get("/api/v1/analytics/overview?days=7").json()
    assert (default["unit_plural"], default["mixed_units"]) == ("crates", False)
    bay = _assign_packets(client)
    body = client.get(f"/api/v1/analytics/overview?days=7&bay_id={bay['id']}").json()
    assert (body["unit_singular"], body["unit_plural"], body["mixed_units"]) == (
        "packet",
        "packets",
        False,
    )


def test_insights_speak_in_the_bays_unit_and_in_crates_by_default(client):
    def insight_text(body) -> str:
        return " ".join(i["title"] + " " + i["detail"] for i in body["insights"])

    assert "Crates passing an offline camera are not counted" in insight_text(
        client.get("/api/v1/analytics/overview?days=7").json()
    )
    bay = _assign_packets(client)
    text = insight_text(client.get(f"/api/v1/analytics/overview?days=7&bay_id={bay['id']}").json())
    assert "Packets passing an offline camera are not counted" in text
    assert "crate" not in text.lower()


def test_bays_on_different_products_are_never_added_up_as_one_unit(client):
    first = _bay(client)
    site = client.get("/api/v1/sites").json()[0]
    second = client.post(f"/api/v1/sites/{site['id']}/bays", json={"name": "Belt 2"}).json()
    pid = client.post("/api/v1/product-types", json=PACKETS).json()["id"]
    client.put(f"/api/v1/bays/{second['id']}/product-type", json={"product_type_id": pid})
    mixed = client.get("/api/v1/analytics/overview?days=7").json()
    assert mixed["mixed_units"] is True
    assert (mixed["unit_singular"], mixed["unit_plural"]) == ("unit", "units")
    # scoped to either bay, it is one unit again
    one = client.get(f"/api/v1/analytics/overview?days=7&bay_id={first['id']}").json()
    assert (one["unit_plural"], one["mixed_units"]) == ("crates", False)
