# -*- coding: utf-8 -*-
"""
Technology model (Тип технологии).
"""
from sqlalchemy import Index, UniqueConstraint, text
from sqlalchemy.sql import func
from app.extensions import db
from config import SCHEMA_REFDATA, SCHEMA_GENERATION
from app.common.models.audit_mixin import AuditMixin
from app.common.models.versioned_model import VersionedModelMixin
from app.refdata.models.refdata_uuid_mixin import RefdataUuidMixin


technology_type_station_types = db.Table(
    "gs_sys_technology_type_station_types",
    db.Column(
        "technology_type_id",
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_technology_types.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    db.Column(
        "station_type_id",
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_station_types.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    ),
    schema=SCHEMA_REFDATA,
)


class TechnologyType(db.Model, AuditMixin, VersionedModelMixin, RefdataUuidMixin):
    __tablename__ = 'gs_sys_technology_types'
    __table_args__ = (
        UniqueConstraint(
            "name",
            "database_version_id",
            name="uq_gs_sys_technology_types_name_version",
        ),
        Index(
            "uq_gs_sys_technology_types_name_without_version",
            "name",
            unique=True,
            postgresql_where=text("database_version_id IS NULL"),
            sqlite_where=text("database_version_id IS NULL"),
        ),
        {"schema": SCHEMA_REFDATA},
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    # Порядок отображения
    display_order = db.Column(db.Integer, nullable=True)
    # Сохраняем исходную nullable=True, чтобы не трогать существующие данные.
    name = db.Column(db.String(80), nullable=True, index=True)

    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Поле для связи с версией БД
    database_version_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_database_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    station_types = db.relationship(
        "StationType",
        secondary=technology_type_station_types,
        back_populates="technology_types",
        order_by="StationType.display_order",
    )

    machines = db.relationship('Machine', back_populates='technology_type')

    def __repr__(self) -> str:
        return f"<TechnologyType id={self.id} name={self.name!r}>"
