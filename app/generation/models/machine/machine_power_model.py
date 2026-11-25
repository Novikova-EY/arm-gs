# -*- coding: utf-8 -*-
"""
MachinePower model (Мощности агрегатов).
- Связи сохранены: year (Year.machine_powers), machine_power (Machine.machine_powers).
"""
from sqlalchemy.sql import func
from sqlalchemy import Numeric, text as sql_text
from sqlalchemy.schema import Index
from app.extensions import db
from config import SCHEMA_GENERATION, SCHEMA_REFDATA
from app.common.models.audit_mixin import AuditMixin
from app.generation.models.common.version_year_unique_index import version_year_unique_index

class MachinePower(db.Model, AuditMixin):
    __tablename__ = 'gs_gen_machine_powers'
    __table_args__ = (
        Index('ix_machine_power_id_machine', 'id_machine'),
        Index('ix_machine_power_year_number', 'year_number'),
        Index('ix_machine_powers_station_year', 'id_machine', 'year_number'),
        version_year_unique_index('uq_machine_powers_machine_year_ver', 'id_machine'),
        {"schema": SCHEMA_GENERATION},
    )
    __mapper_args__ = {"confirm_deleted_rows": False}

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)

    # FK -> Year (по полю years.number)
    year_number = db.Column(
        db.Integer,
        db.ForeignKey(f'{SCHEMA_REFDATA}.gs_sys_years.number', ondelete='RESTRICT'),
        nullable=True,
        index=True,
    )
    year = db.relationship('Year', back_populates='machine_powers', lazy='noload')

    # FK -> Machine
    id_machine = db.Column(
        db.Integer,
        db.ForeignKey(f'{SCHEMA_GENERATION}.gs_gen_machines.id', ondelete='RESTRICT'),
        nullable=True,
        index=True,
    )
    machine_power = db.relationship('Machine', back_populates='machine_powers')

    # Мощности (до 16 знаков после запятой для согласования с импортом Excel)
    p_ust = db.Column(Numeric(25, 16))
    p_ogr = db.Column(Numeric(25, 16))
    p_rasp = db.Column(Numeric(25, 16))

    # Мощность для этого года распределена из введенного итога электростанции.
    station_total_p_ust = db.Column(db.Boolean, nullable=False, default=False, server_default=sql_text("false"))
    station_total_p_ogr = db.Column(db.Boolean, nullable=False, default=False, server_default=sql_text("false"))
    station_total_p_rasp = db.Column(db.Boolean, nullable=False, default=False, server_default=sql_text("false"))

    # timestamps (UTC, server-side)
    created_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    
    # Поле для связи с версией БД
    database_version_id = db.Column(
        db.Integer,
        db.ForeignKey(f"{SCHEMA_REFDATA}.gs_database_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    def __repr__(self) -> str:
        return f"<MachinePower id={self.id} machine_id={self.id_machine} year={self.year_number} p_ust={self.p_ust}>"
