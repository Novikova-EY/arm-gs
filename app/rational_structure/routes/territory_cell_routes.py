from flask import current_app, jsonify, request
from flask_login import current_user, login_required
from flask_wtf.csrf import validate_csrf
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException
from wtforms.validators import ValidationError

from app.common.services.database_version_filter import get_current_db_version_id
from app.extensions import db
from app.rational_structure.access import rational_structure_edit_required
from app.rational_structure.routes import rational_structure_module_bp
from app.rational_structure.services.territory_cell_services import save_territory_cell
from app.rational_structure.services.territory_change_logging import log_territory_cell_change


@rational_structure_module_bp.route("/territory_inputs/cell", methods=["PATCH"], defaults={"kind": "inputs"})
@login_required
@rational_structure_edit_required
def update_territory_cell(kind):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ok=False, error="Ожидается объект JSON."), 400
    if current_app.config.get("WTF_CSRF_ENABLED", True):
        try:
            validate_csrf(request.headers.get("X-CSRFToken"))
        except ValidationError:
            return jsonify(ok=False, error="Обновите страницу: не удалось проверить CSRF-токен."), 400
    try:
        result = save_territory_cell(kind, data, get_current_db_version_id(), current_user.username)
    except (ValueError, HTTPException) as exc:
        db.session.rollback()
        return jsonify(ok=False, error=str(exc) if isinstance(exc, ValueError) else exc.description), getattr(exc, "code", 400)
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Ошибка автосохранения данных по территориям")
        return jsonify(ok=False, error="Ошибка базы данных. Значение не сохранено; повторите попытку."), 500
    field_label = "Значение" if data["field"] == "value" else "Примечание"
    if "year_values" not in result:
        log_territory_cell_change(
            current_user.username,
            version_id=data["database_version_id"],
            zone_label=result["zone_label"],
            sheet_label=result["sheet_label"],
            row_label=result["row_label"],
            field=field_label,
            old_value=result["old_value"],
            new_value=result["value"],
            year=data.get("year") if data["field"] == "value" else None,
            row_key=result["row_key"],
            record_id=result["record_id"],
        )
    return jsonify(ok=True, value=result["value"], **(
        {"year_values": result["year_values"]} if "year_values" in result else {}))
