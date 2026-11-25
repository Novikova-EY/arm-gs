"""Store editable combined-demand coefficients for planned years."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_POWER_DEMAND

revision = "gs26111601"
down_revision = "gs26111202"
branch_labels = None
depends_on = None

_COLUMNS = {
    "gs_pd_energy_area_demand_params": (
        "combined_on_oes", "combined_on_ees", "combined_on_es",
    ),
    "gs_pd_energy_system_type_demand_params": ("combined_on_ees",),
    "gs_pd_energy_unit_demand_params": (
        "combined_on_oes", "combined_on_ees", "combined_on_es",
    ),
    "gs_pd_energy_zone_demand_params": ("combined_on_ees",),
    "gs_pd_regional_energy_system_demand_params": (
        "combined_on_ez", "combined_on_fo", "combined_on_cz",
    ),
    "gs_pd_synchronous_area_demand_params": ("combined_on_ees",),
    "gs_pd_federal_district_demand_params": ("combined_on_cz",),
    "gs_pd_regional_district_demand_params": (
        "combined_on_oes", "combined_on_ees", "combined_on_es",
        "combined_on_fo", "combined_on_cz",
    ),
}


def upgrade():
    for table, fields in _COLUMNS.items():
        for field in fields:
            op.add_column(
                table,
                sa.Column(f"coeff_k_{field}", sa.Numeric(25, 6), nullable=True),
                schema=SCHEMA_POWER_DEMAND,
            )


def downgrade():
    for table, fields in reversed(list(_COLUMNS.items())):
        for field in reversed(fields):
            op.drop_column(table, f"coeff_k_{field}", schema=SCHEMA_POWER_DEMAND)
