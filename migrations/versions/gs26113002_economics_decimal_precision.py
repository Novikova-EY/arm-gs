"""Preserve imported Excel decimal precision in economics values."""

from alembic import op
import sqlalchemy as sa

from config import SCHEMA_ECONOMICS

revision = "gs26113002"
down_revision = "gs26113001"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("gs_ekp_federal_district_accum_fixed_capital_params", "accumulated_fixed_capital_investment_mln_rub"),
    ("gs_ekp_russia_federation_accum_fixed_capital_params", "accumulated_fixed_capital_investment_mln_rub"),
    ("gs_ekp_federal_district_accum_monetary_income_params", "accum_monetary_income_mln_rub"),
    ("gs_ekp_federal_district_population_params", "population_thousand_persons"),
    ("gs_ekp_federal_district_product_output_params", "accumulated_product_output_mln_rub"),
    ("gs_ekp_russia_federation_product_output_params", "accumulated_product_output_mln_rub"),
)


def upgrade():
    for table, column in _COLUMNS:
        op.alter_column(
            table, column, schema=SCHEMA_ECONOMICS,
            existing_type=sa.Numeric(25, 16), type_=sa.Numeric(), existing_nullable=True,
        )


def downgrade():
    connection = op.get_bind()
    for table, column in _COLUMNS:
        incompatible = connection.execute(sa.text(
            f'SELECT 1 FROM "{SCHEMA_ECONOMICS}"."{table}" '
            f'WHERE "{column}" != round("{column}", 16) '
            f'OR abs("{column}") >= 1000000000 LIMIT 1'
        )).first()
        if incompatible is not None:
            raise ValueError(f"{table}.{column} contains values that do not fit NUMERIC(25, 16).")
    for table, column in _COLUMNS:
        op.alter_column(
            table, column, schema=SCHEMA_ECONOMICS,
            existing_type=sa.Numeric(), type_=sa.Numeric(25, 16), existing_nullable=True,
        )
