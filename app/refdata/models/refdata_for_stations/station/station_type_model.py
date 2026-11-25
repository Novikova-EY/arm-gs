# -*- coding: utf-8 -*-
"""
StationType model (Тип  электростанции).
"""
from sqlalchemy.sql import func
from app.extensions import db
from config import SCHEMA_REFDATA, SCHEMA_GENERATION
from app.common.models.audit_mixin import AuditMixin
from app.common.models.versioned_model import VersionedModelMixin
from app.refdata.models.refdata_uuid_mixin import RefdataUuidMixin
from app.refdata.models.refdata_for_stations.technologies.technology_type_model import (
    technology_type_station_types,
)


class StationType(db.Model, AuditMixin, VersionedModelMixin, RefdataUuidMixin):
    __tablename__ = 'gs_sys_station_types'
    __table_args__ = {"schema": SCHEMA_REFDATA}

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    # Порядок отображения в справочнике
    display_order = db.Column(db.Integer, nullable=True)
    name = db.Column(db.String(255), unique=True, nullable=False, index=True)

    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Поле для связи с версией БД
    database_version_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_database_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    stations = db.relationship('Station', back_populates='station_type')
    equipment_groups = db.relationship('EquipmentGroupType', back_populates='station_type')
    technology_types = db.relationship(
        "TechnologyType",
        secondary=technology_type_station_types,
        back_populates="station_types",
    )

    def __repr__(self) -> str:
        return f"<StationType id={self.id} name={self.name!r}>"
