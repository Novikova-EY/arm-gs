"""Track machine powers distributed from station totals."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION

revision = "gs26111202"
down_revision = "gs26111201"
branch_labels = None
depends_on = None


def upgrade():
    for field in ("p_ust", "p_ogr", "p_rasp"):
        op.add_column(
            "gs_gen_machine_powers",
            sa.Column(
                f"station_total_{field}",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
            schema=SCHEMA_GENERATION,
        )


def downgrade():
    for field in reversed(("p_ust", "p_ogr", "p_rasp")):
        op.drop_column(
            "gs_gen_machine_powers",
            f"station_total_{field}",
            schema=SCHEMA_GENERATION,
        )
