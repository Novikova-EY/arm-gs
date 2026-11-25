import pytest

from app.power_demand.services import pd_summary_page_cache as cache
from app.power_demand.services import pd_peak_usage_hours_services as services
from app.power_demand.models.energy_systems.centralized_zone_demand_parameter_model import (
    CentralizedZoneDemandParameter,
)


@pytest.fixture
def isolated_cache(monkeypatch):
    monkeypatch.setattr(cache, 'get_redis_client', lambda: None)
    monkeypatch.setattr(cache, '_memory_cache', {})
    monkeypatch.setattr(cache, '_cache_generation', 0)
    monkeypatch.setattr(cache, 'get_current_db_version_id', lambda: 37)


def test_hub_indexes_are_reused_across_scopes_pages_and_segments(app, monkeypatch, isolated_cache):
    calls = []
    indexes = ({('without_nt', 2024): 120.5}, {('model', 1, 'without_nt', 2024): 30.25})

    def build(years, rounding_digits, *, need_cz, need_ees_sa):
        calls.append((tuple(years), rounding_digits, need_cz, need_ees_sa))
        return indexes

    monkeypatch.setattr(services, '_build_oes_top_hub_ec_indexes', build)
    blocks = [(0, 1, [{'demand_model_name': CentralizedZoneDemandParameter.__name__}])]
    for scope, query in [('oes', 'pd_page=1&pd_data_segments=ee'),
                         ('federal_districts', 'pd_page=2&pd_data_segments=chi'),
                         ('energy_zones', 'pd_page_size=0')]:
        with app.test_request_context(f'/power_demand/summary/{scope}/data.json?{query}'):
            assert services._hub_indexes_for_summary_blocks(blocks, [2024], 1) == (indexes[0], None)
    assert calls == [((2024,), 1, True, True)]


def test_hub_index_cache_separates_years_rounding_and_database_version(app, monkeypatch, isolated_cache):
    calls = []

    def load():
        calls.append(1)
        return {('without_nt', 2024): float(len(calls))}, {}

    with app.test_request_context('/power_demand/summary/oes/data.json'):
        first = cache.cached_load_pd_ec_hub_indexes([2024], 1, load)
        assert cache.cached_load_pd_ec_hub_indexes([2024], 1, load) == first
        assert cache.cached_load_pd_ec_hub_indexes([2025], 1, load) != first
        assert cache.cached_load_pd_ec_hub_indexes([2024], 2, load) != first
        monkeypatch.setattr(cache, 'get_current_db_version_id', lambda: 38)
        assert cache.cached_load_pd_ec_hub_indexes([2024], 1, load) != first
    assert len(calls) == 4


def test_summary_invalidation_discards_hub_indexes(app, isolated_cache):
    with app.test_request_context('/power_demand/summary/oes/data.json'):
        old = cache.cached_load_pd_ec_hub_indexes([2024], 1, lambda: ({'value': 1}, {}))
        cache.clear_pd_summary_page_cache()
        fresh = cache.cached_load_pd_ec_hub_indexes([2024], 1, lambda: ({'value': 2}, {}))
    assert old == ({'value': 1}, {})
    assert fresh == ({'value': 2}, {})


def test_hub_loader_cannot_restore_stale_indexes_after_invalidation(app, isolated_cache):
    def slow_load():
        cache.clear_pd_summary_page_cache()
        return {'value': 1}, {}

    with app.test_request_context('/power_demand/summary/oes/data.json'):
        cache.cached_load_pd_ec_hub_indexes([2024], 1, slow_load)
        result = cache.cached_load_pd_ec_hub_indexes([2024], 1, lambda: ({'value': 2}, {}))
    assert result == ({'value': 2}, {})


def test_failed_hub_load_can_be_retried(app, isolated_cache):
    def fail():
        raise RuntimeError('database unavailable')

    with app.test_request_context('/power_demand/summary/oes/data.json'):
        with pytest.raises(RuntimeError, match='database unavailable'):
            cache.cached_load_pd_ec_hub_indexes([2024], 1, fail)
        assert cache.cached_load_pd_ec_hub_indexes([2024], 1, lambda: ({}, {})) == ({}, {})
