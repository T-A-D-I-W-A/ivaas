"""A bay's product type reaches the node that counts it (ADR 0002, slice N2).

The type is stamped into the node's stored configuration, so the config version moves,
the node restarts onto it, and Bakers Inn (no type) is left exactly as it was.
"""

from __future__ import annotations

import json

from conftest import login, make_client

from ivaas.domain.product_type import CRATE, CounterStrategy, ProductType, stamped_config

BASE = {
    "model": {"path": "/models/stacks-v2.onnx", "arch": "rtdetr"},
    "count": "stack",
    "cameras": [{"key": "cc2"}],
}
BELT = ProductType("Snack packets", "packet", "packets", CounterStrategy.LINE)
SETTLE = ProductType("Cartons", "carton", "cartons", CounterStrategy.SETTLE)


# --- the pure rule -----------------------------------------------------------------------


def test_a_type_sets_the_counter_and_records_what_it_is():
    out = stamped_config(BASE, BELT)
    assert out["count"] == "line"
    assert out["product_type"] == {
        "id": str(BELT.id),
        "name": "Snack packets",
        "unit_singular": "packet",
        "unit_plural": "packets",
    }
    assert out["cameras"] == BASE["cameras"] and out["model"] == BASE["model"]
    assert "product_type" not in BASE  # the input is not changed


def test_a_node_with_no_type_is_returned_byte_for_byte():
    assert stamped_config(BASE, None) == BASE
    legacy = {**BASE, "count": "crate"}  # Bakers Inn's per-crate mode is not "corrected"
    assert stamped_config(legacy, None) == legacy


def test_removing_a_type_puts_a_stamped_node_back_on_stacks_and_only_that_node():
    stamped = stamped_config(BASE, BELT)
    back = stamped_config(stamped, None)
    assert back["count"] == "stack" and "product_type" not in back


def test_a_type_that_names_a_detector_replaces_the_nodes_and_keeps_its_architecture():
    typed = ProductType("Packets", "packet", "packets", CounterStrategy.LINE, "m-123")
    out = stamped_config({**BASE, "model": {"path": "/x.onnx", "arch": "yolo"}}, typed)
    assert out["model"] == {"version_id": "m-123", "arch": "yolo"}


def test_stamping_twice_changes_nothing():
    once = stamped_config(BASE, BELT)
    assert stamped_config(once, BELT) == once


# --- over HTTP ---------------------------------------------------------------------------

PACKETS = {
    "name": "Snack packets",
    "unit_singular": "packet",
    "unit_plural": "packets",
    "counter": "line",
}
META = '{"labels": ["stack"], "input_width": 640, "input_height": 640}'


def _node(c, admin):
    """An enrolled node, bound to the demo bay and configured to count its chokepoint."""
    bay = c.get("/api/v1/bays", headers=admin).json()[0]
    tok = c.post(
        f"/api/v1/sites/{bay['site_id']}/enrollment-tokens",
        json={"name": "Edge 1", "bay_id": bay["id"]},
        headers=admin,
    ).json()["token"]
    enrolled = c.post("/api/v1/edge/enroll", json={"token": tok, "hostname": "edge-01"}).json()
    cams = c.get(f"/api/v1/bays/{bay['id']}/cameras", headers=admin).json()
    choke = next(x for x in cams if x["role"] == "chokepoint")
    body = {
        "model": {"path": "/models/stacks-v2.onnx"},
        "cameras": [{"api_camera_id": choke["id"], "line": [[960, 0], [960, 1080]]}],
    }
    return bay, enrolled, body, {"X-IVaaS-Node": enrolled["credential"]}


def _put(c, admin, enrolled, body):
    r = c.put(f"/api/v1/edge/nodes/{enrolled['node_id']}/config", json=body, headers=admin)
    assert r.status_code == 200, r.text
    return r.json()


def _assign(c, admin, bay, pid):
    r = c.put(
        f"/api/v1/bays/{bay['id']}/product-type", json={"product_type_id": pid}, headers=admin
    )
    assert r.status_code == 200, r.text


