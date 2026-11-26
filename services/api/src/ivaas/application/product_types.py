"""Putting a bay's product type into the configuration of the nodes that count it
(ADR 0002).

A node runs the configuration stored for it, so the type is written into that stored
configuration (`stamped_config`) at the moment it changes, and the node sees a new
configuration version and restarts onto it, as it does for any other change.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ivaas.domain.edge import EdgeNode
from ivaas.domain.product_type import CRATE, ProductType, stamped_config


async def bay_of(c: Any, node: EdgeNode) -> UUID | None:
    """The one bay a node counts: the bay it was enrolled for, else its cameras' bay."""
    if node.bay_id:
        return node.bay_id
    for entry in [*node.config.get("cameras", []), *node.config.get("lpr_cameras", [])]:
        cam = await c.cameras.get(UUID(entry["api_camera_id"]))
        if cam is not None:
            return cam.bay_id
    return None


async def product_of(c: Any, bay_id: UUID | None) -> ProductType | None:
    """The type the bay was given, or None for a bay still counting crates."""
    if bay_id is None:
        return None
    pid = await c.product_types.assigned(bay_id)
    return await c.product_types.get(pid) if pid else None


async def stamp_for(c: Any, node: EdgeNode, config: dict) -> dict:
    """`config` as it should be stored for `node`, given what its bay counts."""
    return stamped_config(config, await product_of(c, await bay_of(c, node)))


async def restamp_bay(c: Any, bay_id: UUID) -> list[tuple[EdgeNode, str]]:
    """Bring every node counting this bay onto its product type. Returns each node
    whose configuration changed, with the version it had before; a node already
    configured as the type says is left alone, and so is one never configured."""
    changed: list[tuple[EdgeNode, str]] = []
    for node in await c.edge.list_nodes():
        if not node.config or await bay_of(c, node) != bay_id:
            continue
        before = node.config_version
        if node.set_config(await stamp_for(c, node, node.config)):
            await c.edge.save_node(node)
            changed.append((node, before))
    return changed


async def unit_for_bays(store: Any, bay_ids: list[UUID]) -> tuple[str, str, bool]:
    """The unit a set of bays counts in: (singular, plural, mixed).

    Bays on one product type share its unit. Bays on different ones do not: adding
    packets to crates would make a figure that means nothing, so the answer is the
    neutral "unit"/"units" with `mixed` set, and a screen can say so instead of
    pretending the total is one thing."""
    kinds: dict[UUID, ProductType] = {}
    for bay_id in bay_ids:
        pid = await store.assigned(bay_id) if store is not None else None
        product = (await store.get(pid) if pid else None) or CRATE
        kinds[product.id] = product
    if len(kinds) > 1:
        return "unit", "units", True
    only = next(iter(kinds.values()), CRATE)
    return only.unit_singular, only.unit_plural, False
