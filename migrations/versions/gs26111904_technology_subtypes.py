"""Create the technology subtype reference table."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111904"
down_revision = "gs26111903"
branch_labels = None
depends_on = None

TABLE = "gs_sys_technology_subtypes"


def upgrade():
    op.create_table(
        TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("display_order", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("ref_uuid", sa.String(length=36), nullable=False),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["database_version_id"],
            [f"{SCHEMA_REFDATA}.gs_sys_database_versions.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "name",
            "database_version_id",
            name="uq_gs_sys_technology_subtypes_name_version",
        ),
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_gs_sys_technology_subtypes_name",
        TABLE,
        ["name"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_gs_sys_technology_subtypes_database_version_id",
        TABLE,
        ["database_version_id"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_gs_sys_technology_subtypes_ref_uuid",
        TABLE,
        ["ref_uuid"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "uq_gs_sys_technology_subtypes_name_without_version",
        TABLE,
        ["name"],
        unique=True,
        schema=SCHEMA_REFDATA,
        postgresql_where=sa.text("database_version_id IS NULL"),
    )


def downgrade():
    op.drop_table(TABLE, schema=SCHEMA_REFDATA)
