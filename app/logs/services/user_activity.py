from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import DateTime, and_, case, distinct, func, select, type_coerce

from app.auth.models.user_model import User
from app.extensions import db
from app.logs.models.log_model import Log
from app.logs.services.logging_service import PAGE_VIEW_ACTION_PREFIX
from app.logs.services.module_labels import MODULE_LABELS

MOSCOW = ZoneInfo("Europe/Moscow")

# Журнал хранит текст действий, а не тип операции. Учитываем известные
# формулировки аудита, но не попытки, диагностику или действия с интерфейсом.
_CHANGE_ACTION = (
    r"^(Создан[аоы]? |Добавлен[аоы]? |Обновлен[аоы]? |Удален[аоы]? |"
    r"Изменен[аоы]? |Сохранен[аоы]? |Изменение: |Изменения (в|на|по) |"
    r"Импорт (завершен|состава видов топлива из Excel завершен)|"
    r"Импорт: |Импорт Excel: (создано|обновлено) |Скопирован[аоы]? )"
)


def log_period_filters(date_from, date_to):
    filters = []
    if date_from:
        start = datetime.combine(date_from, time.min, tzinfo=MOSCOW)
        filters.append(Log.__table__.c.timestamp >= start.astimezone(timezone.utc))
    if date_to:
        stop = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=MOSCOW)
        filters.append(Log.__table__.c.timestamp < stop.astimezone(timezone.utc))
    return filters


def summarize_user_activity(period_filters):
    users = select(User.__table__.c.username).distinct().subquery()
    log = Log.__table__.c
    is_visit = log.action.startswith(PAGE_VIEW_ACTION_PREFIX)
    event_kind = case(
        (is_visit, "visit"),
        (log.action == "Успешный вход в систему", "login"),
        (and_(
            log.entity_type.is_distinct_from("ui_interaction"),
            log.action.regexp_match(_CHANGE_ACTION),
            ~log.action.startswith("Изменен элемент управления:"),
            ~log.action.startswith("Создан автоматический бэкап"),
        ), "change"),
    )
    events = select(log.username, log.timestamp, event_kind.label("kind")).where(
        *period_filters,
    ).subquery()
    totals = select(
        events.c.username,
        func.count().filter(events.c.kind == "login").label("logins"),
        func.count().filter(events.c.kind == "visit").label("visits"),
        func.count().filter(events.c.kind == "change").label("changes"),
        func.count(distinct(func.date(func.timezone(MOSCOW.key, events.c.timestamp)))).label("active_days"),
        func.max(events.c.timestamp).label("last_activity"),
    ).where(events.c.kind.is_not(None)).group_by(events.c.username).subquery()

    module_name = func.trim(log.module).label("module")
    visited = select(log.username, module_name).where(
        *period_filters, is_visit, module_name.not_in(("", MODULE_LABELS["start"])),
    ).distinct().order_by(log.username, module_name).subquery()
    modules = select(
        visited.c.username,
        func.aggregate_strings(visited.c.module, "\n").label("visited_modules"),
    ).group_by(visited.c.username).subquery()

    return db.session.execute(select(
        users.c.username,
        func.coalesce(totals.c.active_days, 0).label("active_days"),
        func.coalesce(totals.c.logins, 0).label("logins"),
        func.coalesce(totals.c.visits, 0).label("visits"),
        func.coalesce(totals.c.changes, 0).label("changes"),
        type_coerce(func.timezone(MOSCOW.key, totals.c.last_activity), DateTime).label("last_activity_msk"),
        modules.c.visited_modules,
    ).outerjoin(totals, users.c.username == totals.c.username).outerjoin(
        modules, users.c.username == modules.c.username,
    ).order_by(
        totals.c.last_activity.desc().nulls_last(), users.c.username,
    )).all()
