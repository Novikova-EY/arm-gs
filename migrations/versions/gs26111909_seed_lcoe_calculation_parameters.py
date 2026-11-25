"""Seed LCOE calculation parameter cells for every database version."""
import json
from pathlib import Path

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26111909"
down_revision = "gs26111908"
branch_labels = None
depends_on = None

_TABLE_NAME = "gs_gen_lcoe_calculation_parameters"
_UNIQUE_CONSTRAINT = "uq_gen_lcoe_calculation_parameter_cell_version"
_BATCH_SIZE = 500


def _load_default_cells():
    data_path = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "generation"
        / "data"
        / "lcoe_calculation_parameters.json"
    )
    with data_path.open(encoding="utf-8") as data_file:
        parameters = json.load(data_file)

    columns = [str(column["key"]) for column in parameters["columns"]]
    cells = []
    for row in parameters["rows"]:
        if row.get("type") == "section":
            continue
        for column in columns:
            value = row["values"].get(column, "")
            cells.append(
                {
                    "source_row": int(row["key"]),
                    "source_column": int(column),
                    "value": "" if value is None else str(value),
                }
            )
    return cells


def _rows_for_versions(cells, version_ids):
    return [
        {**cell, "database_version_id": version_id}
        for version_id in version_ids
        for cell in cells
    ]


def upgrade():
    bind = op.get_bind()
    version_table = f"{SCHEMA_REFDATA}.gs_sys_database_versions"
    version_ids = bind.execute(sa.text(f"SELECT id FROM {version_table}")).scalars().all()
    if not version_ids:
        return

    cells = _load_default_cells()
    target = sa.table(
        _TABLE_NAME,
        sa.column("source_row", sa.Integer()),
        sa.column("source_column", sa.Integer()),
        sa.column("database_version_id", sa.Integer()),
        sa.column("value", sa.Text()),
        schema=SCHEMA_GENERATION,
    )
    statement = pg_insert(target).on_conflict_do_nothing(constraint=_UNIQUE_CONSTRAINT)

    for version_id in version_ids:
        version_rows = _rows_for_versions(cells, (version_id,))
        for start in range(0, len(version_rows), _BATCH_SIZE):
            bind.execute(statement, version_rows[start : start + _BATCH_SIZE])


def downgrade():
    # Keep persisted values and user edits intact when rolling back this data migration.
    pass
