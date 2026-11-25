"""Allow technology numbers to remain empty until their column is automated."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE

revision = "gs26111704"
down_revision = "gs26111703"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column(
        "gs_rs_calculation_technologies",
        "technology_number",
        existing_type=sa.Integer(),
        nullable=True,
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )


def downgrade():
    table = f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculation_technologies"
    has_empty_numbers = op.get_bind().execute(sa.text(
        f"SELECT EXISTS (SELECT 1 FROM {table} WHERE technology_number IS NULL)"
    )).scalar_one()
    if has_empty_numbers:
        raise RuntimeError(
            "Cannot make technology_number non-null while calculation rows contain empty numbers."
        )
    op.alter_column(
        "gs_rs_calculation_technologies",
        "technology_number",
        existing_type=sa.Integer(),
        nullable=False,
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
