"""Характеристики технологических вариантов типов групп оборудования."""

from sqlalchemy import Index, UniqueConstraint, func

from app.common.models.audit_mixin import AuditMixin
from app.common.models.versioned_model import VersionedModelMixin
from app.extensions import db
from config import SCHEMA_REFDATA


class EquipmentGroupTechnology(db.Model, AuditMixin, VersionedModelMixin):
    __tablename__ = "gs_sys_equipment_group_technologies"
    __table_args__ = (
        UniqueConstraint(
            "source_equipment_group_type_id",
            name="uq_egt_source_type",
        ),
        Index("ix_egt_group", "equipment_group_type_id"),
        Index("ix_egt_availability", "id_technology_availability"),
        Index("ix_egt_version", "database_version_id"),
        {"schema": SCHEMA_REFDATA},
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    # ID старой записи типа группы. Не FK: ссылки на исторические ID в Fuel
    # должны продолжать разрешаться, даже если безымянный дубль удален.
    source_equipment_group_type_id = db.Column(db.Integer, nullable=False)
    equipment_group_type_id = db.Column(
        db.Integer,
        db.ForeignKey(
            f"{SCHEMA_REFDATA}.gs_sys_equipment_groups.id", ondelete="RESTRICT"
        ),
        nullable=False,
    )
    database_version_id = db.Column(db.Integer, nullable=True)

    display_order = db.Column(db.Integer, nullable=True)
    id_technology_availability = db.Column(
        db.Integer,
        db.ForeignKey(
            f"{SCHEMA_REFDATA}.gs_sys_technology_availabilities.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )
    technology_block_type = db.Column("tes_technology_subtype", db.String(20), nullable=True)
    tes_type = db.Column(db.String(20), nullable=True)
    main_fuel_type = db.Column(db.String(20), nullable=True)

    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    equipment_group_type = db.relationship(
        "EquipmentGroupType",
        foreign_keys=[equipment_group_type_id],
        back_populates="technology_profiles",
    )
    technology_availability = db.relationship(
        "TechnologyAvailability",
        back_populates="technology_profiles",
        uselist=False,
        lazy="joined",
    )

    def __repr__(self) -> str:
        return (
            "<EquipmentGroupTechnology "
            f"source_type_id={self.source_equipment_group_type_id} "
            f"group_id={self.equipment_group_type_id}>"
        )
