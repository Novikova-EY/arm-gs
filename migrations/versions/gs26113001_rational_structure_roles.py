"""Add roles for the rational structure module."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from config import SCHEMA_AUTH

revision = "gs26113001"
down_revision = "gs26112504"
branch_labels = None
depends_on = None

ROLES = {
    "rational-structure-editor": "Рацструктура-редактор",
    "rational-structure-reader": "Рацструктура-чтение",
    "rational-structure-admin": "Рацструктура-админ",
}
roles = sa.table("roles", sa.column("id"), sa.column("name"), sa.column("name_full"), schema=SCHEMA_AUTH)
user_roles = sa.table("user_roles", sa.column("role_id"), schema=SCHEMA_AUTH)


def upgrade():
    op.execute(insert(roles).values([
        {"name": code, "name_full": label} for code, label in ROLES.items()
    ]).on_conflict_do_nothing(index_elements=[roles.c.name]))


def downgrade():
    selected = roles.c.name.in_(list(ROLES))
    op.execute(user_roles.delete().where(user_roles.c.role_id.in_(sa.select(roles.c.id).where(selected))))
    op.execute(roles.delete().where(selected))
