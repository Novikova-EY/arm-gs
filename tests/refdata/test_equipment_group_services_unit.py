import types
import pytest
from unittest.mock import patch

from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    POWER_PLANT_TYPES,
    EquipmentGroupType,
)
from app.refdata.services.refdata_for_stations.technologies import equipment_group_services as group_services
from app.refdata.services.refdata_for_stations.technologies.equipment_group_services import (
    _equipment_group_dup_query,
    _equipment_group_dup_query_for_version,
    _merge_submitted_batch_duplicates,
    _normalize_equipment_group_choice,
    _normalize_technology_block_type,
    add_equipment_group_service,
    equipment_group_query,
    get_equipment_group_filter_options,
    update_equipment_group_all_versions_service,
    update_equipment_group_service,
)


def test_equipment_group_filter_options_follow_display_order_and_merge_duplicate_labels(monkeypatch):
    rows = [
        types.SimpleNamespace(
            display_order=1,
            name="прочее",
            id_station_type=359,
            station_type=types.SimpleNamespace(name="АЭС"),
            technology_block_type="Неблочная",
            tes_type="КЭС",
            main_fuel_type="Газ",
            id_technology_availability=99,
            technology_availability=types.SimpleNamespace(name="закрытая"),
        ),
        types.SimpleNamespace(
            display_order=2,
            name="прочее",
            id_station_type=290,
            station_type=types.SimpleNamespace(name="АЭС"),
            technology_block_type="Блочная",
            tes_type="ТЭЦ",
            main_fuel_type="Уголь",
            id_technology_availability=126,
            technology_availability=types.SimpleNamespace(name="закрытая"),
        ),
        types.SimpleNamespace(
            display_order=3,
            name="Альфа",
            id_station_type=292,
            station_type=types.SimpleNamespace(name="ТЭС"),
            technology_block_type="Блочная",
            tes_type=None,
            main_fuel_type="Прочее",
            id_technology_availability=101,
            technology_availability=types.SimpleNamespace(name="открытая"),
        ),
    ]

    class RowsQuery:
        def all(self):
            return rows

    def equipment_group_query_stub(**kwargs):
        assert kwargs == {"sort_by": "id"}
        return RowsQuery()

    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.equipment_group_query",
        equipment_group_query_stub,
    )

    options = get_equipment_group_filter_options()

    assert [option["label"] for option in options[2]] == ["АЭС", "ТЭС"]
    assert options[2][0]["value"] == "290,359"
    assert options[2][0]["values"] == ["290", "359"]
    assert [option["label"] for option in options[3]] == ["Неблочная", "Блочная"]
    assert [option["label"] for option in options[4]] == ["КЭС", "ТЭЦ", "(Пустые)"]
    assert [option["label"] for option in options[5]] == ["Газ", "Уголь", "Прочее"]
    assert [option["label"] for option in options[6]] == ["закрытая", "открытая"]
    assert options[6][0]["value"] == "99,126"
    assert [option["label"] for option in options[1]] == ["прочее", "Альфа"]
    assert [option["display_order"] for option in options[1]] == [1, 3]
    assert [option["display_order"] for option in options[2]] == [1, 3]


def test_equipment_group_duplicate_queries_include_main_fuel_type(monkeypatch):
    class DummyQuery:
        def __init__(self):
            self.filters = []

        def filter(self, *expressions):
            self.filters.extend(expressions)
            return self

    query = DummyQuery()
    fake_model = types.SimpleNamespace(
        query=query,
        name=EquipmentGroupType.name,
        id_station_type=EquipmentGroupType.id_station_type,
        main_fuel_type=EquipmentGroupType.main_fuel_type,
        id=EquipmentGroupType.id,
    )
    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.EquipmentGroupType",
        fake_model,
    )
    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.apply_version_filter",
        lambda current_query, _model: current_query,
    )
    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.filter_by_explicit_db_version",
        lambda current_query, _model, _version_id: current_query,
    )

    _equipment_group_dup_query("Блоки 800К", 4, main_fuel_type="Газ")
    _equipment_group_dup_query_for_version("Блоки 800К", 4, 37, main_fuel_type="Уголь")
    _equipment_group_dup_query("Блоки 800К", 4, main_fuel_type=None)

    fuel_filters = [
        str(expression.compile(compile_kwargs={"literal_binds": True}))
        for expression in query.filters
        if "main_fuel_type" in str(expression)
    ]
    assert any("main_fuel_type = 'Газ'" in expression for expression in fuel_filters)
    assert any("main_fuel_type = 'Уголь'" in expression for expression in fuel_filters)
    assert any("main_fuel_type IS NULL" in expression for expression in fuel_filters)
    assert any("main_fuel_type = ''" in expression for expression in fuel_filters)


