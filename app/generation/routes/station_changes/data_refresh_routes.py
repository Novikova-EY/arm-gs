"""Актуальность списка изменений станций и ручное обновление его кешей."""

from flask import g, jsonify, request, url_for
from flask_login import login_required

from app.common.services.data_refresh_history import (
    capture_history,
    history_response,
    history_revision,
    history_status,
)
from app.common.services.database_version_filter import get_current_db_version_id
from app.generation.routes.station_changes import station_changes_bp
from app.generation.services.station_services.aggregation_cache import clear_aggregation_cache


_PAGE_ENDPOINTS = frozenset({"station_changes_bp.station_changes_list"})


def _revision():
    return f"{get_current_db_version_id()}:history:{history_revision()}"


@station_changes_bp.before_request
def capture_station_changes_revision():
    if request.endpoint in _PAGE_ENDPOINTS:
        g.station_changes_history = capture_history("generation")
        g.station_changes_page_revision = _revision()


@station_changes_bp.context_processor
def inject_station_changes_refresh():
    if request.endpoint not in _PAGE_ENDPOINTS:
        return {}
    return {"station_changes_refresh": {
        "revision": g.station_changes_page_revision,
        "statusUrl": url_for("station_changes_bp.data_revision"),
        "refreshUrl": url_for("station_changes_bp.refresh_data"),
        "historyUrl": url_for("station_changes_bp.data_changes"),
        **g.get("station_changes_history", {}),
    }}


@station_changes_bp.after_request
def prevent_stale_station_changes_response(response):
    if request.endpoint in _PAGE_ENDPOINTS or request.endpoint == "station_changes_bp.data_changes":
        response.headers["Cache-Control"] = "no-store, private"
    return response


@station_changes_bp.route("/data-revision/", methods=["GET"])
@login_required
def data_revision():
    history = history_status("generation")
    response = jsonify(ok=True, revision=_revision(), **({"history": history} if history is not None else {}))
    response.headers["Cache-Control"] = "no-store, private"
    return response


@station_changes_bp.route("/refresh-data/", methods=["POST"])
@login_required
def refresh_data():
    clear_aggregation_cache()
    response = jsonify(ok=True, revision=_revision())
    response.headers["Cache-Control"] = "no-store, private"
    return response


@station_changes_bp.route("/data-changes/", methods=["GET"])
@login_required
def data_changes():
    return history_response("generation")
