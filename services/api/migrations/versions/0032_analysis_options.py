"""Uploaded-video analysis can count a product other than crates (ADR 0002).

An analysis job now records what it was asked to count (the product and its units) and
how (which detector, which way the belt runs), so a report says "412 packets, counted by
a vision model" and not just a number. One nullable JSONB column: jobs that predate it
are crate jobs and read exactly as before. The table already has row-level security.
One statement per `op.execute`: asyncpg rejects more.
"""

from alembic import op

revision = "0032_analysis_options"
down_revision = "0031_production_runs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE analysis_jobs ADD COLUMN IF NOT EXISTS options JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE analysis_jobs DROP COLUMN IF EXISTS options")
