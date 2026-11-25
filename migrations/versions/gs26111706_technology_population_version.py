"""Track the generated technology rows version for each calculation."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111706"
down_revision = "gs26111705"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "gs_rs_calculations",
        sa.Column("technology_population_version", sa.Integer(), server_default="0", nullable=False),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    op.drop_column(
        "gs_rs_calculations",
        "technology_population_version",
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
