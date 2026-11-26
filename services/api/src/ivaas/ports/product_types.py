"""Port for product types and which one each bay counts (ADR 0002)."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from ivaas.domain.product_type import ProductType


class ProductTypeStore(Protocol):
    async def save(self, product: ProductType) -> None: ...

    async def get(self, product_id: UUID) -> ProductType | None: ...

    async def list(self) -> list[ProductType]: ...

    async def delete(self, product_id: UUID) -> None: ...

    async def assign(self, bay_id: UUID, product_id: UUID | None) -> None:
        """Make a bay count this product, or None to return it to the default (crates)."""
        ...

    async def assigned(self, bay_id: UUID) -> UUID | None: ...

    async def assignments(self) -> dict[UUID, UUID]: ...
