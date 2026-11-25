from types import SimpleNamespace

from app.refdata.models.refdata_for_stations.station.station_type_model import StationType
from app.refdata.models.refdata_for_stations.technologies.technology_availability_model import (
    TechnologyAvailability,
)
from app.refdata.services.refdata_for_stations.technologies import equipment_group_services as services


class _Column:
    def __init__(self, name):
        self.name = name

    def __eq__(self, value):
        return self.name, value


class _Query:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def filter(self, *criteria, **_kwargs):
        if criteria and isinstance(criteria[0], tuple):
            name, value = criteria[0]
            self.rows = [row for row in self.rows if getattr(row, name, None) == value]
        return self

    def with_for_update(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class _EquipmentGroupType:
    query = _Query()
    display_order = _Column("display_order")
    ref_uuid = _Column("ref_uuid")

    def __init__(self, **values):
        self.__dict__.update(values)
        self.id = None


class _Session:
    def __init__(self):
        self.added = []
        self.no_autoflush = self

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, model, _record_id):
        if model is StationType:
            return SimpleNamespace(name="ТЭС")
        if model is TechnologyAvailability:
            return SimpleNamespace(name="Действующая")
        return None

    def add(self, obj):
        self.added.append(obj)

    def flush(self):
        return None

    def commit(self):
        return None

    def rollback(self):
        return None


def test_add_all_versions_reuses_matching_record_and_fills_missing_versions(monkeypatch):
    existing = SimpleNamespace(
        id=46,
        name="Блоки 800К",
        id_station_type=460,
        ref_uuid="existing-equipment-group",
        database_version_id=46,
    )
    session = _Session()
    monkeypatch.setattr(services.db, "session", session)
    monkeypatch.setattr(services, "all_database_version_ids_for_refdata", lambda: [46, 47])
    monkeypatch.setattr(services, "_commit_with_retry", lambda: None)
    monkeypatch.setattr(services, "log_to_db", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(services, "_station_type_name", lambda _station_type_id: "ТЭС")
    monkeypatch.setattr(
        services,
        "get_technology_availability_name",
        lambda _availability_id: "Действующая",
    )
    monkeypatch.setattr(
        services,
        "_refdata_record_id_for_version",
        lambda model, _source_id, version_id, _entity_name: (
            version_id * 10 if model is StationType else version_id * 100
        ),
    )
    monkeypatch.setattr(
        services,
        "_equipment_group_dup_query_for_version",
        lambda _name, _station_type_id, version_id, **_kwargs: _Query(
            [existing] if version_id == 46 else []
        ),
    )
    monkeypatch.setattr(services, "EquipmentGroupType", _EquipmentGroupType)
    monkeypatch.setattr(
        services,
        "filter_by_explicit_db_version",
        lambda query, *_args, **_kwargs: query,
    )

    services.add_equipment_group_all_versions_service(
        [
            {
                "name": "Блоки 800К",
                "station_type_id": 1,
                "technology_availability_id": 2,
                "display_order": None,
            }
        ],
        "tester",
    )

    assert len(session.added) == 1
    created = session.added[0]
    assert created.database_version_id == 47
    assert created.name == existing.name
    assert created.ref_uuid == existing.ref_uuid
    assert existing.ref_uuid == "existing-equipment-group"


def test_add_all_versions_uses_new_uuid_if_existing_identity_collides_in_another_version(monkeypatch):
    existing = SimpleNamespace(
        id=46,
        name="Блоки 800К",
        id_station_type=460,
        ref_uuid="existing-equipment-group",
        database_version_id=46,
    )
    collision = SimpleNamespace(ref_uuid="existing-equipment-group")
    session = _Session()
    monkeypatch.setattr(services.db, "session", session)
    monkeypatch.setattr(services, "all_database_version_ids_for_refdata", lambda: [46, 47])
    monkeypatch.setattr(services, "_commit_with_retry", lambda: None)
    monkeypatch.setattr(services, "log_to_db", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(services, "_station_type_name", lambda _station_type_id: "ТЭС")
    monkeypatch.setattr(services, "get_technology_availability_name", lambda _availability_id: "Действующая")
    monkeypatch.setattr(
        services,
        "_refdata_record_id_for_version",
        lambda model, _source_id, version_id, _entity_name: (
            version_id * 10 if model is StationType else version_id * 100
        ),
    )
    monkeypatch.setattr(
        services,
        "_equipment_group_dup_query_for_version",
        lambda _name, _station_type_id, version_id, **_kwargs: _Query(
            [existing] if version_id == 46 else []
        ),
    )
    monkeypatch.setattr(services, "EquipmentGroupType", _EquipmentGroupType)
    monkeypatch.setattr(
        services,
        "filter_by_explicit_db_version",
        lambda _query, _model, version_id: _Query([collision] if version_id == 47 else []),
    )

    services.add_equipment_group_all_versions_service(
        [
            {
                "name": "Блоки 800К",
                "station_type_id": 1,
                "technology_availability_id": 2,
                "display_order": None,
            }
        ],
        "tester",
    )

    assert len(session.added) == 1
    created = session.added[0]
    assert created.database_version_id == 47
    assert created.ref_uuid != existing.ref_uuid
    assert existing.ref_uuid == "existing-equipment-group"
