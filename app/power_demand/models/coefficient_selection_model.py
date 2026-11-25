"""Provenance of explicitly applied yearly coefficient snapshots."""
from sqlalchemy.sql import func

from app.extensions import db
from config import SCHEMA_POWER_DEMAND


class PowerDemandCoefficientSelection(db.Model):
    __tablename__ = "gs_pd_coefficient_selections"
    __table_args__ = (
        db.UniqueConstraint("demand_model_name", "demand_row_id", "parameter_key",
                            name="uq_pd_coefficient_selection_cell"),
        {"schema": SCHEMA_POWER_DEMAND},
    )

    id = db.Column(db.Integer, primary_key=True)
    demand_model_name = db.Column(db.String(80), nullable=False)
    demand_row_id = db.Column(db.Integer, nullable=False)
    parameter_key = db.Column(db.String(80), nullable=False)
    source = db.Column(db.String(24), nullable=False)
    period = db.Column(db.String(8), nullable=False)
    base_year = db.Column(db.Integer, nullable=False)
    coefficient = db.Column(db.Numeric(25, 6), nullable=True)
    applied_by = db.Column(db.String(255), nullable=True)
    applied_at = db.Column(db.DateTime(timezone=True), nullable=False,
                           server_default=func.now(), onupdate=func.now())
