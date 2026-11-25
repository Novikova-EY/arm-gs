import pytest

from app.power_demand.routes import demand_summary_routes as routes


@pytest.mark.parametrize('scope,path', [
    ('oes', 'oes'), ('fo', 'federal_districts'), ('ez', 'energy_zones'),
])
@pytest.mark.parametrize('segments,expected_builds', [
    ('core,calc_max,verify', 1), ('calc_max,verify', 2),
])
def test_optional_request_reuses_its_own_core_pagination_boundaries(
    app, monkeypatch, scope, path, segments, expected_builds
):
    builds = []

    def build(**kwargs):
        builds.append(kwargs)
        return {'active_summary': scope, 'summary_route_variant': 'max', 'summary_rows': [], 'years': []}

    monkeypatch.setattr(routes, 'cached_load_pd_summary_data', lambda _scope, loader: loader())
    monkeypatch.setattr(routes, 'cached_load_pd_summary_full_build', lambda _scope, loader, **_kwargs: loader())
    monkeypatch.setattr(routes, 'can_edit_power_demand', lambda _user: True)
    with app.test_request_context(
        f'/power_demand/summary/{path}/data.json?pd_page_size=2&pd_page=1&pd_data_segments={segments}'
    ):
        payload = routes._build_summary_data_json_response(scope=scope, context_builder=build).get_json()
    assert payload['ok'] is True
    assert len(builds) == expected_builds
    assert builds[0]['data_segments'] == frozenset(segments.split(','))
    if expected_builds == 2:
        assert builds[1]['data_segments'] == frozenset({'core'})
