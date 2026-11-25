# -*- coding: utf-8 -*-
"""
EquipmentGroupType model (Тип группы оборудования).
"""
from sqlalchemy import Index, func
from app.extensions import db
from config import SCHEMA_REFDATA, SCHEMA_GENERATION
from sqlalchemy.dialects.postgresql import ENUM as PGEnum
from app.common.models.audit_mixin import AuditMixin
from app.common.models.versioned_model import VersionedModelMixin
from app.refdata.models.refdata_uuid_mixin import RefdataUuidMixin
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType


TECHNOLOGY_BLOCK_TYPES = ("Блочная", "Неблочная")
POWER_PLANT_TYPES = ("КЭС", "ТЭЦ", "АЭС-1200", "АЭС-600")
MAIN_FUEL_TYPES = ("Газ", "Уголь", "Прочее")


class EquipmentGroupType(db.Model, AuditMixin, VersionedModelMixin, RefdataUuidMixin):
    __tablename__ = 'gs_sys_equipment_groups'
    __table_args__ = {"schema": SCHEMA_REFDATA}

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    # Порядок отображения
    display_order = db.Column(db.Integer, nullable=True)
    name = db.Column(db.String(80), nullable=False, index=True)

    # FK -> TechnologyAvailability
    id_technology_availability = db.Column(
        db.Integer,
        db.ForeignKey(f'{SCHEMA_REFDATA}.gs_sys_technology_availabilities.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    technology_availability = db.relationship('TechnologyAvailability', back_populates='equipment_groups')

    # FK -> StationType
    id_station_type = db.Column(
        db.Integer,
        db.ForeignKey(f'{SCHEMA_REFDATA}.gs_sys_station_types.id', ondelete='SET NULL'),
        nullable=True,
        index=True,
    )
    station_type = db.relationship('StationType', back_populates='equipment_groups')

    technology_block_type = db.Column("tes_technology_subtype", db.String(20), nullable=True)
    tes_type = db.Column(db.String(20), nullable=True)
    main_fuel_type = db.Column(db.String(20), nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Поле для связи с версией БД
    database_version_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_database_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    machines = db.relationship(
        'Machine',
        back_populates='equipment_group',
        primaryjoin="EquipmentGroupType.id == Machine.id_equipment_group"
    )

    def __repr__(self) -> str:
        return f"<EquipmentGroupType id={self.id} name={self.name!r}>"


Index(
    "uq_gs_sys_equipment_groups_name_station_fuel_version",
    EquipmentGroupType.name,
    func.coalesce(EquipmentGroupType.id_station_type, 0),
    func.coalesce(func.nullif(EquipmentGroupType.main_fuel_type, ""), ""),
    func.coalesce(EquipmentGroupType.database_version_id, 0),
    unique=True,
)
