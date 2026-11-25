from pathlib import Path

from jinja2 import Environment


def test_monthly_forecast_link_replaces_separate_hydro_calculator():
    source = Path(
        "app/templates/energy_balance/ee_balance/ee_balance_table.html"
    ).read_text(encoding="utf-8")
    monthly_start = source.index(
        "{% elif row.key in ('generation_ges', 'generation_tes')"
    )
    generation_gaes_marker = "{% endif %}{% if row.key == 'generation_gaes' %}"
    generation_links_end = source.index(generation_gaes_marker, monthly_start)
    snippet = source[monthly_start:generation_links_end + len("{% endif %}")]
    snippet = snippet.replace("{% elif", "{% if", 1)

    env = Environment(autoescape=True)
    env.globals["url_for"] = lambda endpoint, **kwargs: "/hydro-calculator/"
    template = env.from_string(snippet)
    context = {
        "row": {"key": "generation_ges", "value_save_kind": None},
        "start_year": 2026,
        "end_year": 2031,
        "rounding_digits": 1,
    }

    with_monthly_forecast = template.render(
        **context, tes_forecast_url="/tes-forecast/"
    )
    assert 'href="/tes-forecast/"' in with_monthly_forecast
    assert "Помесячный расчет прогнозной выработки ГЭС и ТЭС" in with_monthly_forecast
    assert "/hydro-calculator/" not in with_monthly_forecast

    without_monthly_forecast = template.render(**context, tes_forecast_url=None)
    assert 'href="/hydro-calculator/"' in without_monthly_forecast
    assert "/tes-forecast/" not in without_monthly_forecast
