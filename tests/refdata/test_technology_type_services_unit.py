import types
import pytest
from unittest.mock import patch

from app.refdata.services.refdata_for_stations.technologies.technology_type_services import (
    COLUMN_FILTER_FIELDS,
    _coerce_station_type_ids,
    _find_technology_type_name_duplicate,
    update_technology_type_service,
)


def test_technology_type_filters_cover_all_data_columns():
    assert COLUMN_FILTER_FIELDS == ("display_order", "name", "station_types")


def test_coerce_station_type_ids_keeps_multiple_unique_choices():
    assert _coerce_station_type_ids(["2", "5", "2"]) == [2, 5]
    assert _coerce_station_type_ids(None) == []


def test_technology_type_name_duplicate_lookup_is_scoped_to_version(monkeypatch):
    class Column:
        def __init__(self, name):
            self.name = name

        def __eq__(self, value):
            return (self.name, "=", value)

        def __ne__(self, value):
            return (self.name, "!=", value)

        def is_(self, value):
            return (self.name, "IS", value)

    class Query:
        def __init__(self):
            self.filters = []

        def filter(self, *expressions):
            self.filters.extend(expressions)
            return self

        def first(self):
            return None

    query = Query()
    fake_model = type(
        "TechnologyType",
        (),
        {
            "query": query,
            "database_version_id": Column("database_version_id"),
            "name": Column("name"),
            "id": Column("id"),
        },
    )
    monkeypatch.setattr(
        "app.refdata.services.refdata_for_stations.technologies.technology_type_services.TechnologyType",
        fake_model,
    )

    assert _find_technology_type_name_duplicate("КЭС уголь", 12, exclude_id=34) is None

    assert query.filters == [
        ("database_version_id", "=", 12),
        ("name", "=", "КЭС уголь"),
        ("id", "!=", 34),
    ]


def test_update_technology_type_service_raises_on_not_list():
    with pytest.raises(ValueError):
        update_technology_type_service({"a": 1}, user="tester")


def test_update_technology_type_service_missing_name_raise():
    with pytest.raises(ValueError):
        update_technology_type_service([
            {"technology_type_id": 1, "name": ""}
        ], user="tester")


def test_update_technology_type_service_not_found_raises():
    class DummySession:
        def __init__(self):
            self.no_autoflush = types.SimpleNamespace(__enter__=lambda s: None, __exit__=lambda s, *a: None)

        def get(self, model, id_):
            return None

        def flush(self):
            pass

    with patch("app.refdata.services.refdata_for_stations.technologies.technology_type_services.db.session", new=DummySession()):
        with pytest.raises(ValueError):
            update_technology_type_service([
                {"technology_type_id": 1, "name": "Tech"}
            ], user="tester")














