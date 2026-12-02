"""Helpers for seeding split equipment-group identity and profile tables."""

from app.extensions import db
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
)
from app.refdata.models.refdata_for_stations.technologies.equipment_group_technology_model import (
    EquipmentGroupTechnology,
)


def insert_equipment_group_types(records):
    if isinstance(records, dict):
        records = [records]

    group_rows = []
    profile_rows = []
    profile_fields = {
        "display_order",
        "id_technology_availability",
        "tes_technology_subtype",
        "tes_type",
        "main_fuel_type",
    }
    for source in records:
        group_row = dict(source)
        source_id = group_row["id"]
        profile_rows.append({
            "source_equipment_group_type_id": source_id,
            "equipment_group_type_id": source_id,
            "database_version_id": group_row.get("database_version_id"),
            "display_order": group_row.get("display_order"),
            "id_technology_availability": group_row.get("id_technology_availability"),
            "tes_technology_subtype": group_row.get("tes_technology_subtype"),
            "tes_type": group_row.get("tes_type"),
            "main_fuel_type": group_row.get("main_fuel_type"),
        })
        group_rows.append({key: value for key, value in group_row.items() if key not in profile_fields})

    db.session.execute(EquipmentGroupType.__table__.insert(), group_rows)
    db.session.execute(EquipmentGroupTechnology.__table__.insert(), profile_rows)
