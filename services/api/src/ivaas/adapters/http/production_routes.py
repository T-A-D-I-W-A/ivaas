"""Production over HTTP (ADR 0002, N3): the lines a tenant counts on, and their runs.

Closing a run, entering its reference count and signing off a discrepancy are the
session routes, unchanged: a run is a session, and those are the rules that keep the
accuracy figure honest. What is here is what a production floor needs beside them:
which lines exist and what they are doing, runs to open and name, and output and
accuracy per product.

Everything is scoped like the rest of the API: a caller sees the lines they hold the
permission for, and nothing else.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import datetime, time, timedelta
from typing import Any
from uuid import UUID

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, Field

from ivaas.adapters.http.auth import current_principal, require
from ivaas.adapters.http.scope import require_bay, require_session, visible_bays
from ivaas.application.production import (
    LineView,
    ProductTotal,
    RunView,
    lines_of,
    open_run,
    rename_run,
    summarise,
    view_of,
)
from ivaas.domain.audit import AuditAction
from ivaas.domain.manifests import site_tz
from ivaas.domain.models import SessionDirection, SessionStatus
from ivaas.domain.platform_settings import RECONCILE_TOLERANCE
from ivaas.domain.rbac import Permission as P
from ivaas.ports.auth import Principal

Audit = Callable[..., Awaitable[None]]

MAX_WINDOW_DAYS = 90


class RunOut(BaseModel):
    id: UUID
    bay_id: UUID
    status: SessionStatus
    run_label: str | None
    product_name: str | None
    unit_singular: str
    unit_plural: str
    opened_at: datetime
    closed_at: datetime | None
    #: what the camera counted; never changed by a correction or an approval
    ai_count: int
    #: the reference count a person entered, once there is one
    manual_count: int | None
    variance: int | None
    accuracy: float | None
    planned_units: int | None
    #: share of the plan counted so far; null where no plan was set
    progress: float | None
    #: units a minute so far; null until the run is long enough to say
    rate_per_min: float | None
    elapsed_s: int
    approval_reason: str | None = None
    approved_by: str | None = None
    approval_note: str | None = None

    @classmethod
    def of(cls, v: RunView) -> RunOut:
        r = v.run
        return cls(
            id=r.id,
            bay_id=r.bay_id,
            status=r.status,
            run_label=r.run_label,
            product_name=r.product_name,
            unit_singular=r.unit_singular or "unit",
            unit_plural=r.unit_plural or "units",
            opened_at=r.opened_at,
            closed_at=r.closed_at,
            ai_count=r.ai_count,
            manual_count=r.manual_count,
            variance=r.variance,
            accuracy=r.accuracy,
            planned_units=r.planned_units,
            progress=v.progress,
            rate_per_min=v.rate_per_min,
            elapsed_s=v.elapsed_s,
            approval_reason=r.approval_reason.value if r.approval_reason else None,
            approved_by=r.approved_by,
            approval_note=r.approval_note,
        )


class LineOut(BaseModel):
    bay_id: UUID
    name: str
    site_id: UUID
    product_name: str
    unit_singular: str
    unit_plural: str
    counter: str
    cameras_online: int
    cameras_total: int
    open_run: RunOut | None
    #: counted by runs opened today; null when nothing was measured today
    units_today: int | None
    runs_today: int
    last_run: RunOut | None

    @classmethod
    def of(cls, line: LineView, now: datetime) -> LineOut:
        return cls(
            bay_id=line.bay_id,
            name=line.name,
            site_id=line.site_id,
            product_name=line.product.name,
            unit_singular=line.product.unit_singular,
            unit_plural=line.product.unit_plural,
            counter=line.product.counter.value,
            cameras_online=line.cameras_online,
            cameras_total=line.cameras_total,
            open_run=RunOut.of(line.open_run) if line.open_run else None,
            units_today=line.units_today,
            runs_today=line.runs_today,
            last_run=RunOut.of(view_of(line.last_run, now)) if line.last_run else None,
        )


class ProductTotalOut(BaseModel):
    product_name: str
    unit_singular: str
    unit_plural: str
    units: int
    runs: int
    verified_runs: int
    runs_below_target: int
    #: null while no run of this product has a reference count: "not measured"
    mean_accuracy: float | None
    aggregate_error: float | None
    awaiting_reference: int
    disputed: int

    @classmethod
    def of(cls, t: ProductTotal) -> ProductTotalOut:
        return cls(
            product_name=t.product_name,
            unit_singular=t.unit_singular,
            unit_plural=t.unit_plural,
            units=t.units,
            runs=t.runs,
            verified_runs=t.verified_runs,
            runs_below_target=t.runs_below_target,
            mean_accuracy=t.mean_accuracy,
            aggregate_error=t.aggregate_error,
            awaiting_reference=t.awaiting_reference,
            disputed=t.disputed,
        )


class ProductionSummaryOut(BaseModel):
    days: int
    target: float
    products: list[ProductTotalOut]
    open_runs: int
    lines: int
    lines_without_camera: int


class OpenRunIn(BaseModel):
    bay_id: UUID
    label: str | None = Field(default=None, max_length=120)
    planned_units: int | None = Field(default=None, ge=1, le=100_000_000)


class RunPatchIn(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    planned_units: int | None = Field(default=None, ge=1, le=100_000_000)


def add_production_routes(
    app: FastAPI, get_container: Callable[[Request], Any], audit: Audit
) -> None:
    async def day_start(c: Any, site_id: UUID) -> datetime:
        """Midnight at the line's site, so "today" means the factory's day."""
        site = await c.sites.get(site_id)
        tz = site_tz(site.timezone if site else None)
        local = c.clock.now().astimezone(tz)
        return datetime.combine(local.date(), time.min, tzinfo=tz)

    @app.get(
        "/api/v1/production/lines",
        response_model=list[LineOut],
        dependencies=[Depends(require(P.COUNT_READ, scoped=True))],
    )
    async def list_lines(
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> list[LineOut]:
        now = c.clock.now()
        out: list[LineOut] = []
        for bay in await visible_bays(c, principal, P.COUNT_READ):
            for line in await lines_of(c, [bay], await day_start(c, bay.site_id)):
                out.append(LineOut.of(line, now))
        return sorted(out, key=lambda x: (x.name.lower(), str(x.bay_id)))

    @app.get(
        "/api/v1/production/runs",
        response_model=list[RunOut],
        dependencies=[Depends(require(P.COUNT_READ, scoped=True))],
    )
    async def list_runs(
        bay_id: UUID | None = None,
        status: SessionStatus | None = None,
        days: int = 7,
        limit: int = 100,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> list[RunOut]:
        if bay_id is not None:
            await require_bay(c, principal, P.COUNT_READ, bay_id)
        mine = {b.id for b in await visible_bays(c, principal, P.COUNT_READ)}
        now = c.clock.now()
        since = now - timedelta(days=max(1, min(days, MAX_WINDOW_DAYS)))
        rows = await c.sessions.list_recent(
            bay_id=bay_id, status=status, since=since, limit=min(limit, 500)
        )
        return [
            RunOut.of(view_of(s, now))
            for s in rows
            if s.direction is SessionDirection.PRODUCED and s.bay_id in mine
        ]

    @app.post(
        "/api/v1/production/runs",
        response_model=RunOut,
        status_code=201,
        dependencies=[Depends(require(P.SESSION_OPERATE, scoped=True))],
    )
    async def start_run(
        body: OpenRunIn,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> RunOut:
        await require_bay(c, principal, P.SESSION_OPERATE, body.bay_id)
        run = await open_run(c, body.bay_id, label=body.label, planned_units=body.planned_units)
        await audit(
            c,
            principal.name,
            AuditAction.SESSION_OPENED,
            run.run_label or run.product_name or "unnamed run",
            direction=run.direction.value,
            product=run.product_name,
            planned_units=run.planned_units,
            session_id=str(run.id),
        )
        return RunOut.of(view_of(run, c.clock.now()))

    @app.patch(
        "/api/v1/production/runs/{run_id}",
        response_model=RunOut,
        dependencies=[Depends(require(P.SESSION_OPERATE, scoped=True))],
    )
    async def edit_run(
        run_id: UUID,
        body: RunPatchIn,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> RunOut:
        await require_session(c, principal, P.SESSION_OPERATE, run_id)
        before = await c.sessions.get(run_id)
        was = (before.run_label, before.planned_units) if before else (None, None)
        run = await rename_run(c, run_id, label=body.label, planned_units=body.planned_units)
        await audit(
            c,
            principal.name,
            AuditAction.RUN_UPDATED,
            run.run_label or run.product_name or "unnamed run",
            before={"label": was[0], "planned_units": was[1]},
            after={"label": run.run_label, "planned_units": run.planned_units},
            session_id=str(run.id),
        )
        return RunOut.of(view_of(run, c.clock.now()))

    @app.get(
        "/api/v1/production/summary",
        response_model=ProductionSummaryOut,
        dependencies=[Depends(require(P.COUNT_READ, scoped=True))],
    )
    async def production_summary(
        days: int = 7,
        principal: Principal = Depends(current_principal),
        c: Any = Depends(get_container),
    ) -> ProductionSummaryOut:
        n = max(1, min(days, MAX_WINDOW_DAYS))
        since = c.clock.now() - timedelta(days=n)
        mine = {b.id for b in await visible_bays(c, principal, P.COUNT_READ)}
        runs = [
            s
            for s in await c.sessions.list_recent(since=since, limit=5000)
            if s.is_run and s.bay_id in mine
        ]
        target = float(await c.effective(RECONCILE_TOLERANCE, c.settings.reconcile_tolerance))
        assigned = await c.product_types.assignments()
        lines = [b for b in await visible_bays(c, principal, P.COUNT_READ) if b.id in assigned]
        without = 0
        for b in lines:
            cams = await c.cameras.list_for_bay(b.id)
            if not cams:
                without += 1
        return ProductionSummaryOut(
            days=n,
            target=target,
            products=[ProductTotalOut.of(t) for t in summarise(runs, target)],
            open_runs=sum(1 for r in runs if r.status is SessionStatus.OPEN),
            lines=len(lines),
            lines_without_camera=without,
        )
