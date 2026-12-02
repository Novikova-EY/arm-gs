"""Remove unversioned equipment-group profiles and lookup values."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_REFDATA

revision = "gs26112503"
down_revision = "gs26112502"
branch_labels = None
depends_on = None

PROFILE_TABLE = "gs_sys_equipment_group_technologies"
AVAILABILITY_TABLE = "gs_sys_technology_availabilities"
PROFILE_ARCHIVE = "gs_sys_egt_unversioned_profile_archive"
AVAILABILITY_ARCHIVE = "gs_sys_egt_unversioned_availability_archive"

PROFILE_COLUMNS = (
    "id",
    "source_equipment_group_type_id",
    "equipment_group_type_id",
    "database_version_id",
    "display_order",
    "id_technology_availability",
    "tes_technology_subtype",
    "tes_type",
    "main_fuel_type",
    "version",
    "created_by",
    "modified_by",
    "created_at",
    "updated_at",
)
AVAILABILITY_COLUMNS = (
    "id",
    "name",
    "created_at",
    "updated_at",
    "database_version_id",
    "created_by",
    "modified_by",
    "version",
    "ref_uuid",
)


def _quoted(schema, table):
    preparer = op.get_bind().dialect.identifier_preparer
    return f"{preparer.quote(schema)}.{preparer.quote(table)}"


def _column_list(columns):
    preparer = op.get_bind().dialect.identifier_preparer
    return ", ".join(preparer.quote(column) for column in columns)


def _assert_no_external_availability_references(bind, availability_ids):
    if bind.dialect.name != "postgresql" or not availability_ids:
        return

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
        if row.child_schema == SCHEMA_REFDATA and row.child_table == PROFILE_TABLE:
            continue
        child_table = _quoted(row.child_schema, row.child_table)
        child_column = preparer.quote(row.child_column)
        if bind.execute(
            sa.text(
                f"SELECT 1 FROM {child_table} "
                f"WHERE {child_column} = ANY(:availability_ids) LIMIT 1"
            ),
            {"availability_ids": availability_ids},
        ).first():
            raise RuntimeError(
                "Cannot remove unversioned technology-availability values: "
                f"they are referenced by {row.child_schema}.{row.child_table}."
            )


def upgrade():
    bind = op.get_bind()
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    availability_table = _quoted(SCHEMA_REFDATA, AVAILABILITY_TABLE)
    profile_archive = _quoted(SCHEMA_REFDATA, PROFILE_ARCHIVE)
    availability_archive = _quoted(SCHEMA_REFDATA, AVAILABILITY_ARCHIVE)

    op.create_table(
        PROFILE_ARCHIVE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_equipment_group_type_id", sa.Integer(), nullable=True),
        sa.Column("equipment_group_type_id", sa.Integer(), nullable=True),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("display_order", sa.Integer(), nullable=True),
        sa.Column("id_technology_availability", sa.Integer(), nullable=True),
        sa.Column("tes_technology_subtype", sa.String(length=20), nullable=True),
        sa.Column("tes_type", sa.String(length=20), nullable=True),
        sa.Column("main_fuel_type", sa.String(length=20), nullable=True),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA_REFDATA,
    )
    op.create_table(
        AVAILABILITY_ARCHIVE,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("database_version_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("version", sa.Integer(), nullable=True),
        sa.Column("ref_uuid", sa.String(length=36), nullable=True),
        schema=SCHEMA_REFDATA,
    )

    availability_ids = bind.execute(
        sa.text(
            f"SELECT id FROM {availability_table} "
            "WHERE database_version_id IS NULL ORDER BY id"
        )
    ).scalars().all()
    _assert_no_external_availability_references(bind, availability_ids)

    profile_columns = _column_list(PROFILE_COLUMNS)
    availability_columns = _column_list(AVAILABILITY_COLUMNS)
    bind.execute(
        sa.text(
            f"INSERT INTO {profile_archive} ({profile_columns}) "
            f"SELECT {profile_columns} FROM {profile_table} "
            "WHERE database_version_id IS NULL"
        )
    )
    bind.execute(
        sa.text(
            f"INSERT INTO {availability_archive} ({availability_columns}) "
            f"SELECT {availability_columns} FROM {availability_table} "
            "WHERE database_version_id IS NULL"
        )
    )
    bind.execute(
        sa.text(f"DELETE FROM {profile_table} WHERE database_version_id IS NULL")
    )
    bind.execute(
        sa.text(f"DELETE FROM {availability_table} WHERE database_version_id IS NULL")
    )


def downgrade():
    bind = op.get_bind()
    profile_table = _quoted(SCHEMA_REFDATA, PROFILE_TABLE)
    availability_table = _quoted(SCHEMA_REFDATA, AVAILABILITY_TABLE)
    profile_archive = _quoted(SCHEMA_REFDATA, PROFILE_ARCHIVE)
    availability_archive = _quoted(SCHEMA_REFDATA, AVAILABILITY_ARCHIVE)

    availability_columns = _column_list(AVAILABILITY_COLUMNS)
    profile_columns = _column_list(PROFILE_COLUMNS)
    bind.execute(
        sa.text(
            f"INSERT INTO {availability_table} ({availability_columns}) "
            f"SELECT {availability_columns} FROM {availability_archive} ORDER BY id"
        )
    )
    bind.execute(
        sa.text(
            f"INSERT INTO {profile_table} ({profile_columns}) "
            f"SELECT {profile_columns} FROM {profile_archive} ORDER BY id"
        )
    )

    op.drop_table(AVAILABILITY_ARCHIVE, schema=SCHEMA_REFDATA)
    op.drop_table(PROFILE_ARCHIVE, schema=SCHEMA_REFDATA)
