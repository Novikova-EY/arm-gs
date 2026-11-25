"""Link equipment groups to technology subtypes."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111905"
down_revision = "gs26111904"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "gs_sys_equipment_groups",
        sa.Column("id_technology_subtype", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_foreign_key(
        "fk_gs_sys_equipment_groups_technology_subtype",
        "gs_sys_equipment_groups",
        "gs_sys_technology_subtypes",
        ["id_technology_subtype"],
        ["id"],
        source_schema=SCHEMA_REFDATA,
        referent_schema=SCHEMA_REFDATA,
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_gs_sys_equipment_groups_id_technology_subtype",
        "gs_sys_equipment_groups",
        ["id_technology_subtype"],
        schema=SCHEMA_REFDATA,
    )


def downgrade():
    op.drop_index(
        "ix_gs_sys_equipment_groups_id_technology_subtype",
        table_name="gs_sys_equipment_groups",
        schema=SCHEMA_REFDATA,
    )
    op.drop_constraint(
        "fk_gs_sys_equipment_groups_technology_subtype",
        "gs_sys_equipment_groups",
        schema=SCHEMA_REFDATA,
        type_="foreignkey",
    )
    op.drop_column(
        "gs_sys_equipment_groups",
        "id_technology_subtype",
        schema=SCHEMA_REFDATA,
    )
