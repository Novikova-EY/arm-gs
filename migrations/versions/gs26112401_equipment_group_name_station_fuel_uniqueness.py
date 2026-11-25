"""Safely merge duplicate equipment groups and scope their uniqueness."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26112401"
down_revision = "gs26112305"
branch_labels = None
depends_on = None

TABLE = "gs_sys_equipment_groups"
NEW_CONSTRAINT = "uq_gs_sys_equipment_groups_name_station_fuel_version"
LEGACY_CONSTRAINT = "gs_sys_equipment_groups_name_key"


def _drop_name_only_uniqueness():
    inspector = sa.inspect(op.get_bind())
    constraints = inspector.get_unique_constraints(TABLE, schema=SCHEMA_REFDATA)
    constraint_names = set()

    for constraint in constraints:
        name = constraint.get("name")
        columns = constraint.get("column_names") or []
        if name:
            constraint_names.add(name)
        if columns == ["name"] and name:
            op.drop_constraint(name, TABLE, schema=SCHEMA_REFDATA, type_="unique")

    for index in inspector.get_indexes(TABLE, schema=SCHEMA_REFDATA):
        columns = index.get("column_names") or []
        name = index.get("name")
        if (
            index.get("unique")
            and columns == ["name"]
            and name not in constraint_names
            and not index.get("duplicates_constraint")
        ):
            op.drop_index(name, table_name=TABLE, schema=SCHEMA_REFDATA)


def _deduplicate_equipment_groups():
    bind = op.get_bind()
    target = f'"{SCHEMA_REFDATA}"."{TABLE}"'
    duplicate_map = "_equipment_group_duplicate_map"

    bind.execute(
        sa.text(
            f"""
            CREATE TEMP TABLE {duplicate_map} ON COMMIT DROP AS
            WITH ranked AS (
                SELECT
                    id,
                    first_value(id) OVER (
                        PARTITION BY
                            name,
                            COALESCE(id_station_type, 0),
                            COALESCE(NULLIF(main_fuel_type, ''), ''),
                            COALESCE(database_version_id, 0)
                        ORDER BY id
                    ) AS keep_id,
                    row_number() OVER (
                        PARTITION BY
                            name,
                            COALESCE(id_station_type, 0),
                            COALESCE(NULLIF(main_fuel_type, ''), ''),
                            COALESCE(database_version_id, 0)
                        ORDER BY id
                    ) AS duplicate_number
                FROM {target}
            )
            SELECT id AS duplicate_id, keep_id
            FROM ranked
            WHERE duplicate_number > 1
            """
        )
    )
    duplicate_count = bind.execute(
        sa.text(f"SELECT count(*) FROM {duplicate_map}")
    ).scalar_one()
    if not duplicate_count:
        return

    conflicting_group = bind.execute(
        sa.text(
            f"""
            SELECT duplicate.id, keeper.id
            FROM {target} AS duplicate
            JOIN {duplicate_map} AS duplicate_map
                ON duplicate.id = duplicate_map.duplicate_id
            JOIN {target} AS keeper
                ON keeper.id = duplicate_map.keep_id
            WHERE
                (to_jsonb(duplicate) - ARRAY[
                    'id', 'version', 'id_station_type', 'main_fuel_type',
                    'database_version_id', 'id_technology_availability',
                    'updated_at', 'modified_by'
                ]) IS DISTINCT FROM
                (to_jsonb(keeper) - ARRAY[
                    'id', 'version', 'id_station_type', 'main_fuel_type',
                    'database_version_id', 'id_technology_availability',
                    'updated_at', 'modified_by'
                ])
                OR (
                    duplicate.id_technology_availability IS NOT NULL
                    AND keeper.id_technology_availability IS NOT NULL
                    AND duplicate.id_technology_availability
                        <> keeper.id_technology_availability
                )
            LIMIT 1
            """
        )
    ).first()
    if conflicting_group:
        raise RuntimeError(
            "Cannot safely merge duplicate equipment groups with conflicting data: "
            f"ids {conflicting_group[0]} and {conflicting_group[1]}."
        )

    foreign_keys = bind.execute(
        sa.text(
            """
            SELECT DISTINCT
                child_namespace.nspname AS child_schema,
                child_table.relname AS child_table,
                child_column.attname AS child_column,
                cardinality(constraint_row.conkey) AS child_key_count,
                cardinality(constraint_row.confkey) AS parent_key_count
            FROM pg_constraint AS constraint_row
            JOIN pg_class AS child_table
                ON child_table.oid = constraint_row.conrelid
            JOIN pg_namespace AS child_namespace
                ON child_namespace.oid = child_table.relnamespace
            JOIN LATERAL unnest(constraint_row.conkey) WITH ORDINALITY
                AS child_key(attribute_number, key_position) ON true
            JOIN LATERAL unnest(constraint_row.confkey) WITH ORDINALITY
                AS parent_key(attribute_number, key_position)
                ON parent_key.key_position = child_key.key_position
            JOIN pg_attribute AS child_column
                ON child_column.attrelid = child_table.oid
                AND child_column.attnum = child_key.attribute_number
            JOIN pg_class AS parent_table
                ON parent_table.oid = constraint_row.confrelid
            JOIN pg_namespace AS parent_namespace
                ON parent_namespace.oid = parent_table.relnamespace
            JOIN pg_attribute AS parent_column
                ON parent_column.attrelid = parent_table.oid
                AND parent_column.attnum = parent_key.attribute_number
            WHERE constraint_row.contype = 'f'
                AND parent_namespace.nspname = :parent_schema
                AND parent_table.relname = :parent_table
                AND parent_column.attname = 'id'
            """
        ),
        {"parent_schema": SCHEMA_REFDATA, "parent_table": TABLE},
    ).all()

    preparer = bind.dialect.identifier_preparer
    for foreign_key in foreign_keys:
        if foreign_key.child_key_count != 1 or foreign_key.parent_key_count != 1:
            raise RuntimeError(
                "Cannot safely merge equipment groups referenced by a composite foreign key."
            )

        child_table = (
            f"{preparer.quote(foreign_key.child_schema)}."
            f"{preparer.quote(foreign_key.child_table)}"
        )
        child_column = preparer.quote(foreign_key.child_column)
        bind.execute(
            sa.text(
                f"UPDATE {child_table} AS child "
                f"SET {child_column} = duplicate_map.keep_id "
                f"FROM {duplicate_map} AS duplicate_map "
                f"WHERE child.{child_column} = duplicate_map.duplicate_id"
            )
        )

    bind.execute(
        sa.text(
            f"""
            WITH merged AS (
                SELECT
                    duplicate_map.keep_id,
                    max(group_row.version) AS max_version,
                    max(group_row.updated_at) AS latest_updated_at,
                    max(group_row.id_technology_availability) AS availability_id,
                    (array_agg(
                        group_row.modified_by
                        ORDER BY group_row.updated_at DESC NULLS LAST, group_row.id DESC
                    ))[1] AS latest_modified_by
                FROM {target} AS group_row
                JOIN (
                    SELECT duplicate_id AS group_id, keep_id FROM {duplicate_map}
                    UNION ALL
                    SELECT keep_id AS group_id, keep_id FROM {duplicate_map}
                ) AS duplicate_map
                    ON duplicate_map.group_id = group_row.id
                GROUP BY duplicate_map.keep_id
            )
            UPDATE {target} AS keeper
            SET
                id_technology_availability = COALESCE(
                    keeper.id_technology_availability,
                    merged.availability_id
                ),
                version = merged.max_version,
                updated_at = merged.latest_updated_at,
                modified_by = merged.latest_modified_by
            FROM merged
            WHERE keeper.id = merged.keep_id
            """
        )
    )
    deleted_count = bind.execute(
        sa.text(
            f"DELETE FROM {target} AS group_row "
            f"USING {duplicate_map} AS duplicate_map "
            "WHERE group_row.id = duplicate_map.duplicate_id"
        )
    ).rowcount
    if deleted_count != duplicate_count:
        raise RuntimeError(
            "The number of removed duplicate equipment groups did not match the preflight count."
        )


def upgrade():
    _drop_name_only_uniqueness()
    _deduplicate_equipment_groups()
    op.execute(
        sa.text(
            f"CREATE UNIQUE INDEX {NEW_CONSTRAINT} "
            f"ON {SCHEMA_REFDATA}.{TABLE} "
            "(name, COALESCE(id_station_type, 0), "
            "COALESCE(NULLIF(main_fuel_type, ''), ''), "
            "COALESCE(database_version_id, 0))"
        )
    )


def downgrade():
    duplicates = op.get_bind().execute(
        sa.text(
            f"SELECT name FROM {SCHEMA_REFDATA}.{TABLE} "
            "GROUP BY name HAVING count(*) > 1 LIMIT 1"
        )
    ).first()
    if duplicates:
        raise RuntimeError(
            "Cannot restore equipment-group name-only uniqueness while duplicate names exist."
        )

    op.drop_index(NEW_CONSTRAINT, table_name=TABLE, schema=SCHEMA_REFDATA)
    op.create_unique_constraint(
        LEGACY_CONSTRAINT,
        TABLE,
        ["name"],
        schema=SCHEMA_REFDATA,
    )
