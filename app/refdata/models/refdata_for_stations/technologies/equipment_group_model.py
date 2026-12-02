# -*- coding: utf-8 -*-
"""Справочник уникальных типов групп оборудования."""

from sqlalchemy import Index, func, select
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import relationship

from app.common.models.audit_mixin import AuditMixin
from app.common.models.versioned_model import VersionedModelMixin
from app.extensions import db
from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_uuid_mixin import RefdataUuidMixin
from config import SCHEMA_REFDATA


TECHNOLOGY_BLOCK_TYPES = ("Блочная", "Неблочная")
POWER_PLANT_TYPES = ("КЭС", "ТЭЦ", "АЭС-1200", "АЭС-600")
MAIN_FUEL_TYPES = ("Газ", "Уголь", "Прочее")


class EquipmentGroupType(db.Model, AuditMixin, VersionedModelMixin, RefdataUuidMixin):
    __tablename__ = "gs_sys_equipment_groups"
    __table_args__ = {"schema": SCHEMA_REFDATA}

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(80), nullable=False, index=True)
    id_station_type = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_station_types.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    station_type = db.relationship("StationType", back_populates="equipment_groups")

    # Fuel и другие существующие потребители сохраняют свои ID. Такие записи
    # остаются внутренними алиасами одного видимого типа группы.
    canonical_equipment_group_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_sys_equipment_groups.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    canonical_equipment_group = relationship(
        "EquipmentGroupType",
        remote_side=[id],
        foreign_keys=[canonical_equipment_group_id],
        backref="legacy_equipment_group_types",
    )

    database_version_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_database_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    technology_profiles = relationship(
        "EquipmentGroupTechnology",
        foreign_keys="EquipmentGroupTechnology.equipment_group_type_id",
        back_populates="equipment_group_type",
    )
    technology_profile = relationship(
        "EquipmentGroupTechnology",
        primaryjoin="EquipmentGroupType.id == foreign(EquipmentGroupTechnology.source_equipment_group_type_id)",
        uselist=False,
        viewonly=True,
        lazy="selectin",
    )

    machines = relationship(
        "Machine",
        back_populates="equipment_group",
        primaryjoin="EquipmentGroupType.id == Machine.id_equipment_group",
    )

    @classmethod
    def _profile_expression(cls, field_name):
        from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
            EquipmentGroupTechnology,
        )

        return (
            select(getattr(EquipmentGroupTechnology, field_name))
            .where(EquipmentGroupTechnology.source_equipment_group_type_id == cls.id)
            .correlate(cls)
            .scalar_subquery()
        )

    def _get_profile_value(self, field_name):
        profile = self.technology_profile
        return getattr(profile, field_name, None) if profile is not None else None

    def _set_profile_value(self, field_name, value):
        profile = self.technology_profile
        if profile is not None:
            setattr(profile, field_name, value)

    @hybrid_property
    def display_order(self):
        return self._get_profile_value("display_order")

    @display_order.expression
    def display_order(cls):
        return cls._profile_expression("display_order")

    @display_order.setter
    def display_order(self, value):
        self._set_profile_value("display_order", value)

    @hybrid_property
    def id_technology_availability(self):
        return self._get_profile_value("id_technology_availability")

    @id_technology_availability.expression
    def id_technology_availability(cls):
        return cls._profile_expression("id_technology_availability")

    @id_technology_availability.setter
    def id_technology_availability(self, value):
        self._set_profile_value("id_technology_availability", value)

    @property
    def technology_availability(self):
        profile = self.technology_profile
        return profile.technology_availability if profile is not None else None

    @hybrid_property
    def technology_block_type(self):
        return self._get_profile_value("technology_block_type")

    @technology_block_type.expression
    def technology_block_type(cls):
        return cls._profile_expression("technology_block_type")

    @technology_block_type.setter
    def technology_block_type(self, value):
        self._set_profile_value("technology_block_type", value)

    @hybrid_property
    def tes_type(self):
        return self._get_profile_value("tes_type")

    @tes_type.expression
    def tes_type(cls):
        return cls._profile_expression("tes_type")

    @tes_type.setter
    def tes_type(self, value):
        self._set_profile_value("tes_type", value)

    @hybrid_property
    def main_fuel_type(self):
        return self._get_profile_value("main_fuel_type")

    @main_fuel_type.expression
    def main_fuel_type(cls):
        return cls._profile_expression("main_fuel_type")

    @main_fuel_type.setter
    def main_fuel_type(self, value):
        self._set_profile_value("main_fuel_type", value)

    def __repr__(self) -> str:
        return f"<EquipmentGroupType id={self.id} name={self.name!r}>"


# Ensure the profile mapper is registered before SQLAlchemy configures relationships.
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (  # noqa: E402,F401
    EquipmentGroupTechnology,
)


Index(
    "uq_gs_sys_equipment_groups_name_station_version",
    EquipmentGroupType.name,
    func.coalesce(EquipmentGroupType.id_station_type, 0),
    func.coalesce(EquipmentGroupType.database_version_id, 0),
    unique=True,
    postgresql_where=EquipmentGroupType.canonical_equipment_group_id.is_(None),
)
