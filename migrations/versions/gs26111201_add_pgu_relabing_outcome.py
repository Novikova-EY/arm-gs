"""Add a separate relabing outcome to PGU components."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_GENERATION

revision = "gs26111201"
down_revision = "gs26110602"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "gs_gen_pgu_machines",
        sa.Column("relabing_outcome", sa.String(length=64), nullable=True),
        schema=SCHEMA_GENERATION,
    )
    op.execute(
        f"""
        UPDATE {SCHEMA_GENERATION}.gs_gen_pgu_machines AS pgu
        SET relabing_outcome = machine.relabing_outcome
        FROM {SCHEMA_GENERATION}.gs_gen_machines AS machine
        WHERE pgu.id_parent_machine = machine.id
          AND pgu.relabing_outcome IS NULL
          AND machine.relabing_outcome IS NOT NULL
        """
    )


def downgrade():
    op.drop_column(
        "gs_gen_pgu_machines",
        "relabing_outcome",
        schema=SCHEMA_GENERATION,
    )
