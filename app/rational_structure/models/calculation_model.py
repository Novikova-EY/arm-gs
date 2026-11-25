from sqlalchemy import func

from app.common.models.audit_mixin import AuditMixin
from app.extensions import db
from config import SCHEMA_GENERATION, SCHEMA_RATIONAL_STRUCTURE, SCHEMA_REFDATA


class RationalStructureCalculation(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculations"
    __table_args__ = (
        db.UniqueConstraint("database_version_id", "number", name="uq_rs_calculation_version_number"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, nullable=False)
    calculation_date = db.Column(db.Date, nullable=False, server_default=func.current_date())
    # gs_database_versions is a compatibility view in current installations, so this id has no FK.
    database_version_id = db.Column(db.Integer, nullable=True, index=True)
    technology_population_version = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    parameters = db.relationship(
        "RationalStructureCalculationParameter",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationParameter.id",
    )
    functionals = db.relationship(
        "RationalStructureCalculationFunctional",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationFunctional.functional_number",
    )
    zones = db.relationship(
        "RationalStructureCalculationZone",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationZone.id",
    )
    transfer_sections = db.relationship(
        "RationalStructureCalculationTransferSection",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationTransferSection.source_row",
    )
    technologies = db.relationship(
        "RationalStructureCalculationTechnology",
        back_populates="calculation",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationTechnology.source_row",
    )


class RationalStructureCalculationParameter(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_parameters"
    __table_args__ = (
        db.UniqueConstraint("calculation_id", "parameter_key", name="uq_rs_calculation_parameter_key"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    calculation_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    parameter_key = db.Column(db.String(80), nullable=False)
    value = db.Column(db.Numeric(24, 10), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    calculation = db.relationship("RationalStructureCalculation", back_populates="parameters")


class RationalStructureCalculationFunctional(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_functionals"
    __table_args__ = (
        db.UniqueConstraint("calculation_id", "functional_number", name="uq_rs_calculation_functional_number"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    calculation_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    functional_number = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(255), nullable=False)
    unit = db.Column(db.String(80), nullable=False)
    maximum = db.Column(db.Numeric(24, 10), nullable=False)
    status = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    calculation = db.relationship("RationalStructureCalculation", back_populates="functionals")


class RationalStructureCalculationZone(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_zones"
    __table_args__ = (
        db.UniqueConstraint("calculation_id", "zone_number", name="uq_rs_calculation_zone_number"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    calculation_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    zone_number = db.Column(db.String(256), nullable=False)
    damage_price = db.Column(db.Numeric(24, 10), nullable=False)
    slope = db.Column(db.Numeric(24, 10), nullable=False)
    forward_limit = db.Column(db.Numeric(24, 10), nullable=False)
    reverse_limit = db.Column(db.Numeric(24, 10), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    calculation = db.relationship("RationalStructureCalculation", back_populates="zones")


class RationalStructureCalculationTransferSection(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_transfer_sections"
    __table_args__ = (
        db.UniqueConstraint("calculation_id", "name", name="uq_rs_calculation_transfer_section"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    calculation_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.String(255), nullable=False)
    source_row = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    calculation = db.relationship("RationalStructureCalculation", back_populates="transfer_sections")
    cells = db.relationship(
        "RationalStructureCalculationTransferCell",
        back_populates="section",
        cascade="all, delete-orphan",
        order_by="RationalStructureCalculationTransferCell.energy_zone_id",
    )


class RationalStructureCalculationTransferCell(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_transfer_cells"
    __table_args__ = (
        db.UniqueConstraint("section_id", "energy_zone_id", name="uq_rs_calculation_transfer_cell_zone"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    section_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculation_transfer_sections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    energy_zone_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_energy_zones.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    membership = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    section = db.relationship("RationalStructureCalculationTransferSection", back_populates="cells")
    energy_zone = db.relationship("EnergyZone")


class RationalStructureCalculationTechnology(db.Model, AuditMixin):
    __tablename__ = "gs_rs_calculation_technologies"
    __table_args__ = (
        db.UniqueConstraint("calculation_id", "energy_zone_id", "name", name="uq_rs_calculation_technology_zone_name"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True)
    calculation_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_calculations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    energy_zone_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_energy_zones.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name = db.Column(db.Text, nullable=False)
    technology_number = db.Column(db.Integer, nullable=True)
    technology_type_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_technology_types.id", ondelete="SET NULL"),
    )
    equipment_group_type_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_equipment_groups.id", ondelete="SET NULL"),
    )
    planned_station_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_GENERATION}.gs_gen_stations.id", ondelete="SET NULL"),
        index=True,
    )
    fuel_category = db.Column(db.String(10))
    source_row = db.Column(db.Integer, nullable=False)
    numeric_values = db.Column(db.JSON, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False,
                            server_default=func.now(), onupdate=func.now())

    calculation = db.relationship("RationalStructureCalculation", back_populates="technologies")
    energy_zone = db.relationship("EnergyZone")
    technology_type = db.relationship("TechnologyType")
