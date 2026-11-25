from sqlalchemy import text
from sqlalchemy.sql import func

from app.extensions import db
from config import SCHEMA_GENERATION, SCHEMA_REFDATA


class LcoeCalculationParameter(db.Model):
    __tablename__ = "gs_gen_lcoe_calculation_parameters"
    __table_args__ = (
        db.Index(
            "uq_gen_lcoe_calculation_parameter_cell_version_no_zone",
            "source_row",
            "source_column",
            "power_range",
            "database_version_id",
            unique=True,
            postgresql_where=text("energy_zone_id IS NULL"),
        ),
        db.Index(
            "uq_gen_lcoe_calculation_parameter_cell_version_zone",
            "source_row",
            "source_column",
            "energy_zone_id",
            "power_range",
            "database_version_id",
            unique=True,
            postgresql_where=text("energy_zone_id IS NOT NULL"),
        ),
        {"schema": SCHEMA_GENERATION},
    )

    id = db.Column(db.Integer, primary_key=True)
    source_row = db.Column(db.Integer, nullable=False)
    source_column = db.Column(db.Integer, nullable=False)
    energy_zone_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_energy_zones.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    power_range = db.Column(db.String(8), nullable=False, default="", server_default="")
    database_version_id = db.Column(db.Integer, nullable=True, index=True)
    value = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
