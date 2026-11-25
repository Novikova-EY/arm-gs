from types import SimpleNamespace

from app.common.services.get_services.years import year_feature_services
from app.refdata.models.years.year_model import Year
from app.refdata.models.years.year_feature_model import YearFeature
from app.refdata.services.years import year_services


def test_year_feature_dict_scopes_years_to_selected_version_and_cache_can_be_cleared(monkeypatch):
    class Query:
        def __init__(self, rows):
            self.rows = rows
            self.filters = []

        def join(self, *args):
            return self

        def filter(self, *criteria):
            self.filters.extend(criteria)
            return self

        def all(self):
            return self.rows

    class Session:
        def __init__(self):
            self.rows = [(2025, "текущий (оценка)"), (2026, "план")]
            self.queries = []

        def query(self, *args):
            query = Query(self.rows)
            self.queries.append(query)
            return query

    session = Session()
    monkeypatch.setattr(year_feature_services, "db", SimpleNamespace(session=session))
    get_feature_dict = year_feature_services.get_year_feature_dict_for_version
    get_feature_dict.cache_clear()
    version_id = 98765

    try:
        assert get_feature_dict(version_id) == {2025: "текущий (оценка)", 2026: "план"}

        predicates = session.queries[0].filters
        year_scope = next(
            str(predicate.compile(compile_kwargs={"literal_binds": True}))
            for predicate in predicates
            if Year.__tablename__ in str(predicate)
        )
        feature_scope = next(
            str(predicate.compile(compile_kwargs={"literal_binds": True}))
            for predicate in predicates
            if YearFeature.__tablename__ in str(predicate)
        )
        assert f"{Year.__tablename__}.database_version_id = {version_id}" in year_scope
        assert " OR " in feature_scope
        assert f"{YearFeature.__tablename__}.database_version_id = {version_id}" in feature_scope
        assert f"{YearFeature.__tablename__}.database_version_id IS NULL" in feature_scope

        session.rows = [(2025, "факт")]
        assert get_feature_dict(version_id) == {2025: "текущий (оценка)", 2026: "план"}
        year_services._clear_year_feature_dict_cache()
        assert get_feature_dict(version_id) == {2025: "факт"}
    finally:
        get_feature_dict.cache_clear()
