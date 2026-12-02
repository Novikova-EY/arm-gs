"""Split equipment-group identity from its technology properties."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from config import SCHEMA_FUE_EM, SCHEMA_FUEL, SCHEMA_REFDATA

revision = "gs26112501"
down_revision = "gs26112403"
branch_labels = None
depends_on = None

GROUP_TABLE = "gs_sys_equipment_groups"
PROFILE_TABLE = "gs_sys_equipment_group_technologies"
ARCHIVE_TABLE = "gs_sys_equipment_group_dedup_archive"


def _quoted(schema, table):
    preparer = op.get_bind().dialect.identifier_preparer
    return f"{preparer.quote(schema)}.{preparer.quote(table)}"


def _create_profile_table():
    op.create_table(
        PROFILE_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_equipment_group_type_id", sa.Integer(), nullable=False),
        sa.Column("equipment_group_type_id", sa.Integer(), nullable=False),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=True),
        sa.Column("id_technology_availability", sa.Integer(), nullable=True),
        sa.Column("tes_technology_subtype", sa.String(length=20), nullable=True),
        sa.Column("tes_type", sa.String(length=20), nullable=True),
        sa.Column("main_fuel_type", sa.String(length=20), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["equipment_group_type_id"],
            [f"{SCHEMA_REFDATA}.{GROUP_TABLE}.id"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["id_technology_availability"],
            [f"{SCHEMA_REFDATA}.gs_sys_technology_availabilities.id"],
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "source_equipment_group_type_id",
            name="uq_egt_source_type",
        ),
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_egt_group",
        PROFILE_TABLE,
        ["equipment_group_type_id"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_egt_availability",
        PROFILE_TABLE,
        ["id_technology_availability"],
        schema=SCHEMA_REFDATA,
    )
    op.create_index(
        "ix_egt_version",
        PROFILE_TABLE,
        ["database_version_id"],
        schema=SCHEMA_REFDATA,
    )


def _fill_referenced_ids(temp_table):
    bind = op.get_bind()
    parent = _quoted(SCHEMA_REFDATA, GROUP_TABLE)
    fk_rows = bind.execute(
        sa.text(
            """
            SELECT child_ns.nspname AS child_schema,
                   child_table.relname AS child_table,
                   child_col.attname AS child_column,
                   cardinality(fk.conkey) AS child_key_count,
                   cardinality(fk.confkey) AS parent_key_count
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
              AND parent_ns.nspname = :parent_schema
              AND parent_table.relname = :parent_table
              AND parent_col.attname = 'id'
            """
        ),
        {"parent_schema": SCHEMA_REFDATA, "parent_table": GROUP_TABLE},
    ).all()

    preparer = bind.dialect.identifier_preparer
    for row in fk_rows:
        if row.child_key_count != 1 or row.parent_key_count != 1:
            raise RuntimeError(
                "Equipment-group cleanup refused: a composite foreign key references the table."
            )
        child = _quoted(row.child_schema, row.child_table)
        column = preparer.quote(row.child_column)
        bind.execute(
            sa.text(
                f"INSERT INTO {temp_table} (id) "
                f"SELECT DISTINCT {column} FROM {child} WHERE {column} IS NOT NULL "
                "ON CONFLICT (id) DO NOTHING"
            )
        )

    # Also protect Fuel references stored as integer or UUID columns without a
    # declared FK. Such columns occur in older imported Fuel datasets.
    candidate_rows = bind.execute(
        sa.text(
            """
            SELECT table_ns.nspname AS table_schema,
                   table_row.relname AS table_name,
                   column_row.attname AS column_name,
                   type_row.typcategory AS type_category,
                   format_type(column_row.atttypid, column_row.atttypmod) AS type_name
            FROM pg_class AS table_row
            JOIN pg_namespace AS table_ns ON table_ns.oid = table_row.relnamespace
            JOIN pg_attribute AS column_row ON column_row.attrelid = table_row.oid
            JOIN pg_type AS type_row ON type_row.oid = column_row.atttypid
            WHERE table_row.relkind IN ('r', 'p')
              AND table_ns.nspname = ANY(:fuel_schemas)
              AND column_row.attnum > 0
              AND NOT column_row.attisdropped
              AND lower(column_row.attname) LIKE '%equipment_group%'
              AND (
                    lower(column_row.attname) LIKE '%_id'
                 OR lower(column_row.attname) LIKE '%uuid%'
              )
            """
        ),
        {"fuel_schemas": [SCHEMA_FUEL, SCHEMA_FUE_EM]},
    ).all()
    for row in candidate_rows:
        child = _quoted(row.table_schema, row.table_name)
        column = preparer.quote(row.column_name)
        if row.type_category == "N" or row.type_name in ("integer", "bigint", "smallint"):
            bind.execute(
                sa.text(
                    f"INSERT INTO {temp_table} (id) "
                    f"SELECT DISTINCT group_row.id FROM {parent} AS group_row "
                    f"JOIN {child} AS child ON child.{column}::text = group_row.id::text "
                    "ON CONFLICT (id) DO NOTHING"
                )
            )
        elif "char" in row.type_name or "text" in row.type_name or row.type_name == "uuid":
            bind.execute(
                sa.text(
                    f"INSERT INTO {temp_table} (id) "
                    f"SELECT DISTINCT group_row.id FROM {parent} AS group_row "
                    f"JOIN {child} AS child ON child.{column}::text = group_row.ref_uuid::text "
                    "ON CONFLICT (id) DO NOTHING"
                )
            )


def _copy_profiles_and_deduplicate():
    bind = op.get_bind()
    group_table = _quoted(SCHEMA_REFDATA, GROUP_TABLE)
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    temp_refs = "_equipment_group_referenced_ids"
    temp_archive = _quoted(SCHEMA_REFDATA, ARCHIVE_TABLE)

    bind.execute(sa.text(f"CREATE TEMP TABLE {temp_refs} (id integer PRIMARY KEY) ON COMMIT DROP"))
    _fill_referenced_ids(temp_refs)

    # Store complete removed rows to make downgrade lossless.
    op.create_table(
        ARCHIVE_TABLE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("row_data", JSONB(), nullable=False),
        schema=SCHEMA_REFDATA,
    )
    bind.execute(
        sa.text(
            f"""
            CREATE TEMP TABLE _equipment_group_canonical_map ON COMMIT DROP AS
            SELECT id AS source_id,
                   first_value(id) OVER (
                       PARTITION BY name, COALESCE(id_station_type, 0),
                                    COALESCE(database_version_id, 0)
                       ORDER BY id
                   ) AS canonical_id,
                   row_number() OVER (
                       PARTITION BY name, COALESCE(id_station_type, 0),
                                    COALESCE(database_version_id, 0)
                       ORDER BY id
                   ) AS duplicate_number
            FROM {group_table}
            WHERE id > 0
            """
        )
    )

    bind.execute(
        sa.text(
            f"""
            INSERT INTO {profile_table} (
                source_equipment_group_type_id,
                equipment_group_type_id,
                database_version_id,
                display_order,
                id_technology_availability,
                tes_technology_subtype,
                tes_type,
                main_fuel_type,
                version,
                created_by,
                modified_by,
                created_at,
                updated_at
            )
            SELECT group_row.id,
                   COALESCE(canonical_map.canonical_id, group_row.id),
                   group_row.database_version_id,
                   group_row.display_order,
                   group_row.id_technology_availability,
                   group_row.tes_technology_subtype,
                   group_row.tes_type,
                   group_row.main_fuel_type,
                   1,
                   group_row.created_by,
                   group_row.modified_by,
                   group_row.created_at,
                   group_row.updated_at
            FROM {group_table} AS group_row
            LEFT JOIN _equipment_group_canonical_map AS canonical_map
              ON canonical_map.source_id = group_row.id
            """
        )
    )

    bind.execute(
        sa.text(
            f"""
            UPDATE {group_table} AS duplicate
            SET canonical_equipment_group_id = canonical_map.canonical_id
            FROM _equipment_group_canonical_map AS canonical_map
            JOIN {temp_refs} AS referenced ON referenced.id = canonical_map.source_id
            WHERE duplicate.id = canonical_map.source_id
              AND canonical_map.duplicate_number > 1
            """
        )
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {temp_archive} (id, row_data)
            SELECT duplicate.id, to_jsonb(duplicate)
            FROM {group_table} AS duplicate
            JOIN _equipment_group_canonical_map AS canonical_map
              ON canonical_map.source_id = duplicate.id
            LEFT JOIN {temp_refs} AS referenced ON referenced.id = duplicate.id
            WHERE canonical_map.duplicate_number > 1
              AND referenced.id IS NULL
            """
        )
    )
    bind.execute(
        sa.text(
            f"""
            DELETE FROM {group_table} AS duplicate
            USING _equipment_group_canonical_map AS canonical_map
            WHERE duplicate.id = canonical_map.source_id
              AND canonical_map.duplicate_number > 1
              AND NOT EXISTS (
                  SELECT 1 FROM {temp_refs} AS referenced
                  WHERE referenced.id = duplicate.id
              )
            """
        )
    )


