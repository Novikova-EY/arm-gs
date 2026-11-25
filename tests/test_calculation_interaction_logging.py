from unittest.mock import patch

from flask import Flask
from flask_login import LoginManager

from app.logs.routes.log_routes import logs_bp


def test_ui_interaction_endpoint_logs_calculation_selection():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test", LOGIN_DISABLED=True)
    LoginManager(app)
    app.register_blueprint(logs_bp, url_prefix="/log")
    recorded = []

    with app.test_client() as client, patch(
        "app.logs.routes.log_routes.log_to_db",
        side_effect=lambda *args, **kwargs: recorded.append((args, kwargs)),
    ):
        response = client.post(
            "/log/ui-event",
            json={
                "event_type": "control_change",
                "label": "Выбран расчет: №2 от 17.11.2026",
                "origin_endpoint": "rational_structure_module_bp.calculation_parameters",
                "page_title": "Данные для расчета рациональной структуры",
                "origin_path": "/rational_structure/calculation_parameters",
            },
        )

    assert response.status_code == 204
    assert len(recorded) == 1
    args, kwargs = recorded[0]
    assert args[1] == "Изменен элемент управления: Выбран расчет: №2 от 17.11.2026"
    assert kwargs["module"] == "Рациональная структура"
    assert kwargs["entity_type"] == "ui_interaction"
    assert "endpoint=rational_structure_module_bp.calculation_parameters" in kwargs["details"]