def test_equipment_group_name_uniqueness_index_includes_fuel_station_and_version():
    index = next(
        index
        for index in EquipmentGroupType.__table__.indexes
        if index.name == "uq_gs_sys_equipment_groups_name_station_fuel_version"
    )

    assert index.unique
    expressions = " ".join(str(expression) for expression in index.expressions)
    assert "name" in expressions
    assert "id_station_type" in expressions
    assert "main_fuel_type" in expressions
    assert "database_version_id" in expressions


def test_add_equipment_group_allows_same_name_and_station_with_another_fuel(monkeypatch):
    class DummySession:
        def __init__(self):
            self.added = []
            self.no_autoflush = self

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, model, _record_id):
            if model.__name__ == "StationType":
                return types.SimpleNamespace(name="ТЭС")
            return None

        def add(self, obj):
            self.added.append(obj)

        def flush(self):
            return None

        def rollback(self):
            return None

    session = DummySession()
    duplicate_checks = []

    class NoDuplicateQuery:
        def with_for_update(self):
            return self

        def first(self):
            return None

    class EquipmentGroupTypeStub:
        def __init__(self, **values):
            self.__dict__.update(values)
            self.id = None

    monkeypatch.setattr(group_services, "EquipmentGroupType", EquipmentGroupTypeStub)
    monkeypatch.setattr(group_services.db, "session", session)
    monkeypatch.setattr(group_services, "_commit_with_retry", lambda: None)
    monkeypatch.setattr(group_services, "set_db_version_on_create", lambda _obj: None)
    monkeypatch.setattr(group_services, "_station_type_name", lambda _station_type_id: "ТЭС")
    monkeypatch.setattr(group_services, "log_to_db", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        group_services,
        "_equipment_group_dup_query",
        lambda name, station_type_id, exclude_id=None, main_fuel_type=None: (
            duplicate_checks.append((name, station_type_id, main_fuel_type)) or NoDuplicateQuery()
        ),
    )

    add_equipment_group_service(
        [
            {
                "name": "Блоки 800К",
                "station_type_id": 4,
                "technology_availability_id": None,
                "main_fuel_type": "Уголь",
            }
        ],
        "tester",
    )

    assert duplicate_checks == [("Блоки 800К", 4, "Уголь")]
    assert session.added[0].main_fuel_type == "Уголь"


def test_submitted_duplicate_merge_keeps_distinct_main_fuels(monkeypatch):
    merges = []
    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services._merge_equipment_group_type_into_canonical",
        lambda **kwargs: merges.append(kwargs),
    )
    updated_ids = []

    _merge_submitted_batch_duplicates(
        [
            {"equipment_group_id": 1, "name": "Блоки 800К", "station_type_id": 4, "main_fuel_type": "Газ"},
            {"equipment_group_id": 2, "name": "Блоки 800К", "station_type_id": 4, "main_fuel_type": "Уголь"},
            {"equipment_group_id": 3, "name": "Блоки 800К", "station_type_id": 4, "main_fuel_type": "Уголь"},
        ],
        "tester",
        set(),
        updated_ids,
    )

    assert merges == [{"from_id": 3, "to_id": 2, "user": "tester"}]
    assert updated_ids == [2]


