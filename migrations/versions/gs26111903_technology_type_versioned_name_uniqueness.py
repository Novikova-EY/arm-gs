"""Scope technology type name uniqueness to each database version."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26111903"
down_revision = "gs26111902"
branch_labels = None
depends_on = None

TABLE = "gs_sys_technology_types"
VERSIONED_NAME_CONSTRAINT = "uq_gs_sys_technology_types_name_version"
UNVERSIONED_NAME_INDEX = "uq_gs_sys_technology_types_name_without_version"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    unique_constraints = inspector.get_unique_constraints(TABLE, schema=SCHEMA_REFDATA)
    constraint_names = set()

    for constraint in unique_constraints:
        columns = constraint.get("column_names") or []
        name = constraint.get("name")
        if name:
            constraint_names.add(name)
        if columns == ["name"]:
            op.drop_constraint(name, TABLE, schema=SCHEMA_REFDATA, type_="unique")

    for index in inspector.get_indexes(TABLE, schema=SCHEMA_REFDATA):
        columns = index.get("column_names") or []
        if (
            index.get("unique")
            and columns == ["name"]
            and index.get("name") not in constraint_names
            and not index.get("duplicates_constraint")
        ):
            op.drop_index(index["name"], table_name=TABLE, schema=SCHEMA_REFDATA)

    op.create_unique_constraint(
        VERSIONED_NAME_CONSTRAINT,
        TABLE,
        ["name", "database_version_id"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        UNVERSIONED_NAME_INDEX,
        TABLE,
        ["name"],
        unique=True,
        schema=SCHEMA_REFDATA,
        postgresql_where=sa.text("database_version_id IS NULL"),
    )


def downgrade():
    op.drop_index(UNVERSIONED_NAME_INDEX, table_name=TABLE, schema=SCHEMA_REFDATA)
    op.drop_constraint(
        VERSIONED_NAME_CONSTRAINT,
        TABLE,
        schema=SCHEMA_REFDATA,
        type_="unique",
    )
    op.create_unique_constraint(
        "gs_sys_technology_types_name_key",
        TABLE,
        ["name"],
        schema=SCHEMA_REFDATA,
    )
