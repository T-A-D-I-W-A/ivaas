"""Product types on Postgres (tenant-owned, row-level secured), and in memory."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import Integer, String, delete, select
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from ivaas.adapters.persistence.postgres import Base
from ivaas.domain.product_type import CounterStrategy, ProductType


class ProductTypeRow(Base):
    __tablename__ = "product_types"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    unit_singular: Mapped[str] = mapped_column(String(24))
    unit_plural: Mapped[str] = mapped_column(String(24))
    counter: Mapped[str] = mapped_column(String(16))
    model_ref: Mapped[str | None] = mapped_column(String(200))
    max_units_per_crossing: Mapped[int] = mapped_column(Integer)


class BayProductTypeRow(Base):
    __tablename__ = "bay_product_types"
    bay_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True)
    product_type_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))


def _of(r: ProductTypeRow) -> ProductType:
    return ProductType(
        r.name,
        r.unit_singular,
        r.unit_plural,
        CounterStrategy(r.counter),
        r.model_ref,
        r.max_units_per_crossing,
        id=r.id,
    )


class PostgresProductTypeStore:
    def __init__(self, sm: async_sessionmaker) -> None:
        self._sm = sm

    async def save(self, product: ProductType) -> None:
        values = {
            "id": product.id,
            "name": product.name,
            "unit_singular": product.unit_singular,
            "unit_plural": product.unit_plural,
            "counter": product.counter.value,
            "model_ref": product.model_ref,
            "max_units_per_crossing": product.max_units_per_crossing,
        }
        stmt = insert(ProductTypeRow).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ProductTypeRow.id], set_={k: v for k, v in values.items() if k != "id"}
        )
        async with self._sm.begin() as db:
            await db.execute(stmt)

    async def get(self, product_id: UUID) -> ProductType | None:
        async with self._sm() as db:
            r = await db.get(ProductTypeRow, product_id)
        return _of(r) if r else None

    async def list(self) -> list[ProductType]:
        async with self._sm() as db:
            rows = (await db.scalars(select(ProductTypeRow).order_by(ProductTypeRow.name))).all()
        return [_of(r) for r in rows]

    async def delete(self, product_id: UUID) -> None:
        async with self._sm.begin() as db:
            await db.execute(
                delete(BayProductTypeRow).where(BayProductTypeRow.product_type_id == product_id)
            )
            await db.execute(delete(ProductTypeRow).where(ProductTypeRow.id == product_id))

    async def assign(self, bay_id: UUID, product_id: UUID | None) -> None:
        async with self._sm.begin() as db:
            if product_id is None:
                await db.execute(
                    delete(BayProductTypeRow).where(BayProductTypeRow.bay_id == bay_id)
                )
                return
            stmt = insert(BayProductTypeRow).values(bay_id=bay_id, product_type_id=product_id)
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[BayProductTypeRow.bay_id],
                    set_={"product_type_id": product_id},
                )
            )

    async def assigned(self, bay_id: UUID) -> UUID | None:
        async with self._sm() as db:
            r = await db.get(BayProductTypeRow, bay_id)
        return r.product_type_id if r else None

    async def assignments(self) -> dict[UUID, UUID]:
        async with self._sm() as db:
            rows = (await db.scalars(select(BayProductTypeRow))).all()
        return {r.bay_id: r.product_type_id for r in rows}


class InMemoryProductTypeStore:
    def __init__(self) -> None:
        self._types: dict[UUID, ProductType] = {}
        self._bays: dict[UUID, UUID] = {}

    async def save(self, product: ProductType) -> None:
        self._types[product.id] = product

    async def get(self, product_id: UUID) -> ProductType | None:
        return self._types.get(product_id)

    async def list(self) -> list[ProductType]:
        return sorted(self._types.values(), key=lambda p: p.name)

    async def delete(self, product_id: UUID) -> None:
        self._types.pop(product_id, None)
        self._bays = {b: p for b, p in self._bays.items() if p != product_id}

    async def assign(self, bay_id: UUID, product_id: UUID | None) -> None:
        if product_id is None:
            self._bays.pop(bay_id, None)
        else:
            self._bays[bay_id] = product_id

    async def assigned(self, bay_id: UUID) -> UUID | None:
        return self._bays.get(bay_id)

    async def assignments(self) -> dict[UUID, UUID]:
        return dict(self._bays)
