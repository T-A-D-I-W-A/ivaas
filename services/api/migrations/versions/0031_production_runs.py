"""Production runs (ADR 0002, N3): a run is a session on a line that counts units.

A run is the same lifecycle as a truck load (open, closed, reconciled, disputed,
approved), so it lives in the same table. It adds what a truck does not have: a name
(a batch, an order, a shift), what it was meant to make, and the product it counted,
recorded as it was when the run opened so moving the line to another product later
cannot relabel history.

Every column is nullable and a truck load leaves them empty, so Bakers Inn rows and
the edge nodes posting to them are untouched. The table already has row-level
security. One statement per `op.execute`: asyncpg rejects more.
"""

from alembic import op

revision = "0031_production_runs"
down_revision = "0030_product_types"
branch_labels = None
depends_on = None

COLUMNS = {
    "run_label": "VARCHAR(120)",
    "planned_units": "INTEGER",
    "product_name": "VARCHAR(80)",
    "unit_singular": "VARCHAR(24)",
    "unit_plural": "VARCHAR(24)",
}


def upgrade() -> None:
    for name, kind in COLUMNS.items():
        op.execute(f"ALTER TABLE loading_sessions ADD COLUMN IF NOT EXISTS {name} {kind}")
    op.execute(
        "ALTER TABLE loading_sessions ADD CONSTRAINT loading_sessions_planned_check "
        "CHECK (planned_units IS NULL OR planned_units > 0)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE loading_sessions DROP CONSTRAINT IF EXISTS loading_sessions_planned_check"
    )
    for name in COLUMNS:
        op.execute(f"ALTER TABLE loading_sessions DROP COLUMN IF EXISTS {name}")
