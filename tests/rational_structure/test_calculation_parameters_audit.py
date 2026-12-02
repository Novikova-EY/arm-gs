import re

import pytest
from flask.templating import render_template

from app.extensions import db
from app.logs.models.log_model import Log
from app.rational_structure.routes import calculation_parameters_routes as routes
from app.rational_structure.services.calculation_parameters_services import build_calculation_parameters_context
from test_calculation_pages import calculation_database, database, http_client


@pytest.fixture
def calculation_page(monkeypatch, http_client):
    monkeypatch.setattr(routes, "render_template", render_template)
    client, _ = http_client
    context = build_calculation_parameters_context(1)
    response = client.get(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}"
    )
    assert response.status_code == 200
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', response.get_data(as_text=True))
    assert token is not None
    return client, context, token.group(1)


def test_initial_calculation_is_audited_once(calculation_database, calculation_page):
    client, context, _ = calculation_page
    query = db.select(Log).where(Log.action == "Создан начальный расчет рациональной структуры")
    entry = db.session.scalars(query).one()
    assert entry.username == "Система"
    assert entry.database_version_id == 1 and entry.entity_id == context['calculation'].id
    assert "gsOptimisationMainParametersDelta" in entry.details
    assert client.get("/rational_structure/calculation_parameters").status_code == 200
    assert db.session.scalars(query).one().id == entry.id


def test_autosave_logs_previous_and_new_parameter_values(calculation_database, calculation_page, monkeypatch):
    client, context, csrf_token = calculation_page
    recorded = []
    monkeypatch.setattr(routes, "log_to_db", lambda *args, **kwargs: recorded.append((args, kwargs)))

    response = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}",
        json={
            "database_version_id": "1",
            "parameter_key": "gsOptimisationMainParametersDelta",
            "value": "1.35",
        },
        headers={"X-CSRFToken": csrf_token, "X-Requested-With": "XMLHttpRequest"},
    )

    assert response.status_code == 200
    assert len(recorded) == 1
    args, kwargs = recorded[0]
    assert args[1] == "Изменено значение расчета: Пред.дистанция в кластере"
    assert "было=1.2" in args[2]
    assert "стало=1.35" in args[2]
    assert f"id={context['calculation'].id}" in args[2]
    assert kwargs["entity_id"] == context["calculation"].id


def test_autosave_logs_table_cell_changes(calculation_database, calculation_page, monkeypatch):
    client, context, csrf_token = calculation_page
    recorded = []
    monkeypatch.setattr(routes, "log_to_db", lambda *args, **kwargs: recorded.append((args, kwargs)))
    functional = context["functional_rows"][0]

    response = client.post(
        f"/rational_structure/calculation_parameters?calculation_id={context['calculation'].id}",
        json={
            "database_version_id": "1",
            "table": "functional",
            "row_id": functional["id"],
            "field": "maximum",
            "value": "-2.75",
        },
        headers={"X-CSRFToken": csrf_token, "X-Requested-With": "XMLHttpRequest"},
    )

    assert response.status_code == 200
    assert len(recorded) == 1
    args, _ = recorded[0]
    assert args[1] == "Изменено значение расчета: Предельное значение"
    assert "таблица=Функционалы" in args[2]
    assert "функционал №1" in args[2]
    assert "было=-2" in args[2]
    assert "стало=-2.75" in args[2]


def test_create_calculation_log_identifies_created_calculation(calculation_database, calculation_page, monkeypatch):
    client, context, csrf_token = calculation_page
    recorded = []
    monkeypatch.setattr(routes, "log_to_db", lambda *args, **kwargs: recorded.append((args, kwargs)))

    response = client.post(
        "/rational_structure/calculation_parameters/new",
        data={"csrf_token": csrf_token, "database_version_id": "1"},
    )

    assert response.status_code == 302
    assert len(recorded) == 1
    args, kwargs = recorded[0]
    assert args[1] == "Создан расчет рациональной структуры"
    assert f"на основе расчета №{context['calculation'].number}" in args[2]
    assert "id=" in args[2]
    assert kwargs["entity_id"] is not None
