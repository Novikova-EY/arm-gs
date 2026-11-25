"""Move territory matrices and technologies into calculation-scoped data."""
from alembic import op
import sqlalchemy as sa

from config import SCHEMA_RATIONAL_STRUCTURE, SCHEMA_REFDATA

revision = "gs26111702"
down_revision = "gs26111701"
branch_labels = None
depends_on = None

TECHNOLOGY_FIELDS = (
    "unit_power", "minimum_power", "capacity_factor_1", "capacity_factor_2",
    "capacity_factor_3", "capacity_factor_4", "standard_deviation", "capital_cost",
    "modernization_cost", "fuel_cost_winter", "fuel_cost_summer", "fixed_cost",
    "transmission_cost", "outage_probability_winter", "outage_probability_summer",
    "co2_per_fuel", "co2_per_energy", "quantity_min", "quantity_mod", "quantity_max",
)


def _backfill(bind):
    metadata = sa.MetaData()
    calculations = sa.Table("gs_rs_calculations", metadata, schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)
    technology = sa.Table("gs_rs_territory_technologies", metadata,
                          schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)
    sections = sa.Table("gs_rs_territory_transfer_sections", metadata,
                        schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)
    energy_zones = sa.Table("gs_sys_energy_zones", metadata, schema=SCHEMA_REFDATA, autoload_with=bind)
    calculation_technologies = sa.Table("gs_rs_calculation_technologies", metadata,
                                        schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)
    transfer_sections = sa.Table("gs_rs_calculation_transfer_sections", metadata,
                                 schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)
    transfer_cells = sa.Table("gs_rs_calculation_transfer_cells", metadata,
                              schema=SCHEMA_RATIONAL_STRUCTURE, autoload_with=bind)

    versions = set(bind.execute(sa.select(technology.c.database_version_id)).scalars())
    versions.update(bind.execute(sa.select(sections.c.database_version_id)).scalars())
    for version_id in versions:
        technologies = list(bind.execute(
            sa.select(technology).where(technology.c.database_version_id == version_id)
            .order_by(technology.c.source_row, technology.c.id)
        ).mappings())
        source_sections = list(bind.execute(
            sa.select(sections).where(sections.c.database_version_id == version_id)
            .order_by(sections.c.source_row, sections.c.id)
        ).mappings())
        if not technologies and not source_sections:
            continue

        calculation_ids = list(bind.execute(
            sa.select(calculations.c.id).where(calculations.c.database_version_id == version_id)
            .order_by(calculations.c.number)
        ).scalars())
        if not calculation_ids:
            next_number = bind.execute(
                sa.select(sa.func.max(calculations.c.number)).where(
                    calculations.c.database_version_id == version_id
                )
            ).scalar_one_or_none() or 0
            calculation_id = bind.execute(calculations.insert().values(
                number=next_number + 1,
                calculation_date=sa.func.current_date(),
                database_version_id=version_id,
            ).returning(calculations.c.id)).scalar_one()
            calculation_ids = [calculation_id]

        zone_ids = {
            str(number).strip(): zone_id
            for zone_id, number in bind.execute(sa.select(energy_zones.c.id, energy_zones.c.number).where(
                energy_zones.c.database_version_id == version_id
            ))
        }
        for calculation_id in calculation_ids:
            for row in technologies:
                numeric_values = {field: row[field] for field in TECHNOLOGY_FIELDS}
                bind.execute(calculation_technologies.insert().values(
                    calculation_id=calculation_id,
                    energy_zone_id=row.energy_zone_id,
                    name=row.name,
                    technology_number=row.technology_number,
                    technology_type_id=row.technology_type_id,
                    equipment_group_type_id=row.equipment_group_type_id,
                    fuel_category=row.fuel_category,
                    source_row=row.source_row,
                    numeric_values=numeric_values,
                    created_by=row.created_by,
                    modified_by=row.modified_by,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                ))
            for row in source_sections:
                section_id = bind.execute(transfer_sections.insert().values(
                    calculation_id=calculation_id,
                    name=row.name,
                    source_row=row.source_row,
                    forward_limit=row.forward_limit,
                    reverse_limit=row.reverse_limit,
                    created_by=row.created_by,
                    modified_by=row.modified_by,
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                ).returning(transfer_sections.c.id)).scalar_one()
                for zone_number, membership in (row.zone_membership or {}).items():
                    zone_id = zone_ids.get(str(zone_number).strip())
                    if zone_id is None:
                        raise RuntimeError(
                            f"Не найдена энергозона {zone_number!r} версии БД {version_id} "
                            f"при переносе сечения {row.name!r}."
                        )
                    bind.execute(transfer_cells.insert().values(
                        section_id=section_id,
                        energy_zone_id=zone_id,
                        membership=int(membership),
                        created_by=row.created_by,
                        modified_by=row.modified_by,
                        created_at=row.created_at,
                        updated_at=row.updated_at,
                    ))


