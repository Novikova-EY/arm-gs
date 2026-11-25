"""Remove the retired territory power-transfers feature."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA, SCHEMA_TERRITORIES

revision = "gs26112301"
down_revision = "gs26112002"
branch_labels = None
depends_on = None

PARENT_TABLE = "gs_ter_energy_unit_power_transfers"
VALUE_TABLE = "gs_ter_energy_unit_power_transfer_values"


def upgrade():
    op.drop_table(VALUE_TABLE, schema=SCHEMA_TERRITORIES)
    op.drop_table(PARENT_TABLE, schema=SCHEMA_TERRITORIES)


def downgrade():
    op.create_table(
        PARENT_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_energy_unit", sa.Integer(), nullable=False),
        sa.Column("id_regional_district", sa.Integer(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["id_energy_unit"],
            [f"{SCHEMA_REFDATA}.gs_sys_energy_units.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["id_regional_district"],
            [f"{SCHEMA_REFDATA}.gs_sys_regional_districts.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["database_version_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_database_versions.id"],
            ondelete="SET NULL",
        ),
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_energy_unit",
        PARENT_TABLE,
        ["id_energy_unit"],
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_regional_district",
        PARENT_TABLE,
        ["id_regional_district"],
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_dbver",
        PARENT_TABLE,
        ["database_version_id"],
        schema=SCHEMA_TERRITORIES,
    )

    op.create_table(
        VALUE_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("id_energy_unit_power_transfer", sa.Integer(), nullable=False),
        sa.Column("year_number", sa.Integer(), nullable=False),
        sa.Column("transfer_mln_kvt_ch", sa.Numeric(25, 16), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["id_energy_unit_power_transfer"],
            [f"{SCHEMA_TERRITORIES}.{PARENT_TABLE}.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["database_version_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_database_versions.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "id_energy_unit_power_transfer",
            "year_number",
            "database_version_id",
            name="uq_gs_ter_eu_pt_val_transfer_year_ver",
        ),
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_val_transfer",
        VALUE_TABLE,
        ["id_energy_unit_power_transfer"],
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_val_year",
        VALUE_TABLE,
        ["year_number"],
        schema=SCHEMA_TERRITORIES,
    )
    op.create_index(
        "ix_gs_ter_eu_pt_val_dbver",
        VALUE_TABLE,
        ["database_version_id"],
        schema=SCHEMA_TERRITORIES,
    )
