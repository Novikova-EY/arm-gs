# -*- coding: utf-8 -*-
"""Значения суточного графика по энергозонам, месяцам и часам."""

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.orm import relationship

from app.extensions import db
from config import SCHEMA_RATIONAL_STRUCTURE


class DailyGraphValue(db.Model):
    __tablename__ = "gs_rs_daily_graph_values"
    __table_args__ = (
        UniqueConstraint(
            "zone_number", "month_number", "hour_number",
            name="uq_rs_daily_graph_zone_month_hour",
        ),
        CheckConstraint("month_number BETWEEN 1 AND 12", name="ck_rs_daily_graph_month"),
        CheckConstraint("hour_number BETWEEN 1 AND 24", name="ck_rs_daily_graph_hour"),
        CheckConstraint("value >= 0", name="ck_rs_daily_graph_nonnegative"),
        ForeignKeyConstraint(
            ["zone_number"],
            [f"{SCHEMA_RATIONAL_STRUCTURE}.gs_rs_daily_graph_zones.zone_number"],
            ondelete="CASCADE",
            name="fk_rs_daily_graph_value_zone",
        ),
        {"schema": SCHEMA_RATIONAL_STRUCTURE},
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    zone_number = db.Column(db.Integer, nullable=False, index=True)
    month_number = db.Column(db.SmallInteger, nullable=False)
    hour_number = db.Column(db.SmallInteger, nullable=False)
    value = db.Column(db.Numeric(16, 10), nullable=False)

    zone = relationship("DailyGraphZone", back_populates="hourly_values")

    def __repr__(self) -> str:
        return (
            f"<DailyGraphValue zone={self.zone_number} month={self.month_number} "
            f"hour={self.hour_number} value={self.value}>"
        )