def test_power_plant_type_accepts_tes_and_aes_options():
    for value in ("КЭС", "ТЭЦ", "АЭС-1200", "АЭС-600"):
        assert _normalize_equipment_group_choice(value, POWER_PLANT_TYPES, "Тип АЭС/ТЭС") == value


def test_technology_block_type_is_supported_for_all_technologies():
    assert _normalize_technology_block_type("Блочная") == "Блочная"
    assert _normalize_technology_block_type("Неблочная") == "Неблочная"
    assert _normalize_technology_block_type("  Блочная  ") == "Блочная"


def test_technology_block_type_can_be_empty():
    assert _normalize_technology_block_type("") is None
    assert _normalize_technology_block_type(None) is None


def test_technology_block_type_rejects_unknown_values():
    with pytest.raises(ValueError):
        _normalize_technology_block_type("Смешанная")


def test_equipment_group_query_applies_header_filters():
    class DummyQuery:
        def __init__(self):
            self.filters = []

        def filter(self, *expressions):
            self.filters.extend(expressions)
            return self

        def options(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

    query = DummyQuery()
    fake_model = types.SimpleNamespace(
        query=query,
        id=EquipmentGroupType.id,
        name=EquipmentGroupType.name,
        display_order=EquipmentGroupType.display_order,
        id_station_type=EquipmentGroupType.id_station_type,
        id_technology_availability=EquipmentGroupType.id_technology_availability,
        technology_block_type=EquipmentGroupType.technology_block_type,
        tes_type=EquipmentGroupType.tes_type,
        main_fuel_type=EquipmentGroupType.main_fuel_type,
        station_type=EquipmentGroupType.station_type,
        technology_availability=EquipmentGroupType.technology_availability,
    )

    with patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.EquipmentGroupType",
        new=fake_model,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.apply_version_filter",
        side_effect=lambda current_query, model: current_query,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.joinedload",
        return_value=None,
    ):
        equipment_group_query(
            display_order_filter="17",
            technology_block_type_filter="Блочная",
            column_filters={
                1: ("Группа A", "Группа B"),
                2: ("290,359",),
                3: ("Блочная", ""),
                5: ("",),
            },
        )

    expressions = [str(expression) for expression in query.filters]
    assert any("display_order" in expression and " = " in expression for expression in expressions)
    assert any("tes_technology_subtype" in expression and " = " in expression for expression in expressions)
    assert any("gs_sys_equipment_groups.name IN" in expression for expression in expressions)
    assert any("id_station_type IN" in expression for expression in expressions)
    assert any("tes_technology_subtype IS NULL" in expression for expression in expressions)
    assert any("main_fuel_type IS NULL" in expression and "main_fuel_type =" in expression for expression in expressions)


def test_update_equipment_group_service_raises_on_not_list():
    with pytest.raises(ValueError):
        update_equipment_group_service({"a": 1}, user="tester")


def test_update_equipment_group_service_missing_name_raise():
    with pytest.raises(ValueError):
        update_equipment_group_service([
            {"equipment_group_id": 1, "name": ""}
        ], user="tester")


def test_update_equipment_group_service_not_found_raises():
    class DummySession:
        def __init__(self):
            self.no_autoflush = types.SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None)

        def get(self, model, id_):
            return None

        def flush(self):
            pass

        def rollback(self):
            pass

    with patch("app.refdata.services.refdata_for_stations.technologies.equipment_group_services.db.session", new=DummySession()), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.log_to_db"
    ):
        with pytest.raises(ValueError):
            update_equipment_group_service([
                {"equipment_group_id": 1, "name": "Group"}
            ], user="tester")


