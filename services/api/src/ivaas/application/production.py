"""Production runs: counting what a line makes (ADR 0002, N3).

A run is a session on a line that counts units. It is the same record a truck load is
(open, closed, reconciled, disputed, approved), so closing, reconciling against a
reference count and signing off a discrepancy are the code Bakers Inn already trusts.
What a run adds is a name, what it was meant to make, and the product it counted.

Two rules carry over from the rest of the platform and are kept here:

* a figure that was not measured is `None`, never zero. A line with no camera online
  has no output to report, and a run with no plan has no progress to report;
* a person's reference count and an approval never rewrite the AI's count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from ivaas.application.sessions import SUBJECT_SESSION_OPENED, session_payload
from ivaas.domain.models import (
    CameraStatus,
    DomainError,
    LoadingSession,
    NotFoundError,
    SessionDirection,
    SessionStatus,
)
from ivaas.domain.product_type import ProductType


class RunError(DomainError):
    """A run cannot be opened or changed as asked; the message says what to do."""


def run_target(session: LoadingSession) -> str:
    """What to call a session in the audit log: the run's name, else its plate."""
    if session.is_run:
        return session.run_label or session.product_name or "unnamed run"
    return session.plate or "no plate"


async def product_of_line(c: Any, bay_id: UUID) -> ProductType | None:
    pid = await c.product_types.assigned(bay_id)
    return await c.product_types.get(pid) if pid else None


def clean_label(label: str | None) -> str | None:
    label = " ".join((label or "").split())
    if len(label) > 120:
        raise RunError("a run's name is at most 120 characters")
    return label or None


async def open_run(
    c: Any, bay_id: UUID, *, label: str | None = None, planned_units: int | None = None
) -> LoadingSession:
    """Start a run on a line. The line must say what it counts, and only one run is
    open on a line at a time."""
    if await c.bays.get(bay_id) is None:
        raise NotFoundError(f"line {bay_id} not found")
    product = await product_of_line(c, bay_id)
    if product is None:
        raise RunError("this line has no product yet: choose what it counts before a run")
    if planned_units is not None and not 1 <= planned_units <= 100_000_000:
        raise RunError("a plan is a whole number of units, at least 1")
    if await c.sessions.get_open_for_bay(bay_id) is not None:
        raise RunError("a run is already open on this line: close it first")
    run = LoadingSession(
        bay_id=bay_id,
        direction=SessionDirection.PRODUCED,
        opened_at=c.clock.now(),
        run_label=clean_label(label),
        planned_units=planned_units,
        product_name=product.name,
        unit_singular=product.unit_singular,
        unit_plural=product.unit_plural,
    )
    await c.sessions.save(run)
    await c.events.publish(SUBJECT_SESSION_OPENED, session_payload(run))
    return run


async def rename_run(
    c: Any, session_id: UUID, *, label: str | None, planned_units: int | None
) -> LoadingSession:
    """Name a run, or set what it was meant to make. Counts are not touched."""
    run = await c.sessions.get(session_id)
    if run is None or not run.is_run:
        raise NotFoundError(f"run {session_id} not found")
    if planned_units is not None and not 1 <= planned_units <= 100_000_000:
        raise RunError("a plan is a whole number of units, at least 1")
    run.run_label = clean_label(label)
    run.planned_units = planned_units
    await c.sessions.save(run)
    return run


@dataclass
class RunView:
    """A run as the production screens show it."""

    run: LoadingSession
    #: units a minute over the run so far; None until it has run long enough to say
    rate_per_min: float | None
    #: share of the plan counted so far; None where no plan was set
    progress: float | None
    #: seconds from opening to closing (or to now while open)
    elapsed_s: int


#: below this a rate is noise: a run that opened a moment ago has nothing to report
MIN_RATE_WINDOW = timedelta(minutes=2)


