from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask
from flask_login import LoginManager

from app.logs.routes.log_routes import logs_bp
from app.logs.services.page_view_logging import init_page_view_logging, should_log_page_view
from app.logs.services.logging_service import PAGE_VIEW_ACTION_PREFIX


def test_ui_interaction_endpoint_logs_clicks_with_origin_module():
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
                "event_type": "button_click",
                "label": "  Сохранить   изменения ",
                "origin_endpoint": "fuel_bp.fuel_start",
                "page_title": "Топливо",
                "origin_path": "/fuel/",
            },
        )

    assert response.status_code == 204
    assert len(recorded) == 1
    args, kwargs = recorded[0]
    assert args[1] == "Нажата кнопка: Сохранить изменения"
    assert kwargs["module"] == "Топливо"
    assert kwargs["entity_type"] == "ui_interaction"
    assert "endpoint=fuel_bp.fuel_start" in kwargs["details"]
    assert "url=/fuel/" in kwargs["details"]


def test_ui_interaction_endpoint_logs_tab_visits():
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
                "event_type": "tab_visit",
                "label": "Структура данных",
                "origin_endpoint": "ecology_bp.gis_tes_fuel_comparison",
            },
        )

    assert response.status_code == 204
    assert recorded[0][0][1] == "Переход на вкладку: Структура данных"
    assert recorded[0][1]["module"] == "Экология"


def test_ui_interaction_endpoint_rejects_unknown_events():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test", LOGIN_DISABLED=True)
    LoginManager(app)
    app.register_blueprint(logs_bp, url_prefix="/log")

    with app.test_client() as client, patch(
        "app.logs.routes.log_routes.log_to_db"
    ) as log_to_db:
        response = client.post(
            "/log/ui-event",
            json={"event_type": "arbitrary", "label": "click", "origin_endpoint": "start.index"},
        )

    assert response.status_code == 400
    log_to_db.assert_not_called()


def test_ui_interaction_endpoint_skips_log_page_referrer():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test", LOGIN_DISABLED=True)
    LoginManager(app)
    app.register_blueprint(logs_bp, url_prefix="/log")

    with app.test_client() as client, patch(
        "app.logs.routes.log_routes.log_to_db"
    ) as log_to_db:
        response = client.post(
            "/log/ui-event",
            json={
                "event_type": "button_click",
                "label": "Apply",
                "origin_endpoint": "refdata_bp.refdata",
            },
            headers={"Referer": "http://localhost/log/logs"},
        )

    assert response.status_code == 204
    log_to_db.assert_not_called()


def test_page_view_logger_skips_the_logs_page():
    from flask import make_response, request as flask_request

    app = Flask(__name__)
    app.config.update(SECRET_KEY="test")
    app.register_blueprint(logs_bp, url_prefix="/log")
    init_page_view_logging(app)
    rule, _ = app.url_map.bind("localhost").match("/log/logs", return_rule=True)

    with app.test_request_context(
        "/log/logs",
        method="GET",
        headers={"Sec-Fetch-Dest": "document", "Accept": "text/html"},
    ), patch(
        "app.logs.services.page_view_logging.current_user",
        SimpleNamespace(is_authenticated=True, username="tester"),
    ), patch(
        "app.logs.services.logging_service.log_to_db"
    ) as log_to_db:
        flask_request.url_rule = rule
        response = make_response(
            "<!DOCTYPE html><html><head><title>Запись логов</title></head><body></body></html>"
        )
        assert should_log_page_view(flask_request, response) is False
        log_to_db.assert_not_called()


def test_page_view_logging_still_records_other_pages():
    app = Flask(__name__)
    app.config.update(SECRET_KEY="test")
    init_page_view_logging(app)

    @app.route("/other-page")
    def other_page():
        return "<!DOCTYPE html><html><head><title>Other</title></head><body></body></html>"

    recorded = []
    with app.test_client() as client, patch(
        "app.logs.services.page_view_logging.current_user",
        SimpleNamespace(is_authenticated=True, username="tester"),
    ), patch(
        "app.logs.services.logging_service.log_to_db",
        side_effect=lambda *args, **kwargs: recorded.append((args, kwargs)),
    ):
        response = client.get(
            "/other-page",
            headers={"Sec-Fetch-Dest": "document", "Accept": "text/html"},
        )

    assert response.status_code == 200
    assert recorded[0][0][1] == f"{PAGE_VIEW_ACTION_PREFIX}: Other"
