"""Product types over HTTP (ADR 0002): what a counting point counts, and which type
each bay uses.

A bay with no type counts crates. The list therefore always starts with that built-in
type, marked `builtin`, which cannot be edited or removed. Every change is audited at
the route after it has succeeded.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from ivaas.adapters.http.auth import current_principal, require
from ivaas.adapters.http.scope import require_bay
from ivaas.application.product_types import restamp_bay
from ivaas.domain.audit import AuditAction
from ivaas.domain.product_type import (
    CRATE,
    MAX_UNITS_PER_CROSSING,
    CounterStrategy,
    ProductType,
    ProductTypeError,
)
from ivaas.domain.rbac import Permission as P
from ivaas.ports.auth import Principal

Audit = Callable[..., Awaitable[None]]


class ProductTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    unit_singular: str = Field(min_length=1, max_length=24)
    unit_plural: str = Field(min_length=1, max_length=24)
    counter: CounterStrategy = CounterStrategy.LINE
    model_ref: str | None = Field(default=None, max_length=200)
    max_units_per_crossing: int = Field(default=MAX_UNITS_PER_CROSSING, ge=1)


class ProductTypeOut(BaseModel):
    id: UUID
    name: str
    unit_singular: str
    unit_plural: str
    counter: CounterStrategy
    model_ref: str | None
    max_units_per_crossing: int
    builtin: bool

    @classmethod
    def of(cls, p: ProductType) -> ProductTypeOut:
        return cls(
            id=p.id,
            name=p.name,
            unit_singular=p.unit_singular,
            unit_plural=p.unit_plural,
            counter=p.counter,
            model_ref=p.model_ref,
            max_units_per_crossing=p.max_units_per_crossing,
            builtin=p.id == CRATE.id,
        )


class BayProductIn(BaseModel):
    #: None returns the bay to the default, which counts crates
    product_type_id: UUID | None = None


class BayProductOut(BaseModel):
    bay_id: UUID
    product_type: ProductTypeOut
    #: false while the bay is on the default and has never been given a type
    assigned: bool


def add_product_type_routes(
    app: FastAPI, get_container: Callable[[Request], Any], audit: Audit
) -> None:
    async def restamp(c: Any, principal: Principal, bay_id: UUID) -> None:
        """Nodes counting this bay pick up its type; each change is audited like any
        other change to a node's configuration."""
        for node, before in await restamp_bay(c, bay_id):
            await audit(
                c,
                principal.name,
                AuditAction.NODE_CONFIG_CHANGED,
                node.name,
                before=before,
                after=node.config_version,
                reason="product type",
            )

    async def check_model(c: Any, ref: str | None) -> None:
        """A detector named by a type must be a registered model version, or a node
        would be told to fetch something that does not exist."""
        if ref is None:
            return
        try:
            found = await c.ml_models.get(UUID(ref))
        except ValueError:
            found = None
        if found is None:
            raise HTTPException(422, f"model version {ref} is not registered")

    async def resolve(c: Any, bay_id: UUID) -> tuple[ProductType, bool]:
        pid = await c.product_types.assigned(bay_id)
        found = await c.product_types.get(pid) if pid else None
        return (found, True) if found else (CRATE, False)

    @app.get(
        "/api/v1/product-types",
        response_model=list[ProductTypeOut],
        dependencies=[Depends(require(P.TOPOLOGY_READ, scoped=True))],
    )
    async def list_product_types(c: Any = Depends(get_container)) -> list[ProductTypeOut]:
        return [ProductTypeOut.of(p) for p in [CRATE, *await c.product_types.list()]]

    @app.post(
        "/api/v1/product-types",
        response_model=ProductTypeOut,
        status_code=201,
        dependencies=[Depends(require(P.SITE_MANAGE))],
    )
    async def create_product_type(
        body: ProductTypeIn,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> ProductTypeOut:
        try:
            product = ProductType(
                body.name,
                body.unit_singular,
                body.unit_plural,
                body.counter,
                body.model_ref,
                body.max_units_per_crossing,
            )
        except ProductTypeError as exc:
            raise HTTPException(422, str(exc)) from exc
        if any(
            p.name.lower() == product.name.lower() for p in [CRATE, *await c.product_types.list()]
        ):
            raise HTTPException(409, f"a product type named {product.name!r} already exists")
        await check_model(c, product.model_ref)
        await c.product_types.save(product)
        await audit(
            c,
            principal.name,
            AuditAction.PRODUCT_TYPE_SAVED,
            product.name,
            after=ProductTypeOut.of(product).model_dump(mode="json"),
        )
        return ProductTypeOut.of(product)

    @app.put(
        "/api/v1/product-types/{product_id}",
        response_model=ProductTypeOut,
        dependencies=[Depends(require(P.SITE_MANAGE))],
    )
    async def update_product_type(
        product_id: UUID,
        body: ProductTypeIn,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> ProductTypeOut:
        if product_id == CRATE.id:
            raise HTTPException(409, "the built-in crate type cannot be edited")
        before = await c.product_types.get(product_id)
        if before is None:
            raise HTTPException(404, "product type not found")
        try:
            product = ProductType(
                body.name,
                body.unit_singular,
                body.unit_plural,
                body.counter,
                body.model_ref,
                body.max_units_per_crossing,
                id=product_id,
            )
        except ProductTypeError as exc:
            raise HTTPException(422, str(exc)) from exc
        others = [p for p in [CRATE, *await c.product_types.list()] if p.id != product_id]
        if any(p.name.lower() == product.name.lower() for p in others):
            raise HTTPException(409, f"a product type named {product.name!r} already exists")
        await check_model(c, product.model_ref)
        await c.product_types.save(product)
        for bay_id, pid in (await c.product_types.assignments()).items():
            if pid == product_id:  # nodes counting with it follow the edit
                await restamp(c, principal, bay_id)
        await audit(
            c,
            principal.name,
            AuditAction.PRODUCT_TYPE_SAVED,
            product.name,
            before=ProductTypeOut.of(before).model_dump(mode="json"),
            after=ProductTypeOut.of(product).model_dump(mode="json"),
        )
        return ProductTypeOut.of(product)

    @app.delete(
        "/api/v1/product-types/{product_id}",
        status_code=204,
        dependencies=[Depends(require(P.SITE_MANAGE))],
    )
    async def remove_product_type(
        product_id: UUID,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> None:
        if product_id == CRATE.id:
            raise HTTPException(409, "the built-in crate type cannot be removed")
        gone = await c.product_types.get(product_id)
        if gone is None:
            raise HTTPException(404, "product type not found")
        in_use = [b for b, p in (await c.product_types.assignments()).items() if p == product_id]
        if in_use:
            raise HTTPException(
                409, f"{len(in_use)} bay(s) still count this product; move them first"
            )
        await c.product_types.delete(product_id)
        await audit(c, principal.name, AuditAction.PRODUCT_TYPE_REMOVED, gone.name)

    @app.get(
        "/api/v1/bays/{bay_id}/product-type",
        response_model=BayProductOut,
        dependencies=[Depends(require(P.TOPOLOGY_READ, scoped=True))],
    )
    async def get_bay_product(
        bay_id: UUID,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> BayProductOut:
        await require_bay(c, principal, P.TOPOLOGY_READ, bay_id)
        product, assigned = await resolve(c, bay_id)
        return BayProductOut(
            bay_id=bay_id, product_type=ProductTypeOut.of(product), assigned=assigned
        )

    @app.put(
        "/api/v1/bays/{bay_id}/product-type",
        response_model=BayProductOut,
        dependencies=[Depends(require(P.SITE_MANAGE))],
    )
    async def set_bay_product(
        bay_id: UUID,
        body: BayProductIn,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> BayProductOut:
        await require_bay(c, principal, P.SITE_MANAGE, bay_id)
        wanted = body.product_type_id
        if wanted == CRATE.id:  # the built-in is "no assignment", never a stored row
            wanted = None
        if wanted is not None and await c.product_types.get(wanted) is None:
            raise HTTPException(404, "product type not found")
        before, _ = await resolve(c, bay_id)
        await c.product_types.assign(bay_id, wanted)
        product, assigned = await resolve(c, bay_id)
        await restamp(c, principal, bay_id)
        bay = await c.bays.get(bay_id)
        await audit(
            c,
            principal.name,
            AuditAction.BAY_PRODUCT_TYPE_SET,
            bay.name if bay else str(bay_id),
            before={"product_type": before.name},
            after={"product_type": product.name},
        )
        return BayProductOut(
            bay_id=bay_id, product_type=ProductTypeOut.of(product), assigned=assigned
        )