def upgrade():
    group_table = _quoted(SCHEMA_REFDATA, GROUP_TABLE)
    op.add_column(
        GROUP_TABLE,
        sa.Column("canonical_equipment_group_id", sa.Integer(), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_foreign_key(
        "gs_equipment_groups_canonical_group_fkey",
        GROUP_TABLE,
        GROUP_TABLE,
        ["canonical_equipment_group_id"],
        ["id"],
        source_schema=SCHEMA_REFDATA,
        referent_schema=SCHEMA_REFDATA,
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_gs_sys_equipment_groups_canonical_equipment_group_id",
        GROUP_TABLE,
        ["canonical_equipment_group_id"],
        schema=SCHEMA_REFDATA,
    )
    _create_profile_table()
    _copy_profiles_and_deduplicate()

    inspector = sa.inspect(op.get_bind())
    for index in inspector.get_indexes(GROUP_TABLE, schema=SCHEMA_REFDATA):
        if index.get("name") == "uq_gs_sys_equipment_groups_name_station_fuel_version":
            op.drop_index(index["name"], table_name=GROUP_TABLE, schema=SCHEMA_REFDATA)

    for column_name in (
        "display_order",
        "id_technology_availability",
        "tes_technology_subtype",
        "tes_type",
        "main_fuel_type",
    ):
        op.drop_column(GROUP_TABLE, column_name, schema=SCHEMA_REFDATA)

    op.create_index(
        "uq_gs_sys_equipment_groups_name_station_version",
        GROUP_TABLE,
        ["name", sa.text("COALESCE(id_station_type, 0)"), sa.text("COALESCE(database_version_id, 0)")],
        unique=True,
        schema=SCHEMA_REFDATA,
        postgresql_where=sa.text("canonical_equipment_group_id IS NULL"),
    )
    availability = _quoted(SCHEMA_REFDATA, "gs_sys_technology_availabilities")
    op.execute(
        sa.text(
            f"UPDATE {availability} SET name = '–' "
            "WHERE lower(trim(name)) IN ('не указано', 'не указана')"
        )
    )
    op.execute(
        sa.text(
            f"""
            UPDATE {_quoted(SCHEMA_REFDATA, PROFILE_TABLE)} AS profile
            SET id_technology_availability = availability.id
            FROM {availability} AS availability
            WHERE profile.id_technology_availability IS NULL
              AND availability.name = '–'
              AND availability.database_version_id
                    IS NOT DISTINCT FROM profile.database_version_id
            """
        )
    )


def downgrade():
    bind = op.get_bind()
    group_table = _quoted(SCHEMA_REFDATA, GROUP_TABLE)
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    archive_table = _quoted(SCHEMA_REFDATA, ARCHIVE_TABLE)
    op.drop_index(
        "uq_gs_sys_equipment_groups_name_station_version",
        table_name=GROUP_TABLE,
        schema=SCHEMA_REFDATA,
    )
    for column_name, column_type in (
        ("display_order", sa.Integer()),
        ("id_technology_availability", sa.Integer()),
        ("tes_technology_subtype", sa.String(length=20)),
        ("tes_type", sa.String(length=20)),
        ("main_fuel_type", sa.String(length=20)),
    ):
        op.add_column(
            GROUP_TABLE,
            sa.Column(column_name, column_type, nullable=True),
            schema=SCHEMA_REFDATA,
        )

    bind.execute(
        sa.text(
            f"""
            UPDATE {group_table} AS group_row
            SET display_order = profile.display_order,
                id_technology_availability = profile.id_technology_availability,
                tes_technology_subtype = profile.tes_technology_subtype,
                tes_type = profile.tes_type,
                main_fuel_type = profile.main_fuel_type
            FROM {profile_table} AS profile
            WHERE profile.source_equipment_group_type_id = group_row.id
            """
        )
    )
    bind.execute(
        sa.text(
            f"""
            INSERT INTO {group_table}
            SELECT (jsonb_populate_record(NULL::{group_table}, archive.row_data)).*
            FROM {archive_table} AS archive
            ORDER BY archive.id
            """
        )
    )
    op.execute(
        sa.text(
            f"UPDATE {_quoted(SCHEMA_REFDATA, 'gs_sys_technology_availabilities')} "
            "SET name = 'не указано' WHERE name = '–'"
        )
    )
    op.drop_table(ARCHIVE_TABLE, schema=SCHEMA_REFDATA)
    op.drop_table(PROFILE_TABLE, schema=SCHEMA_REFDATA)
    op.drop_constraint(
        "gs_equipment_groups_canonical_group_fkey",
        GROUP_TABLE,
        schema=SCHEMA_REFDATA,
        type_="foreignkey",
    )
    op.drop_index(
        "ix_gs_sys_equipment_groups_canonical_equipment_group_id",
        table_name=GROUP_TABLE,
        schema=SCHEMA_REFDATA,
    )
    op.drop_column(GROUP_TABLE, "canonical_equipment_group_id", schema=SCHEMA_REFDATA)
    op.create_index(
        "uq_gs_sys_equipment_groups_name_station_fuel_version",
        GROUP_TABLE,
        [
            "name",
            sa.text("COALESCE(id_station_type, 0)"),
            sa.text("COALESCE(NULLIF(main_fuel_type, ''), '')"),
            sa.text("COALESCE(database_version_id, 0)"),
        ],
        unique=True,
        schema=SCHEMA_REFDATA,
    )