def upgrade():
    op.create_table(
        "gs_rs_calculation_transfer_sections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("calculation_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("forward_limit", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("reverse_limit", sa.Numeric(precision=24, scale=10), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["calculation_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id"],
            name="fk_rs_calculation_transfer_section_calculation", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("calculation_id", "name", name="uq_rs_calculation_transfer_section"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_transfer_sections_calculation_id",
        "gs_rs_calculation_transfer_sections", ["calculation_id"], schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_table(
        "gs_rs_calculation_transfer_cells",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("section_id", sa.Integer(), nullable=False),
        sa.Column("energy_zone_id", sa.Integer(), nullable=False),
        sa.Column("membership", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["section_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculation_transfer_sections.id"],
            name="fk_rs_calculation_transfer_cell_section", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["energy_zone_id"], [f"{SCHEMA_REFDATA}.gs_sys_energy_zones.id"],
            name="fk_rs_calculation_transfer_cell_energy_zone", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("section_id", "energy_zone_id", name="uq_rs_calculation_transfer_cell_zone"),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_transfer_cells_section_id",
        "gs_rs_calculation_transfer_cells", ["section_id"], schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_transfer_cells_energy_zone_id",
        "gs_rs_calculation_transfer_cells", ["energy_zone_id"], schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_table(
        "gs_rs_calculation_technologies",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("calculation_id", sa.Integer(), nullable=False),
        sa.Column("energy_zone_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("technology_number", sa.Integer(), nullable=False),
        sa.Column("technology_type_id", sa.Integer(), nullable=True),
        sa.Column("equipment_group_type_id", sa.Integer(), nullable=True),
        sa.Column("fuel_category", sa.String(length=10), nullable=True),
        sa.Column("source_row", sa.Integer(), nullable=False),
        sa.Column("numeric_values", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.String(length=255), nullable=True),
        sa.Column("modified_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["calculation_id"], [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id"],
            name="fk_rs_calculation_technology_calculation", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["energy_zone_id"], [f"{SCHEMA_REFDATA}.gs_sys_energy_zones.id"],
            name="fk_rs_calculation_technology_energy_zone", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["technology_type_id"], [f"{SCHEMA_REFDATA}.gs_sys_technology_types.id"],
            name="fk_rs_calculation_technology_type", ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["equipment_group_type_id"], [f"{SCHEMA_REFDATA}.gs_sys_equipment_groups.id"],
            name="fk_rs_calculation_technology_equipment_group", ondelete="SET NULL",
        ),
        sa.UniqueConstraint(
            "calculation_id", "energy_zone_id", "name", name="uq_rs_calculation_technology_zone_name",
        ),
        schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_technologies_calculation_id",
        "gs_rs_calculation_technologies", ["calculation_id"], schema=SCHEMA_RATIONAL_STRUCTURE,
    )
    op.create_index(
        "ix_gs_rs_calculation_technologies_energy_zone_id",
        "gs_rs_calculation_technologies", ["energy_zone_id"], schema=SCHEMA_RATIONAL_STRUCTURE,
    )

    _backfill(op.get_bind())


def downgrade():
    op.drop_index("ix_gs_rs_calculation_technologies_energy_zone_id",
                  table_name="gs_rs_calculation_technologies", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index("ix_gs_rs_calculation_technologies_calculation_id",
                  table_name="gs_rs_calculation_technologies", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_table("gs_rs_calculation_technologies", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index("ix_gs_rs_calculation_transfer_cells_energy_zone_id",
                  table_name="gs_rs_calculation_transfer_cells", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index("ix_gs_rs_calculation_transfer_cells_section_id",
                  table_name="gs_rs_calculation_transfer_cells", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_table("gs_rs_calculation_transfer_cells", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_index("ix_gs_rs_calculation_transfer_sections_calculation_id",
                  table_name="gs_rs_calculation_transfer_sections", schema=SCHEMA_RATIONAL_STRUCTURE)
    op.drop_table("gs_rs_calculation_transfer_sections", schema=SCHEMA_RATIONAL_STRUCTURE)
