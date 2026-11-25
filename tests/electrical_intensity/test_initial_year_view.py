from copy import deepcopy
from types import SimpleNamespace

from app.electrical_intensity.routes import electrical_intensity_fo_routes as routes
from app.electrical_intensity.services import electrical_intensity_page_services as page_services
from app.electrical_intensity.services.electrical_intensity_page_services import (
    configure_electrical_intensity_initial_view,
    parse_electrical_intensity_include_long_years,
    parse_electrical_intensity_include_medium_years,
)


def _page_kwargs():
    years = list(range(2010, 2043))
    return {
        "coeff_base_year": 2025,
        "display_years": years,
        "start_year": 2010,
        "end_year": 2042,
        "summary_include_medium_years": True,
        "summary_include_long_years": True,
        "lt_ei_initial_visible_years": frozenset(years),
    }


def test_period_flags_are_off_unless_explicitly_enabled(app):
    with app.test_request_context("/"):
        assert parse_electrical_intensity_include_medium_years() is False
        assert parse_electrical_intensity_include_long_years() is False

    with app.test_request_context("/?pd_medium=1&pd_long=yes"):
        assert parse_electrical_intensity_include_medium_years() is True
        assert parse_electrical_intensity_include_long_years() is True


def test_default_page_context_still_has_full_calculation_range(app, monkeypatch):
    monkeypatch.setattr(
        page_services,
        "filter_year_list_for_page",
        lambda: list(range(2000, 2043)),
    )
    monkeypatch.setattr(page_services, "summary_period_base_year_n", lambda: 2025)
    monkeypatch.setattr(
        page_services,
        "expand_years_for_period_segments",
        lambda start, end, _base, **_: (start, end),
    )

    with app.test_request_context("/"):
        page_kwargs = page_services.parse_electrical_intensity_page_kwargs(
            rounding_digits=1
        )

    assert page_kwargs["display_years"] == list(range(2010, 2043))
    assert page_kwargs["summary_include_medium_years"] is False
    assert page_kwargs["summary_include_long_years"] is False


def test_initial_view_renders_reporting_years_but_keeps_all_calculation_years():
    page_kwargs = _page_kwargs()
    calculation_years = page_kwargs["display_years"]

    table_years = configure_electrical_intensity_initial_view(
        page_kwargs,
        has_explicit_year_selection=False,
    )

    assert table_years == tuple(range(2016, 2026))
    assert page_kwargs["display_years"] is calculation_years
    assert page_kwargs["display_years"] == list(range(2010, 2043))
    assert page_kwargs["start_year"] == 2016
    assert page_kwargs["end_year"] == 2025
    assert page_kwargs["summary_include_medium_years"] is False
    assert page_kwargs["summary_include_long_years"] is False
    assert page_kwargs["lt_ei_initial_visible_years"] == frozenset(table_years)


def test_explicit_year_selection_keeps_existing_full_view():
    page_kwargs = _page_kwargs()
    original = deepcopy(page_kwargs)

    table_years = configure_electrical_intensity_initial_view(
        page_kwargs,
        has_explicit_year_selection=True,
    )

    assert table_years is None
    assert page_kwargs == original


def test_initial_view_falls_back_when_reporting_years_are_unavailable():
    page_kwargs = _page_kwargs()
    page_kwargs["display_years"] = [2026, 2027]
    original = deepcopy(page_kwargs)

    table_years = configure_electrical_intensity_initial_view(
        page_kwargs,
        has_explicit_year_selection=False,
    )

    assert table_years is None
    assert page_kwargs == original


def test_page_route_renders_fewer_years_without_narrowing_calculation_years(
    app, monkeypatch
):
    page_kwargs = _page_kwargs()
    page_kwargs.update(
        rounding_digits=1,
        coefficient_rounding_digits=2,
        filter_year_list=list(range(2000, 2043)),
        summary_include_medium_years=True,
        summary_include_long_years=True,
        fd_filter_ids=frozenset(),
        ved_filter_ids=frozenset(),
        population_filter_selected=False,
        has_active_filters=False,
        data_start_year=2010,
        data_end_year=2042,
        lt_ei_year_seg_state={"mode": "segments"},
    )
    monkeypatch.setattr(routes, "csrf", lambda: SimpleNamespace())
    monkeypatch.setattr(routes, "parse_rounding_digits", lambda: 1)
    monkeypatch.setattr(routes, "parse_coefficient_rounding_digits", lambda: 2)
    monkeypatch.setattr(routes, "parse_electrical_intensity_page_kwargs", lambda **_: page_kwargs)
    monkeypatch.setattr(routes, "build_electrical_intensity_page_context", lambda **kwargs: {
        "years": kwargs["display_years"],
        "display_years": kwargs["display_years"],
        "start_year": kwargs["start_year"],
        "end_year": kwargs["end_year"],
        "summary_include_medium_years": kwargs["summary_include_medium_years"],
        "summary_include_long_years": kwargs["summary_include_long_years"],
    })
    monkeypatch.setattr(routes, "load_formatted_electrical_intensity_logs", lambda *_, **__: [])
    monkeypatch.setattr(routes, "get_current_version", lambda: 1)
    monkeypatch.setattr(routes, "current_user", SimpleNamespace(has_admin=False))
    monkeypatch.setattr(routes, "render_template", lambda _template, **context: context)

    with app.test_request_context("/electrical_intensity/electrical_intensity_fo/"):
        context = routes.electrical_intensity.__wrapped__()

    assert context["years"] == tuple(range(2016, 2026))
    assert context["lt_ei_force_initial_reporting"] is True
    assert context["display_years"] == list(range(2010, 2043))
    assert (context["start_year"], context["end_year"]) == (2016, 2025)
    assert context["summary_include_medium_years"] is False
    assert context["summary_include_long_years"] is False
