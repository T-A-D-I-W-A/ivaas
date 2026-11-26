"""Product types (ADR 0002): what a counting point counts, and which one each bay uses.

Both tables are tenant-owned and row-level secured like every tenant table (0012).
A bay with no row in bay_product_types counts crates, as it always has, so nothing
changes for a tenant that never chooses one.
"""

from alembic import op

revision = "0030_product_types"
down_revision = "0029_email_alerts"
branch_labels = None
depends_on = None

TABLES = {
    "product_types": """CREATE TABLE IF NOT EXISTS product_types (
        id UUID PRIMARY KEY,
        tenant_id UUID NOT NULL REFERENCES tenants (id) DEFAULT ivaas_current_tenant(),
        name VARCHAR(80) NOT NULL,
        unit_singular VARCHAR(24) NOT NULL,
        unit_plural VARCHAR(24) NOT NULL,
        counter VARCHAR(16) NOT NULL
            CHECK (counter IN ('stack', 'line', 'settle', 'presence')),
        model_ref VARCHAR(200),
        max_units_per_crossing INTEGER NOT NULL
            CHECK (max_units_per_crossing BETWEEN 1 AND 40),
        UNIQUE (tenant_id, name))""",
    "bay_product_types": """CREATE TABLE IF NOT EXISTS bay_product_types (
        bay_id UUID PRIMARY KEY REFERENCES bays (id) ON DELETE CASCADE,
        tenant_id UUID NOT NULL REFERENCES tenants (id) DEFAULT ivaas_current_tenant(),
        product_type_id UUID NOT NULL REFERENCES product_types (id))""",
}

UPGRADE: list[str] = []
for _name, _create in TABLES.items():
    UPGRADE += [
        _create,
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON {_name} TO ivaas_app",
        f"ALTER TABLE {_name} ENABLE ROW LEVEL SECURITY",
        f"ALTER TABLE {_name} FORCE ROW LEVEL SECURITY",
        f"DROP POLICY IF EXISTS tenant_isolation ON {_name}",
        f"""CREATE POLICY tenant_isolation ON {_name}
        USING (ivaas_tenant_visible(tenant_id))
        WITH CHECK (ivaas_tenant_visible(tenant_id))""",
    ]

DOWNGRADE = ["DROP TABLE IF EXISTS bay_product_types", "DROP TABLE IF EXISTS product_types"]


def upgrade() -> None:
    for stmt in UPGRADE:
        op.execute(stmt)


def downgrade() -> None:
    for stmt in DOWNGRADE:
        op.execute(stmt)
