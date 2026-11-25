from app.common.services.get_services.refdata_for_stations.technologies import (
    technology_type_get_services,
)


def test_full_technology_type_list_uses_the_current_database_version_each_time(monkeypatch):
    class Column:
        def __eq__(self, value):
            return type("Expression", (), {"right": type("BoundValue", (), {"value": value})()})()

        def __ne__(self, value):
            return self

        def is_(self, value):
            return self

        def asc(self):
            return self

    class Query:
        def __init__(self):
            self.version_ids = []
            self.calls = 0

        def filter(self, expression):
            self.version_ids.append(expression.right.value)
            return self

        def order_by(self, *expressions):
            return self

        def all(self):
            self.calls += 1
            return [self.calls]

    query = Query()
    fake_model = type(
        "TechnologyType",
        (),
        {
            "query": query,
            "id": Column(),
            "database_version_id": Column(),
            "display_order": Column(),
            "name": Column(),
        },
    )
    monkeypatch.setattr(
        technology_type_get_services,
        "TechnologyType",
        fake_model,
    )
    versions = iter((37, 38))
    monkeypatch.setattr(
        technology_type_get_services,
        "get_current_version",
        lambda: next(versions),
    )

    first_list = technology_type_get_services.get_technology_type_list_full()
    second_list = technology_type_get_services.get_technology_type_list_full()

    assert first_list == [1]
    assert second_list == [2]
    assert query.version_ids == [37, 38]
