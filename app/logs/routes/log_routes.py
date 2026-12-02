from flask import Blueprint, render_template, request, url_for
from flask_login import current_user, login_required
from app.logs.models.log_model import Log
from app.extensions import db
from datetime import datetime, timezone, timedelta
from sqlalchemy import text
from urllib.parse import urlsplit

from app.auth.routes.decorators import roles_required
from app.logs.services.logging_service import PAGE_VIEW_ACTION_PREFIX, log_to_db
from app.logs.services.module_labels import MODULE_LABELS, SYSTEM_MODULE
from app.logs.services.user_activity import MOSCOW, log_period_filters, summarize_user_activity

logs_bp = Blueprint('logs', __name__)


def _parse_date_arg(raw: str):
    """Parse YYYY-MM-DD from query; return date or None."""
    raw = (raw or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


@logs_bp.route('/ui-event', methods=['POST'])
@login_required
def log_ui_event():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {"error": "invalid payload"}, 400

    origin_endpoint = str(payload.get("origin_endpoint") or "").strip()[:200]
    if not origin_endpoint or origin_endpoint == "logs.view_logs":
        return "", 204

    referrer_path = urlsplit(request.referrer or "").path
    if referrer_path == url_for("logs.view_logs"):
        return "", 204

    event_type = payload.get("event_type")
    if not isinstance(event_type, str) or event_type not in {"button_click", "tab_visit", "control_change"}:
        return {"error": "invalid event type"}, 400

    label = " ".join(str(payload.get("label") or "").split())[:250]
    if not label:
        return {"error": "missing label"}, 400

    page_title = " ".join(str(payload.get("page_title") or "").split())[:200]
    origin_path = str(payload.get("origin_path") or "").strip()[:500]
    if event_type == "tab_visit":
        action = f"Переход на вкладку: {label}"
    elif event_type == "control_change":
        action = f"Изменен элемент управления: {label}"
    else:
        action = f"Нажата кнопка: {label}"

    module_blueprint = origin_endpoint.rsplit(".", 1)[0] if "." in origin_endpoint else origin_endpoint
    module = MODULE_LABELS.get(module_blueprint, SYSTEM_MODULE)
    details = "; ".join(
        part for part in (
            f"page={page_title}" if page_title else "",
            f"endpoint={origin_endpoint}",
            f"url={origin_path}" if origin_path else "",
        ) if part
    )
    log_to_db(current_user, action, details=details, entity_type="ui_interaction", module=module)
    return "", 204


@logs_bp.get('/logs/activity')
@roles_required(['superadmin'])
def user_activity():
    date_from_raw = request.args.get('date_from', '').strip()
    date_to_raw = request.args.get('date_to', '').strip()
    if 'date_from' not in request.args and 'date_to' not in request.args:
        today = datetime.now(MOSCOW).date()
        date_from_raw = (today - timedelta(days=29)).isoformat()
        date_to_raw = today.isoformat()

    date_from = _parse_date_arg(date_from_raw)
    date_to = _parse_date_arg(date_to_raw)
    error = None
    rows = []
    if (date_from_raw and not date_from) or (date_to_raw and not date_to):
        error = 'Укажите корректные даты.'
    elif date_from and date_to and date_from > date_to:
        error = 'Дата начала не может быть позже даты окончания.'
    else:
        try:
            period_filters = log_period_filters(date_from, date_to)
        except OverflowError:
            error = 'Укажите даты в допустимом диапазоне.'
        else:
            rows = summarize_user_activity(period_filters)

    return render_template(
        'logs/user_activity.html', rows=rows, error=error,
        date_from=date_from.isoformat() if date_from else '',
        date_to=date_to.isoformat() if date_to else '',
    ), 400 if error else 200, {'Cache-Control': 'no-store'}


@logs_bp.route('/logs', methods=['GET'])
def view_logs():
    username_filter = request.args.get('username', '').strip()
    action_filter = request.args.get('action', '').strip()
    module_filter = request.args.get('module', '').strip()
    details_filter = request.args.get('details', '').strip()
    date_from_raw = request.args.get('date_from', '').strip()
    date_to_raw = request.args.get('date_to', '').strip()
    date_from = _parse_date_arg(date_from_raw)
    date_to = _parse_date_arg(date_to_raw)

    is_strict_admin = current_user.is_authenticated and 'superadmin' in current_user.role_names
    # Столбец «Версия» и фильтр по версии доступны всем; ранее – только superadmin
    database_version_filter = request.args.get('database_version_id', '').strip()
    sort_by = request.args.get('sort_by', 'timestamp')
    sort_dir = request.args.get('sort_dir', 'desc')
    per_page = request.args.get('per_page', 25, type=int)
    show_page_events = request.args.get('show_page_events', 'true').lower() == 'true'
    
    if per_page not in [10, 25, 50, 100]:
        per_page = 25

    query = Log.query
    
    # Посещения видны по умолчанию; скрываем их только по выбору пользователя.
    if not show_page_events:
        query = query.filter(~Log.action.ilike(f"{PAGE_VIEW_ACTION_PREFIX}%"))
    
    if module_filter:
        query = query.filter(Log.module == module_filter)
    if username_filter:
        query = query.filter(Log.username.ilike(f"%{username_filter}%"))
    if action_filter:
        query = query.filter(Log.action.ilike(f"%{action_filter}%"))
    if details_filter:
        query = query.filter(Log.details.ilike(f"%{details_filter}%"))
    if database_version_filter:
        try:
            database_version_id = int(database_version_filter)
        except (TypeError, ValueError):
            database_version_id = None
        if database_version_id:
            query = query.filter(Log.database_version_id == database_version_id)

    query = query.filter(*log_period_filters(date_from, date_to))

    if sort_by not in {'timestamp', 'username', 'module', 'database_version_id', 'action', 'details'}:
        sort_by = 'timestamp'
    column = getattr(Log, sort_by)
    query = query.order_by(db.desc(column) if sort_dir == 'desc' else db.asc(column))
    query = query.order_by(Log.timestamp.desc(), Log.id.desc())

    page = request.args.get('page', 1, type=int)
    logs = query.paginate(page=page, per_page=per_page, error_out=False)

    modules = [row[0] for row in db.session.query(Log.module).distinct().order_by(Log.module).all()]

    versions_map = {}
    database_versions = []
    from app.common.models.database_version_model import DatabaseVersion
    version_ids = {log.database_version_id for log in logs.items if log.database_version_id}
    if version_ids:
        try:
            versions = db.session.query(DatabaseVersion.id, DatabaseVersion.version_number).filter(
                DatabaseVersion.id.in_(version_ids)
            ).all()
            versions_map = {v.id: v.version_number for v in versions}
        except Exception:
            versions_map = {vid: str(vid) for vid in version_ids}
    try:
        database_versions = db.session.query(DatabaseVersion.id, DatabaseVersion.version_number).order_by(
            DatabaseVersion.version_number.asc()
        ).all()
    except Exception:
        database_versions = []

    for log in logs.items:
        ts = log.timestamp
        if ts is not None:
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            log.timestamp_msk = ts.astimezone(MOSCOW)
        else:
            log.timestamp_msk = None

        log.database_version_display = (
            versions_map.get(log.database_version_id, '–')
            if log.database_version_id
            else '–'
        )

    # ✦ Контрольные часы (один раз за запрос)
    db_now_utc  = db.session.execute(text("SELECT now() AT TIME ZONE 'UTC'")).scalar()
    db_now_msk  = db.session.execute(text("SELECT now() AT TIME ZONE 'Europe/Moscow'")).scalar()
    app_now_utc = datetime.now(timezone.utc)
    app_now_msk = app_now_utc.astimezone(MOSCOW)

    return render_template(
        'logs/logs.html',
        logs=logs,
        username_filter=username_filter,
        action_filter=action_filter,
        module_filter=module_filter,
        modules=modules,
        details_filter=details_filter,
        date_from=date_from_raw if date_from else '',
        date_to=date_to_raw if date_to else '',
        database_version_filter=database_version_filter,
        sort_by=sort_by,
        sort_dir=sort_dir,
        per_page=per_page,
        show_page_events=show_page_events,
        is_strict_admin=is_strict_admin,
        database_versions=database_versions,
        db_now_utc=db_now_utc, db_now_msk=db_now_msk,
        app_now_utc=app_now_utc, app_now_msk=app_now_msk
    )
