# -*- coding: utf-8 -*-
"""Справочные энергозоны для суточных графиков."""

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlalchemy.orm import relationship

from app.extensions import db
from config import SCHEMA_RATIONAL_STRUCTURE


class DailyGraphZone(db.Model):
    __tablename__ = "gs_rs_daily_graph_zones"
    __table_args__ = (
        CheckConstraint("zone_number BETWEEN 1 AND 13", name="ck_rs_daily_graph_zone_number"),
        UniqueConstraint("name", name="uq_gs_rs_daily_graph_zones_name"),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    zone_number = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)

    hourly_values = relationship(
        "DailyGraphValue",
        back_populates="zone",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<DailyGraphZone {self.zone_number}: {self.name}>"
