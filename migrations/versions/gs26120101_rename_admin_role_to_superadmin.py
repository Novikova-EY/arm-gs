"""Rename the global admin role to superadmin."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_AUTH

revision = "gs26120101"
down_revision = "gs26113003"
branch_labels = None
depends_on = None

roles = sa.table(
    "roles",
    sa.column("id"),
    sa.column("name"),
    sa.column("name_full"),
    schema=SCHEMA_AUTH,
)
user_roles = sa.table(
    "user_roles",
    sa.column("user_id"),
    sa.column("role_id"),
    schema=SCHEMA_AUTH,
)


def upgrade():
    connection = op.get_bind()
    role_ids = connection.execute(
        sa.select(roles.c.name, roles.c.id).where(
            roles.c.name.in_(["admin", "superadmin"])
        )
    ).all()
    role_ids = dict(role_ids)
    admin_id = role_ids.get("admin")
    superadmin_id = role_ids.get("superadmin")

    if admin_id is None:
        return

    if superadmin_id is None:
        op.execute(
            roles.update()
            .where(roles.c.id == admin_id)
            .values(name="superadmin", name_full="Суперадминистратор")
        )
        return

    connection.execute(
        sa.text(
            f"INSERT INTO {SCHEMA_AUTH}.user_roles (user_id, role_id) "
            "SELECT old.user_id, :superadmin_id "
            f"FROM {SCHEMA_AUTH}.user_roles AS old "
            "WHERE old.role_id = :admin_id "
            "ON CONFLICT (user_id, role_id) DO NOTHING"
        ),
        {"admin_id": admin_id, "superadmin_id": superadmin_id},
    )
    op.execute(user_roles.delete().where(user_roles.c.role_id == admin_id))
    op.execute(roles.delete().where(roles.c.id == admin_id))
    op.execute(
        roles.update()
        .where(roles.c.id == superadmin_id)
        .values(name_full="Суперадминистратор")
    )


def downgrade():
    connection = op.get_bind()
    existing_admin = connection.execute(
        sa.select(roles.c.id).where(roles.c.name == "admin")
    ).scalar_one_or_none()
    if existing_admin is not None:
        return

    op.execute(
        roles.update()
        .where(roles.c.name == "superadmin")
        .values(name="admin", name_full="Администратор")
    )
