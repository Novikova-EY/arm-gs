import re

from flask.templating import render_template

from app.rational_structure.models.calculation_model import RationalStructureCalculationParameter
from app.rational_structure.routes import calculation_parameters_routes as routes
from app.rational_structure.services.calculation_parameters_services import (
    TECHNOLOGY_COST_FACTORS,
    _technology_cost_factor_values,
    build_calculation_parameters_context,
    create_calculation,
)
from test_calculation_pages import calculation_database, database, http_client


def _calculation_page(monkeypatch, http_client):
    monkeypatch.setattr(routes, "render_template", render_template)
    client, _ = http_client
    context = build_calculation_parameters_context(1)
    response = client.get(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    )
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', html)
    assert token is not None
    return client, context, token.group(1), html


def test_cost_factors_render_in_centered_modal_with_expected_defaults(calculation_database, monkeypatch, http_client):
    _, context, _, html = _calculation_page(monkeypatch, http_client)

    assert 'id="technology-cost-factor-modal"' in html
    assert 'modal-dialog-centered modal-dialog-scrollable rs-cost-factor-modal-dialog' in html
    assert 'Коэффициент удорожания' in html
    assert '<th scope="col">Технологии</th><th scope="col">k</th>' in html
    assert [row["value"] for row in context["coefficient_rows"]] == [
        "1.37", "1.42", "1.08", "1.04", "1.08", "1.00",
    ]
    assert len(TECHNOLOGY_COST_FACTORS) == 6


def test_cost_factor_autosave_persists_and_audits_value(calculation_database, monkeypatch, http_client):
    client, context, csrf_token, _ = _calculation_page(monkeypatch, http_client)
    recorded = []
    monkeypatch.setattr(routes, "log_to_db", lambda *args, **kwargs: recorded.append((args, kwargs)))
    key = TECHNOLOGY_COST_FACTORS[0]["key"]

    response = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}",
        json={"database_version_id": "1", "parameter_key": key, "value": "1.55"},
        headers={"X-CSRFToken": csrf_token, "X-Requested-With": "XMLHttpRequest"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"ok": True, "value": "1.55"}
    assert _technology_cost_factor_values(context["calculation"])[key] == "1.55"
    db_parameter = RationalStructureCalculationParameter.query.filter_by(
        calculation_id=context["calculation"].id,
        parameter_key=key,
    ).one()
    assert str(db_parameter.value) == "1.5500000000"
    args, kwargs = recorded[0]
    assert args[1] == "Изменено значение расчета: АЭС"
    assert "было=1.37" in args[2]
    assert "стало=1.55" in args[2]
    assert "таблица=Коэффициент удорожания" in args[2]
    assert kwargs["entity_id"] == context["calculation"].id


def test_cost_factor_rejects_negative_values(calculation_database, monkeypatch, http_client):
    client, context, csrf_token, _ = _calculation_page(monkeypatch, http_client)
    key = TECHNOLOGY_COST_FACTORS[0]["key"]

    response = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}",
        json={"database_version_id": "1", "parameter_key": key, "value": "-0.5"},
        headers={"X-CSRFToken": csrf_token, "X-Requested-With": "XMLHttpRequest"},
    )

    assert response.status_code == 400
    assert response.get_json()["ok"] is False
    assert _technology_cost_factor_values(context["calculation"])[key] == "1.37"


def test_new_calculation_copies_custom_cost_factors(calculation_database, monkeypatch, http_client):
    client, context, csrf_token, _ = _calculation_page(monkeypatch, http_client)
    key = TECHNOLOGY_COST_FACTORS[2]["key"]
    response = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}",
        json={"database_version_id": "1", "parameter_key": key, "value": "1.23"},
        headers={"X-CSRFToken": csrf_token, "X-Requested-With": "XMLHttpRequest"},
    )
    assert response.status_code == 200
    next_calculation = create_calculation(1, "admin")

    assert _technology_cost_factor_values(next_calculation)[key] == "1.23"