def test_a_bay_with_no_type_leaves_its_node_as_configured():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        cfg = _put(c, admin, enrolled, body)["config"]
        assert cfg["count"] == "stack" and "product_type" not in cfg
        served = c.get("/api/v1/edge/config", headers=node).json()
        assert served["count"] == "stack" and "product_type" not in served


def test_assigning_a_type_moves_the_nodes_config_version_and_what_it_is_served():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        before = _put(c, admin, enrolled, body)["config_version"]
        pid = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()["id"]

        _assign(c, admin, bay, pid)

        served = c.get("/api/v1/edge/config", headers=node).json()
        assert served["count"] == "line"
        assert served["product_type"]["unit_plural"] == "packets"
        assert served["config_version"] != before
        # the node learns of it by its next heartbeat, as for any other change
        beat = c.post("/api/v1/edge/heartbeat", json={"config_version": before}, headers=node)
        assert beat.json()["config_version"] == served["config_version"]
        # and the change is on the record
        changes = [
            e
            for e in c.get("/api/v1/audit", headers=admin).json()
            if e["action"] == "node_config_changed"
        ]
        assert any("product type" in json.dumps(e) for e in changes)


def test_saving_the_nodes_config_again_does_not_undo_the_type():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        _put(c, admin, enrolled, body)
        pid = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()["id"]
        _assign(c, admin, bay, pid)
        version = c.get("/api/v1/edge/config", headers=node).json()["config_version"]

        again = _put(c, admin, enrolled, body)  # the operator saves the same form again
        assert again["config"]["count"] == "line" and again["config_version"] == version


def test_returning_the_bay_to_the_default_puts_the_node_back_on_stacks():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        original = _put(c, admin, enrolled, body)["config_version"]
        pid = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()["id"]
        _assign(c, admin, bay, pid)
        _assign(c, admin, bay, None)
        served = c.get("/api/v1/edge/config", headers=node).json()
        assert served["count"] == "stack" and "product_type" not in served
        assert served["config_version"] == original  # exactly the config it started with


def test_editing_a_type_reaches_the_nodes_that_count_with_it():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        _put(c, admin, enrolled, body)
        pid = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()["id"]
        _assign(c, admin, bay, pid)
        edited = {**PACKETS, "counter": "settle", "unit_plural": "packs"}
        assert c.put(f"/api/v1/product-types/{pid}", json=edited, headers=admin).status_code == 200
        served = c.get("/api/v1/edge/config", headers=node).json()
        assert served["count"] == "settle" and served["product_type"]["unit_plural"] == "packs"


def test_a_node_never_configured_is_not_given_a_config_by_a_type():
    with make_client() as c:
        admin = login(c, "admin")
        bay, _enrolled, _body, node = _node(c, admin)
        pid = c.post("/api/v1/product-types", json=PACKETS, headers=admin).json()["id"]
        _assign(c, admin, bay, pid)
        assert c.get("/api/v1/edge/config", headers=node).json()["configured"] is False


def test_a_detector_named_by_a_type_must_be_registered_and_then_reaches_the_node():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        _put(c, admin, enrolled, body)

        bad = c.post("/api/v1/product-types", json={**PACKETS, "model_ref": "nope"}, headers=admin)
        assert bad.status_code == 422 and "not registered" in bad.text

        model = c.post(
            "/api/v1/models",
            data={"name": "snacks", "version": "v1", "meta": META},
            files={"file": ("m.onnx", b"\x08\x07fake-onnx")},
            headers=admin,
        )
        assert model.status_code == 201, model.text
        mid = model.json()["id"]
        pid = c.post(
            "/api/v1/product-types", json={**PACKETS, "model_ref": mid}, headers=admin
        ).json()["id"]
        _assign(c, admin, bay, pid)
        served = c.get("/api/v1/edge/config", headers=node).json()
        assert served["model"]["version_id"] == mid and served["model"]["name"] == "snacks"


def test_the_default_type_is_never_stamped():
    with make_client() as c:
        admin = login(c, "admin")
        bay, enrolled, body, node = _node(c, admin)
        original = _put(c, admin, enrolled, body)["config_version"]
        _assign(c, admin, bay, str(CRATE.id))
        assert c.get("/api/v1/edge/config", headers=node).json()["config_version"] == original
