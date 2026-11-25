from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.generation.services.station_services.station_total_power_services import (
    STATION_TOTAL_SOURCE_FIELDS,
    distribute_station_power_total,
)


def test_distributes_station_total_equally_and_preserves_exact_sum():
    shares = distribute_station_power_total(Decimal("10"), 3)

    assert shares == [
        Decimal("3.3333333333333333"),
        Decimal("3.3333333333333333"),
        Decimal("3.3333333333333334"),
    ]
    assert sum(shares, Decimal("0")) == Decimal("10")


def test_single_machine_receives_full_station_total():
    assert distribute_station_power_total(Decimal("125.75"), 1) == [Decimal("125.75")]


def test_station_total_requires_at_least_one_active_machine():
    with pytest.raises(ValueError, match="активные агрегаты"):
        distribute_station_power_total(Decimal("10"), 0)


def test_source_marker_fields_match_each_power_type():
    assert STATION_TOTAL_SOURCE_FIELDS == {
        "p_ust": "station_total_p_ust",
        "p_ogr": "station_total_p_ogr",
        "p_rasp": "station_total_p_rasp",
    }


def test_station_total_save_distributes_and_can_unlock_values(monkeypatch):
    from app.generation.routes.stations import station_details_routes as routes

    class Column:
        def in_(self, _values):
            return self

        def between(self, _start, _end):
            return self

        def is_(self, _value):
            return self

    class Query:
        def __init__(self, rows):
            self.rows = rows

        def filter(self, *_conditions):
            return self

        def all(self):
            return list(self.rows)

    power_rows = []

    class FakeMachinePower:
        id_machine = Column()
        year_number = Column()
        database_version_id = Column()
        query = Query(power_rows)

        def __init__(self, **values):
            self.__dict__.update(values)
            for field in STATION_TOTAL_SOURCE_FIELDS.values():
                setattr(self, field, False)

    class FakeYear:
        number = Column()
        query = Query([SimpleNamespace(number=2025)])

    class FakeSession:
        def add(self, row):
            power_rows.append(row)

        def commit(self):
            pass

        def rollback(self):
            pass

    monkeypatch.setattr(routes, "MachinePower", FakeMachinePower)
    monkeypatch.setattr(routes, "Year", FakeYear)
    monkeypatch.setattr(routes, "db", SimpleNamespace(session=FakeSession()))
    monkeypatch.setattr(routes, "log_to_db", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "session", SimpleNamespace(get=lambda *_args: "tester"))
    station = SimpleNamespace(
        id=10,
        name="Тестовая станция",
        machines=[
            SimpleNamespace(id=1, is_archived=False),
            SimpleNamespace(id=2, is_archived=False),
            SimpleNamespace(id=3, is_archived=True),
        ],
    )

    changes = routes._save_station_total_power_overrides(
        station,
        None,
        2025,
        2025,
        {
            "station_total_p_ust_2025": "10",
            "station_total_p_ust_2025_orig": "",
        },
    )

    assert len(changes) == 1
    assert [row.p_ust for row in power_rows] == [
        Decimal("5.0000000000000000"),
        Decimal("5.0000000000000000"),
    ]
    assert all(row.station_total_p_ust for row in power_rows)

    routes._save_station_total_power_overrides(
        station,
        None,
        2025,
        2025,
        {
            "station_total_p_ust_2025": "",
            "station_total_p_ust_2025_orig": "10",
        },
    )
    assert all(not row.station_total_p_ust for row in power_rows)
    assert [row.p_ust for row in power_rows] == [
        Decimal("5.0000000000000000"),
        Decimal("5.0000000000000000"),
    ]
