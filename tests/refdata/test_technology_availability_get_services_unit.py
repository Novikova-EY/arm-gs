from types import SimpleNamespace

from app.common.services.get_services.refdata_for_stations.technologies import (
    technology_availability_get_services as services,
)


class _Column:
    def __init__(self, name):
        self.name = name

    def __ne__(self, value):
        return (self.name, "!=", value)

    def __eq__(self, value):
        return (self.name, "==", value)

    def is_(self, value):
        return (self.name, "is", value)

    def asc(self):
        return (self.name, "asc")


class _Query:
    def __init__(self):
        self.calls = 0
        self.filters = []

    def filter(self, *conditions):
        self.filters.extend(conditions)
        return self

    def order_by(self, *_args):
        return self

    def all(self):
        self.calls += 1
        return [SimpleNamespace(id=self.calls, name=f"Availability {self.calls}")]


def test_full_list_queries_fresh_orm_rows_instead_of_caching_them(monkeypatch):
    query = _Query()
    model = type(
        "TechnologyAvailabilityStub",
        (),
        {
            "query": query,
            "id": _Column("id"),
            "name": _Column("name"),
            "database_version_id": _Column("database_version_id"),
        },
    )
    monkeypatch.setattr(services, "TechnologyAvailability", model)
    monkeypatch.setattr(services, "get_current_version", lambda: None)

    first_result = services.get_technology_availability_list_full()
    second_result = services.get_technology_availability_list_full()

    assert query.calls == 2
    assert query.filters == [
        ("database_version_id", "is", None),
        ("database_version_id", "is", None),
    ]
    assert first_result[0].name == "Availability 1"
    assert second_result[0].name == "Availability 2"
    assert first_result[0] is not second_result[0]
