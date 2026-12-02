"""Store manual foreign transfer values separately for each NW balance tab."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_ENERGY_BALANCE

revision = "gs26112504"
down_revision = "gs26112503"
branch_labels = None
depends_on = None

TABLE = "gs_bem_ee_import_export_oes_values"
INDEX = "uq_ee_import_export_oes_country_year_ver"
OES_KEY = (
    "id_union_energy_system",
    "id_foreign_border_country",
    "year_number",
    sa.text("COALESCE(database_version_id, -1)"),
)


def upgrade():
    op.add_column(
        TABLE,
        sa.Column("sheet_slug", sa.String(128), nullable=False, server_default=""),
        schema=SCHEMA_ENERGY_BALANCE,
    )
    op.drop_index(INDEX, table_name=TABLE, schema=SCHEMA_ENERGY_BALANCE)
    op.create_index(INDEX, TABLE, ["sheet_slug", *OES_KEY], unique=True, schema=SCHEMA_ENERGY_BALANCE)


def downgrade():
    op.drop_index(INDEX, table_name=TABLE, schema=SCHEMA_ENERGY_BALANCE)
    scoped_values = sa.table(TABLE, sa.column("sheet_slug"), schema=SCHEMA_ENERGY_BALANCE)
    op.execute(scoped_values.delete().where(scoped_values.c.sheet_slug != op.inline_literal("")))
    op.drop_column(TABLE, "sheet_slug", schema=SCHEMA_ENERGY_BALANCE)
    op.create_index(INDEX, TABLE, list(OES_KEY), unique=True, schema=SCHEMA_ENERGY_BALANCE)