def view_of(run: LoadingSession, now: datetime) -> RunView:
    end = run.closed_at or now
    span = max(end - run.opened_at, timedelta(0))
    rate = run.ai_count / (span.total_seconds() / 60) if span >= MIN_RATE_WINDOW else None
    progress = run.ai_count / run.planned_units if run.planned_units else None
    return RunView(run, rate, progress, int(span.total_seconds()))


@dataclass
class LineView:
    """One counting line as the overview shows it."""

    bay_id: UUID
    name: str
    site_id: UUID
    product: ProductType
    cameras_online: int
    cameras_total: int
    open_run: RunView | None
    #: units counted by runs opened today (site day), None when the line was never
    #: measured today: no run, so no figure rather than a zero
    units_today: int | None
    runs_today: int
    last_run: LoadingSession | None = None


@dataclass
class ProductTotal:
    """Output of one product over a window. Totals are per product: units of different
    products are never added together."""

    product_name: str
    unit_singular: str
    unit_plural: str
    units: int = 0
    runs: int = 0
    #: reconciled runs only, and None while there are none: "no reconciled runs yet"
    verified_runs: int = 0
    runs_below_target: int = 0
    mean_accuracy: float | None = None
    aggregate_error: float | None = None
    awaiting_reference: int = 0
    disputed: int = 0
    _scores: list[float] = field(default_factory=list)
    _ai: int = 0
    _truth: int = 0


def summarise(runs: list[LoadingSession], target: float) -> list[ProductTotal]:
    """Output and accuracy per product, over the runs given.

    Accuracy is measured on the AI count against the reference count, as everywhere
    else: a person's correction is not an input to it.
    """
    totals: dict[str, ProductTotal] = {}
    for r in runs:
        if not r.is_run or r.product_name is None:
            continue
        t = totals.setdefault(
            r.product_name,
            ProductTotal(r.product_name, r.unit_singular or "unit", r.unit_plural or "units"),
        )
        t.runs += 1
        t.units += r.count_of_record if r.status is not SessionStatus.OPEN else r.ai_count
        if r.status is SessionStatus.CLOSED:
            t.awaiting_reference += 1
        if r.status is SessionStatus.DISPUTED:
            t.disputed += 1
        if r.accuracy is not None:
            t.verified_runs += 1
            t._scores.append(r.accuracy)
            t._ai += r.ai_count
            t._truth += r.manual_count or 0
            if r.accuracy < target:
                t.runs_below_target += 1
    for t in totals.values():
        if t._scores:
            t.mean_accuracy = sum(t._scores) / len(t._scores)
            t.aggregate_error = abs(t._ai - t._truth) / t._truth if t._truth else None
    return sorted(totals.values(), key=lambda t: t.product_name)


async def lines_of(c: Any, bays: list[Any], day_start: datetime) -> list[LineView]:
    """Every line given a product, with its cameras, its open run and today's output."""
    now = c.clock.now()
    assigned = await c.product_types.assignments()
    products = {p.id: p for p in await c.product_types.list()}
    out: list[LineView] = []
    for bay in bays:
        product = products.get(assigned.get(bay.id))
        if product is None:
            continue  # a line is a bay that says what it counts
        cams = await c.cameras.list_for_bay(bay.id)
        recent = await c.sessions.list_recent(bay_id=bay.id, limit=200)
        runs = [s for s in recent if s.is_run]
        today = [s for s in runs if s.opened_at >= day_start]
        open_run = next((s for s in runs if s.status is SessionStatus.OPEN), None)
        out.append(
            LineView(
                bay_id=bay.id,
                name=bay.name,
                site_id=bay.site_id,
                product=product,
                cameras_online=sum(1 for cam in cams if cam.status is CameraStatus.ONLINE),
                cameras_total=len(cams),
                open_run=view_of(open_run, now) if open_run else None,
                units_today=sum(s.ai_count for s in today) if today else None,
                runs_today=len(today),
                last_run=next((s for s in runs if s.status is not SessionStatus.OPEN), None),
            )
        )
    return out
