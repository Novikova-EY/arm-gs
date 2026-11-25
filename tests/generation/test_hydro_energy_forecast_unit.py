# -*- coding: utf-8 -*-
"""Юнит-тесты помесячного прогноза выработки ГЭС/ГАЭС."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.generation.prospective_places.services.hydro_energy_forecast_services import (
    build_hydro_forecast_view,
    empty_hydro_forecast_by_scenario,
    hydro_forecast_field_name,
    hydro_power_field_name,
    save_hydro_forecast_from_form,
    sum_months,
)
from app.generation.prospective_places.models.prospective_place_hydro_energy_forecast_model import (
    HYDRO_MONTH_ORDER,
    PLACE_KIND_GES,
    SCENARIO_LOW_95,
    SCENARIO_MEDIUM_50,
)


def test_hydro_month_order_is_calendar_year():
    assert HYDRO_MONTH_ORDER == tuple(range(1, 13))


def test_sum_months_ignores_empty():
    assert sum_months({5: "10,5", 6: None, 7: "1.5"}) == Decimal("12.0")
    assert sum_months({}) is None


def test_hydro_forecast_field_name():
    assert hydro_forecast_field_name(SCENARIO_LOW_95, 5) == "hydro_gen_low_95_5"
    assert hydro_power_field_name(SCENARIO_LOW_95, 5) == "hydro_power_low_95_5"


@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.load_hydro_forecast_by_scenario"
)
def test_build_hydro_forecast_view_year_total(mock_load):
    generation = {
        SCENARIO_LOW_95: {m: (Decimal("1") if m == 5 else None) for m in HYDRO_MONTH_ORDER},
        SCENARIO_MEDIUM_50: {m: None for m in HYDRO_MONTH_ORDER},
    }
    available_power = {
        SCENARIO_LOW_95: {m: (Decimal("100") if m == 5 else None) for m in HYDRO_MONTH_ORDER},
        SCENARIO_MEDIUM_50: {m: None for m in HYDRO_MONTH_ORDER},
    }
    mock_load.side_effect = [generation, available_power]
    view = build_hydro_forecast_view(PLACE_KIND_GES, 10, rounding_digits=1)
    assert view["scenarios"][0]["title"].startswith("Маловодные")
    assert view["scenarios"][0]["year_total"] == Decimal("1")
    assert view["scenarios"][0]["available_power"][5] == Decimal("100")
    assert view["scenarios"][0]["available_power_year_total"] == Decimal("100")
    assert view["scenarios"][0]["available_power_year_total_display"] == "100,0"
    assert view["month_names"][1] == "Январь"
    assert view["month_order"][0] == 1


@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.db"
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.log_to_db"
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.quick_fix_seq"
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.set_db_version_on_create"
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.get_current_db_version_id",
    return_value=37,
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.filter_by_db_version",
    side_effect=lambda q, _m: q,
)
@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.ProspectivePlaceHydroEnergyForecast"
)
def test_save_hydro_forecast_creates_row(
    mock_model,
    _filter,
    _ver,
    mock_set_ver,
    mock_fix,
    mock_log,
    mock_db,
):
    mock_model.query.filter.return_value = MagicMock(all=MagicMock(return_value=[]))
    created = []

    def _ctor(**kwargs):
        obj = SimpleNamespace(**kwargs)
        created.append(obj)
        return obj

    mock_model.side_effect = _ctor

    form = {
        "hydro_gen_low_95_5": "69,2",
        "hydro_gen_low_95_5_orig": "",
        "hydro_power_low_95_5": "123,4",
        "hydro_power_low_95_5_orig": "",
    }
    changes = save_hydro_forecast_from_form(
        SimpleNamespace(id=1),
        place_kind=PLACE_KIND_GES,
        place_id=10,
        form_data=form,
        entity_type="prospective_place_ges",
    )
    assert changes
    assert created
    assert created[0].month_number == 5
    assert created[0].scenario == SCENARIO_LOW_95
    assert created[0].available_power == Decimal("123.4")
    assert created[0].electricity_generation == Decimal("69.2")
    mock_db.session.commit.assert_called_once()
    mock_log.assert_called_once()


def test_ges_forecast_template_splits_scenarios_and_renders_power_row(app):
    from types import SimpleNamespace

    months = tuple(range(1, 13))
    scenarios = [
        SimpleNamespace(
            code=code,
            title=title,
            available_power={month: (Decimal("10") if month == 1 else None) for month in months},
            months={month: None for month in months},
            available_power_year_total_display="10,0",
            year_total_display="–",
        )
        for code, title in (
            (SCENARIO_LOW_95, "Маловодные условия. Обеспеченность 95%"),
            (SCENARIO_MEDIUM_50, "Средневодные условия. Обеспеченность 50%"),
        )
    ]
    hydro = SimpleNamespace(
        month_order=months,
        month_names={month: str(month) for month in months},
        scenarios=scenarios,
        rounding_digits=1,
        format_value=lambda value: str(value) if value is not None else "",
    )
    with app.app_context():
        html = app.jinja_env.get_template(
            "generation/prospective_places/_hydro_energy_forecast_ges_tables.html"
        ).render(hydro_forecast=hydro, can_edit_hydro_forecast=True)

    assert html.count("<table") == 2
    assert 'class="mt-4 mb-3"' in html
    assert 'class="container-fluid mt-4 mb-3"' not in html
    assert html.count('data-save-kind="hydro_forecast"') == 48
    assert html.count(">Располагаемая мощность, МВт</td>") == 2
    assert html.count(">10,0</td>") == 2
    assert html.index("Располагаемая мощность, МВт") < html.index(
        "Выработка электроэнергии, млн кВтч"
    )
    assert "(Маловодные условия. Обеспеченность 95%)" in html
    assert "(Средневодные условия. Обеспеченность 50%)" in html


def test_hydro_forecast_live_save_routes_power_cell(monkeypatch):
    from flask import Flask

    import app.generation.routes.stations.station_details_routes as routes

    station = SimpleNamespace(
        id=35726,
        is_generation_only=False,
        station_type=SimpleNamespace(name="ГЭС"),
    )
    user = SimpleNamespace(is_authenticated=True, role_names={"generation-editor"})
    monkeypatch.setattr(routes, "current_user", user)
    monkeypatch.setattr(routes, "get_current_db_version_id", lambda: 4)
    monkeypatch.setattr(
        routes, "_load_station_with_version", lambda *_args, **_kwargs: (station, 4)
    )
    monkeypatch.setattr(
        routes, "can_fuel_user_edit_decentralized_station_details", lambda *_args: False
    )
    monkeypatch.setattr(routes, "invalidate_cache", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(routes, "invalidate_cache_pattern", lambda *_args, **_kwargs: None)
    saved = []
    monkeypatch.setattr(
        routes,
        "save_station_hydro_forecast_from_form",
        lambda _user, _station, form: saved.append(dict(form)) or ["saved"],
    )

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test-secret", WTF_CSRF_ENABLED=False)
    payload = {
        "kind": "hydro_forecast",
        "scenario": SCENARIO_LOW_95,
        "month": 5,
        "hydro_field": "available_power",
        "value": "123,4",
        "orig": "",
    }
    with app.test_request_context(
        "/generation/stations/station_details/35726/energy_value",
        method="PATCH",
        json=payload,
    ):
        response = routes.station_details_energy_value.__wrapped__(35726)

    assert response.get_json() == {"ok": True, "changed": True, "gen": None}
    assert saved == [
        {"hydro_power_low_95_5": "123,4", "hydro_power_low_95_5_orig": ""}
    ]


def test_empty_hydro_forecast_by_scenario_has_both():
    data = empty_hydro_forecast_by_scenario()
    assert set(data) == {SCENARIO_LOW_95, SCENARIO_MEDIUM_50}
    assert set(data[SCENARIO_LOW_95]) == set(HYDRO_MONTH_ORDER)


def test_hydro_forecast_owner_none_for_other_types():
    from app.generation.prospective_places.services.hydro_energy_forecast_services import (
        hydro_forecast_owner_for_station,
    )
    from app.generation.prospective_places.models.prospective_place_hydro_energy_forecast_model import (
        PLACE_KIND_STATION,
    )

    tes = SimpleNamespace(
        id=3,
        external_code="abc",
        station_type=SimpleNamespace(name="ТЭС"),
    )
    assert hydro_forecast_owner_for_station(tes) is None

    ges = SimpleNamespace(
        id=9,
        external_code="",
        station_type=SimpleNamespace(name="ГЭС"),
    )
    assert hydro_forecast_owner_for_station(ges) == (PLACE_KIND_STATION, 9)

    gaes = SimpleNamespace(
        id=4,
        external_code=None,
        station_type=SimpleNamespace(name="ГАЭС"),
    )
    assert hydro_forecast_owner_for_station(gaes) == (PLACE_KIND_STATION, 4)


@patch(
    "app.generation.prospective_places.services.hydro_energy_forecast_services.StationProspectivePlaceGES"
)
def test_hydro_forecast_owner_uses_linked_ges_place(mock_model):
    from app.generation.prospective_places.services.hydro_energy_forecast_services import (
        hydro_forecast_owner_for_station,
    )

    place = SimpleNamespace(id=22, database_version_id=7)
    mock_model.query.filter.return_value.order_by.return_value.all.return_value = [place]
    station = SimpleNamespace(
        id=9,
        external_code="uuid-1",
        database_version_id=7,
        station_type=SimpleNamespace(name="ГЭС"),
    )
    assert hydro_forecast_owner_for_station(station) == (PLACE_KIND_GES, 22)