def test_update_equipment_group_all_versions_service_propagates_display_order():
    anchor = types.SimpleNamespace(
        id=1,
        ref_uuid="shared-ref",
        database_version_id=1,
        name="Group",
        display_order=15,
        id_station_type=None,
        id_technology_availability=1,
        main_fuel_type=None,
    )
    sibling = types.SimpleNamespace(
        id=2,
        ref_uuid="shared-ref",
        database_version_id=2,
        name="Group",
        display_order=10,
        id_station_type=None,
        id_technology_availability=1,
        main_fuel_type=None,
    )
    unversioned_legacy_duplicate = types.SimpleNamespace(
        id=3,
        ref_uuid="shared-ref",
        database_version_id=None,
        name="Group",
        display_order=20,
        id_station_type=None,
        id_technology_availability=None,
        main_fuel_type=None,
    )

    class DummyColumn:
        def __eq__(self, other):
            return self

        def __ne__(self, other):
            return self

        def asc(self):
            return self

    class DummyQuery:
        def __init__(self, rows):
            self._rows = rows

        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def with_for_update(self):
            return self

        def all(self):
            return list(self._rows)

    class DummyDupQuery:
        def __init__(self, duplicate=None):
            self.duplicate = duplicate

        def filter(self, *args, **kwargs):
            return self

        def order_by(self, *args, **kwargs):
            return self

        def with_for_update(self):
            return self

        def first(self):
            return self.duplicate

    class DummySession:
        def __init__(self, rows):
            self.no_autoflush = types.SimpleNamespace(
                __enter__=lambda s: None,
                __exit__=lambda s, *a: None,
            )
            self._rows = {row.id: row for row in rows}

        def get(self, model, id_):
            return self._rows.get(id_) or types.SimpleNamespace(name="Availability")

        def flush(self):
            pass

        def rollback(self):
            pass

    fake_model = types.SimpleNamespace(
        query=DummyQuery([anchor, sibling, unversioned_legacy_duplicate]),
        ref_uuid=DummyColumn(),
        id=DummyColumn(),
        display_order=DummyColumn(),
    )

    session = DummySession([anchor, sibling, unversioned_legacy_duplicate])
    duplicate_check_versions = []
    allow_display_order_checks = [True]

    def display_order_query(*args, **kwargs):
        if not allow_display_order_checks[0]:
            raise AssertionError("Неизмененный порядок отображения не нужно проверять")
        return DummyDupQuery()

    def duplicate_check(name, station_type_id, version_id, exclude_id=None, main_fuel_type=None):
        duplicate_check_versions.append(version_id)
        duplicate = object() if version_id is None else None
        return DummyDupQuery(duplicate)

    with patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.db.session",
        new=session,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.EquipmentGroupType",
        new=fake_model,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services._equipment_group_dup_query_for_version",
        side_effect=duplicate_check,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.filter_by_explicit_db_version",
        side_effect=display_order_query,
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services._commit_with_retry"
    ), patch(
        "app.refdata.services.refdata_for_stations.technologies.equipment_group_services.log_to_db"
    ):
        updated_ids = update_equipment_group_all_versions_service(
            [
                {
                    "equipment_group_id": 1,
                    "name": "Group",
                    "display_order": 16,
                    "station_type_id": None,
                    "technology_availability_id": 2,
                }
            ],
            user="tester",
        )

        assert sibling.display_order == 16
        assert anchor.display_order == 16
        assert sibling.id_technology_availability == 2
        assert unversioned_legacy_duplicate.display_order == 20
        assert None not in duplicate_check_versions
        assert updated_ids == [1, 2]

        # Если порядок не изменен у выбранной записи, сохраняем локальные значения копий.
        # Проверка дубля для display_order не должна блокировать изменение другого поля.
        sibling.display_order = 32
        allow_display_order_checks[0] = False
        updated_ids = update_equipment_group_all_versions_service(
            [
                {
                    "equipment_group_id": 1,
                    "name": "Group",
                    "display_order": 16,
                    "station_type_id": None,
                    "technology_availability_id": 3,
                }
            ],
            user="tester",
        )

    assert sibling.display_order == 32
    assert anchor.id_technology_availability == 3
    assert sibling.id_technology_availability == 3
    assert updated_ids == [1, 2]














