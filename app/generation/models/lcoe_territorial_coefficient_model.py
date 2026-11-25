from sqlalchemy.sql import func

from app.extensions import db
from config import SCHEMA_GENERATION, SCHEMA_REFDATA


class LcoeTerritorialCoefficient(db.Model):
    __tablename__ = "gs_gen_lcoe_territorial_coefficients"
    __table_args__ = (
        db.UniqueConstraint(
            "regional_district_id",
            "database_version_id",
            name="uq_gen_lcoe_territorial_coefficient_district_version",
        ),
        {"schema": SCHEMA_GENERATION},
    )

    id = db.Column(db.Integer, primary_key=True)
    regional_district_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_regional_districts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    database_version_id = db.Column(db.Integer, nullable=True, index=True)
    gas_coefficient = db.Column(db.Numeric(12, 3), nullable=False, server_default="1.000")
    coal_coefficient = db.Column(db.Numeric(12, 3), nullable=False, server_default="1.000")
    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    regional_district = db.relationship("RegionalDistrict")
