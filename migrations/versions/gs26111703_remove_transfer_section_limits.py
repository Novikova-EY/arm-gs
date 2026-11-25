"""Remove the standalone limits from calculation transfer sections."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111703"
down_revision = "gs26111702"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column(
        "gs_rs_calculation_transfer_sections",
        "forward_limit",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.drop_column(
        "gs_rs_calculation_transfer_sections",
        "reverse_limit",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    op.add_column(
        "gs_rs_calculation_transfer_sections",
        sa.Column("forward_limit", sa.Numeric(precision=24, scale=10), nullable=False, server_default="0"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.add_column(
        "gs_rs_calculation_transfer_sections",
        sa.Column("reverse_limit", sa.Numeric(precision=24, scale=10), nullable=False, server_default="0"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.alter_column(
        "gs_rs_calculation_transfer_sections",
        "forward_limit",
        server_default=None,
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.alter_column(
        "gs_rs_calculation_transfer_sections",
        "reverse_limit",
        server_default=None,
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
