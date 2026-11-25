"""Seed LCOE modernization and emissions parameters for each database version."""
import json
from pathlib import Path

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert

from config import SCHEMA_GENERATION, SCHEMA_REFDATA

revision = "gs26112403"
down_revision = "gs26112402"
branch_labels = None
depends_on = None

_TABLE_NAME = "gs_gen_lcoe_calculation_parameters"
_PARAMETER_KEYS = {"1039", "1040", "2055", "2056"}
_BATCH_SIZE = 500


def _load_default_cells():
    data_directory = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "generation"
        / "data"
    )
    cells = []
    for filename in (
        "lcoe_calculation_parameters.json",
        "lcoe_modernization_calculation_parameters.json",
    ):
        with (data_directory / filename).open(encoding="utf-8") as data_file:
            parameters = json.load(data_file)

        columns = [str(column["key"]) for column in parameters["columns"]]
        for row in parameters["rows"]:
            if str(row["key"]) not in _PARAMETER_KEYS:
                continue
            for column in columns:
                value = row["values"].get(column, "")
                cells.append({
                    "source_row": int(row["key"]),
                    "source_column": int(column),
                    "value": "" if value is None else str(value),
                })

    if {str(cell["source_row"]) for cell in cells} != _PARAMETER_KEYS:
        raise RuntimeError("The LCOE modernization and emissions parameter rows are missing from their defaults.")
    return cells


def upgrade():
    bind = op.get_bind()
    version_table = f"{SCHEMA_REFDATA}.gs_sys_database_versions"
    version_ids = bind.execute(sa.text(f"SELECT id FROM {version_table}")).scalars().all()
    if not version_ids:
        return

    target = sa.table(
        _TABLE_NAME,
        sa.column("source_row", sa.Integer()),
        sa.column("source_column", sa.Integer()),
        sa.column("database_version_id", sa.Integer()),
        sa.column("value", sa.Text()),
        schema=SCHEMA_GENERATION,
    )
    statement = pg_insert(target).on_conflict_do_nothing()
    cells = _load_default_cells()

    for version_id in version_ids:
        version_rows = [
            {**cell, "database_version_id": version_id}
            for cell in cells
        ]
        for start in range(0, len(version_rows), _BATCH_SIZE):
            bind.execute(statement, version_rows[start : start + _BATCH_SIZE])


def downgrade():
    # Keep saved parameter values intact when rolling back this data migration.
    pass
