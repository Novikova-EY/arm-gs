"""Store the block type for TES equipment groups."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111705"
down_revision = "gs26111704"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "gs_sys_equipment_groups",
        sa.Column("tes_technology_subtype", sa.String(length=20), nullable=True),
        schema=SCHEMA_REFDATA,
    )


def downgrade():
    op.drop_column(
        "gs_sys_equipment_groups",
        "tes_technology_subtype",
        schema=SCHEMA_REFDATA,
    )
