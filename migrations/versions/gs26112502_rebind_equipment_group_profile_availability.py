"""Align equipment-group profile availability to its version scope."""

from uuid import uuid4

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26112502"
down_revision = "gs26112501"
branch_labels = None
depends_on = None

PROFILE_TABLE = "gs_sys_equipment_group_technologies"
AVAILABILITY_TABLE = "gs_sys_technology_availabilities"
BACKUP_TABLE = "gs_sys_egt_availability_backup"
CREATED_TABLE = "gs_sys_egt_availability_created"
AVAILABILITY_NAMES = ("открытая", "закрытая", "–")


def _quoted(schema, table):
    preparer = op.get_bind().dialect.identifier_preparer
    return f"{preparer.quote(schema)}.{preparer.quote(table)}"


def _normalized_name(value):
    name = (value or "").strip().casefold()
    if not name or name in {"не указано", "не указана", "-", "–"}:
        return "–"
    return name


def _ensure_unversioned_availabilities(bind, availability_table, created_table):
    rows = bind.execute(
        sa.text(
            f"SELECT id, name FROM {availability_table} "
            "WHERE database_version_id IS NULL ORDER BY id"
        )
    ).all()
    ids_by_name = {}
    for row in rows:
        ids_by_name.setdefault(_normalized_name(row.name), row.id)

    for name in AVAILABILITY_NAMES:
        if name in ids_by_name:
            continue
        availability_id = bind.execute(
            sa.text(
                f"INSERT INTO {availability_table} "
                "(name, database_version_id, ref_uuid) "
                "VALUES (:name, NULL, :ref_uuid) RETURNING id"
            ),
            {"name": name, "ref_uuid": str(uuid4())},
        ).scalar_one()
        bind.execute(
            sa.text(f"INSERT INTO {created_table} (id) VALUES (:id)"),
            {"id": availability_id},
        )
        ids_by_name[name] = availability_id
    return ids_by_name


def upgrade():
    bind = op.get_bind()
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    availability_table = _quoted(SCHEMA_REFDATA, AVAILABILITY_TABLE)
    backup_table = _quoted(SCHEMA_REFDATA, BACKUP_TABLE)
    created_table = _quoted(SCHEMA_REFDATA, CREATED_TABLE)

    op.create_table(
        BACKUP_TABLE,
        sa.Column("profile_id", sa.Integer(), primary_key=True),
        sa.Column("old_availability_id", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_table(
        CREATED_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        schema=SCHEMA_REFDATA,
    )

    profile_rows = bind.execute(
        sa.text(
            f"SELECT profile.id, profile.database_version_id, "
            "profile.id_technology_availability, availability.name "
            f"FROM {profile_table} AS profile "
            f"LEFT JOIN {availability_table} AS availability "
            "ON availability.id = profile.id_technology_availability "
            "ORDER BY profile.id"
        )
    ).all()
    if any(row.database_version_id is None for row in profile_rows):
        unversioned_ids = _ensure_unversioned_availabilities(
            bind, availability_table, created_table
        )
    else:
        unversioned_ids = {}

    availability_rows = bind.execute(
        sa.text(
            f"SELECT id, name, database_version_id FROM {availability_table} "
            "ORDER BY id"
        )
    ).all()
    targets = {}
    for row in availability_rows:
        key = (row.database_version_id, _normalized_name(row.name))
        targets.setdefault(key, []).append(row.id)

    for row in profile_rows:
        normalized_name = _normalized_name(row.name)
        if normalized_name not in AVAILABILITY_NAMES:
            raise RuntimeError(
                "Unsupported technology availability value in equipment-group profile "
                f"{row.id}: {row.name!r}"
            )

        if row.database_version_id is None:
            target_id = unversioned_ids[normalized_name]
        else:
            matching_ids = targets.get((row.database_version_id, normalized_name), [])
            if len(matching_ids) != 1:
                raise RuntimeError(
                    "Expected one availability row for profile "
                    f"{row.id} in version {row.database_version_id}, found {len(matching_ids)}."
                )
            target_id = matching_ids[0]

        if target_id == row.id_technology_availability:
            continue

        bind.execute(
            sa.text(
                f"INSERT INTO {backup_table} (profile_id, old_availability_id) "
                "VALUES (:profile_id, :old_id)"
            ),
            {"profile_id": row.id, "old_id": row.id_technology_availability},
        )
        bind.execute(
            sa.text(
                f"UPDATE {profile_table} SET id_technology_availability = :new_id "
                "WHERE id = :profile_id"
            ),
            {"new_id": target_id, "profile_id": row.id},
        )


def _availability_references(bind, availability_id):
    if bind.dialect.name != "postgresql":
        return False

    references = bind.execute(
        sa.text(
            """
            SELECT child_ns.nspname AS child_schema,
                   child_table.relname AS child_table,
                   child_col.attname AS child_column
            FROM pg_constraint AS fk
            JOIN pg_class AS parent_table ON parent_table.oid = fk.confrelid
            JOIN pg_namespace AS parent_ns ON parent_ns.oid = parent_table.relnamespace
            JOIN pg_class AS child_table ON child_table.oid = fk.conrelid
            JOIN pg_namespace AS child_ns ON child_ns.oid = child_table.relnamespace
            JOIN LATERAL unnest(fk.conkey) WITH ORDINALITY child_key(attnum, position)
              ON true
            JOIN LATERAL unnest(fk.confkey) WITH ORDINALITY parent_key(attnum, position)
              ON parent_key.position = child_key.position
            JOIN pg_attribute AS child_col
              ON child_col.attrelid = child_table.oid
             AND child_col.attnum = child_key.attnum
            JOIN pg_attribute AS parent_col
              ON parent_col.attrelid = parent_table.oid
             AND parent_col.attnum = parent_key.attnum
            WHERE fk.contype = 'f'
              AND cardinality(fk.conkey) = 1
              AND cardinality(fk.confkey) = 1
              AND parent_ns.nspname = :parent_schema
              AND parent_table.relname = :parent_table
              AND parent_col.attname = 'id'
            """
        ),
        {"parent_schema": SCHEMA_REFDATA, "parent_table": AVAILABILITY_TABLE},
    ).all()
    preparer = bind.dialect.identifier_preparer
    for row in references:
        table = _quoted(row.child_schema, row.child_table)
        column = preparer.quote(row.child_column)
        if bind.execute(
            sa.text(f"SELECT 1 FROM {table} WHERE {column} = :id LIMIT 1"),
            {"id": availability_id},
        ).first():
            return True
    return False


def downgrade():
    bind = op.get_bind()
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    availability_table = _quoted(SCHEMA_REFDATA, AVAILABILITY_TABLE)
    backup_table = _quoted(SCHEMA_REFDATA, BACKUP_TABLE)
    created_table = _quoted(SCHEMA_REFDATA, CREATED_TABLE)

    bind.execute(
        sa.text(
            f"UPDATE {profile_table} AS profile "
            "SET id_technology_availability = backup.old_availability_id "
            f"FROM {backup_table} AS backup "
            "WHERE profile.id = backup.profile_id"
        )
    )
    created_ids = bind.execute(
        sa.text(f"SELECT id FROM {created_table} ORDER BY id")
    ).scalars().all()
    for availability_id in created_ids:
        if not _availability_references(bind, availability_id):
            bind.execute(
                sa.text(f"DELETE FROM {availability_table} WHERE id = :id"),
                {"id": availability_id},
            )

    op.drop_table(CREATED_TABLE, schema=SCHEMA_REFDATA)
    op.drop_table(BACKUP_TABLE, schema=SCHEMA_REFDATA)
