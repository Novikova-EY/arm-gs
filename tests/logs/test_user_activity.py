from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from flask import Flask, render_template, template_rendered
from flask_login import LoginManager, UserMixin
from jinja2 import ChoiceLoader, DictLoader
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.logs.routes import log_routes
from app.logs.services.user_activity import MOSCOW
from config import SCHEMA_AUTH, SCHEMA_LOGS

REPORT = '/log/logs/activity'


class TestIdentity(UserMixin):
    __test__ = False

    def __init__(self, role):
        self.username = 'admin'
        self.roles = [SimpleNamespace(name=role)]


@pytest.fixture
def report_client(monkeypatch):
    application = Flask(__name__, template_folder=Path(__file__).resolve().parents[2] / 'app' / 'templates')
    application.config.update(TESTING=True, SECRET_KEY='test')
    application.jinja_loader = ChoiceLoader([
        DictLoader({'base.html': '{% block content %}{% endblock %}'}),
        application.jinja_loader,
    ])
    application.register_blueprint(log_routes.logs_bp, url_prefix='/log')
    manager = LoginManager(application)

    @manager.request_loader
    def load_identity(request):
        role = request.headers.get('X-Test-Role')
        return TestIdentity(role) if role else None

    engine = create_engine('sqlite://', execution_options={'schema_translate_map': {
        SCHEMA_AUTH: None, SCHEMA_LOGS: None,
    }})
    with engine.connect() as connection, Session(bind=connection) as session:
        def local_time(zone, utc_value):
            if utc_value is not None:
                return datetime.fromisoformat(utc_value).replace(tzinfo=timezone.utc).astimezone(
                    ZoneInfo(zone),
                ).replace(tzinfo=None).isoformat(sep=' ')

        connection.connection.create_function('timezone', 2, local_time)
        connection.exec_driver_sql('CREATE TABLE users (username TEXT NOT NULL)')
        connection.exec_driver_sql('CREATE TABLE logs (username TEXT, timestamp DATETIME, action TEXT, entity_type TEXT, module TEXT)')
        connection.exec_driver_sql('INSERT INTO users VALUES (?), (?), (?)', ('Активный', 'Неактивный', 'Активный'))
        connection.exec_driver_sql('INSERT INTO logs VALUES (?, ?, ?, ?, ?)', [
            ('Активный', '2026-11-26 20:59:59', 'Открыта страница: До периода', 'page', 'Экология'),
            ('Активный', '2026-11-26 21:00:00.000000', 'Успешный вход в систему', None, 'Авторизация'),
            ('Активный', '2026-11-27 01:00:00', 'Открыта страница: Виды топлива', 'page', 'Справочники'),
            ('Активный', '2026-11-27 01:30:00', 'Открыта страница: Годы', 'page', 'Справочники'),
            ('Активный', '2026-11-27 02:00:00', 'Открыта страница: Станции', 'page', 'Генерация, станции'),
            ('Активный', '2026-11-27 02:30:00', 'Открыта страница: Главная', 'page', 'Главная'),
            ('Активный', '2026-11-27 03:00:00', 'Открыта страница: Без модуля', 'page', None),
            ('Активный', '2026-11-27 04:00:00', 'Открыта страница: Пустой модуль', 'page', ' '),
            ('Активный', '2026-11-27 05:00:00', 'Сохранены изменения по типам', None, 'Топливо'),
            ('Активный', '2026-11-27 06:00:00', 'Изменений по типам не обнаружено', None, None),
            ('Активный', '2026-11-27 07:00:00', 'Добавлен фильтр', 'ui_interaction', 'Спрос'),
            ('Активный', '2026-11-27 08:00:00', 'Ошибка сохранения данных', None, None),
            ('Активный', '2026-11-27 20:59:59', 'Изменен элемент управления: Фильтр', None, None),
            ('Активный', '2026-11-27 21:00:00.000000', 'Удален тип агрегата', None, 'Топливо'),
            ('Система', '2026-11-27 09:00:00', 'Открыта страница: Нагрузки', 'page', 'Нагрузки'),
        ])
        monkeypatch.setattr(log_routes.db, 'session', session)
        monkeypatch.setattr(log_routes, 'render_template', render_template)
        contexts = []

        def record_context(_sender, template, context):
            contexts.append(context)

        with template_rendered.connected_to(record_context, application):
            yield application.test_client(), contexts
    engine.dispose()


@pytest.mark.parametrize('role', [None, 'editor', 'generation-admin'])
def test_summary_requires_exact_superadmin_role_even_for_username_admin(report_client, role):
    client, contexts = report_client
    response = client.get(REPORT, headers={'X-Test-Role': role} if role else {})
    assert response.status_code == 403
    assert not contexts


def test_summary_counts_moscow_day_and_retains_inactive_users(report_client):
    client, contexts = report_client
    response = client.get(REPORT, query_string={'date_from': '2026-11-27', 'date_to': '2026-11-27'},
                          headers={'X-Test-Role': 'superadmin'})
    assert response.status_code == 200
    assert response.cache_control.no_store
    assert [tuple(row) for row in contexts[-1]['rows']] == [
        ('Активный', 1, 1, 6, 1, datetime(2026, 11, 27, 8), 'Генерация, станции\nСправочники'),
        ('Неактивный', 0, 0, 0, 0, None, None),
    ]
    html = response.get_data(as_text=True)
    assert '27.11.2026 08:00:00' in html
    assert '>Посещенные модули</th>' in html
    active_row, inactive_row = html.split('>Активный</th>', 1)[1].split('>Неактивный</th>', 1)
    modules_cell = '<td class="text-center text-nowrap">'
    active_modules = active_row.split(modules_cell, 1)[1].split('</td>', 1)[0]
    assert [line.strip() for line in active_modules.splitlines() if line.strip()] == [
        '<div>Генерация, станции</div>', '<div>Справочники</div>',
    ]
    assert inactive_row.split(modules_cell, 1)[1].split('</td>', 1)[0].strip() == '–'


def test_summary_supports_open_periods_and_defaults_to_30_days(report_client):
    client, contexts = report_client
    headers = {'X-Test-Role': 'superadmin'}
    today = datetime.now(MOSCOW).date()
    assert client.get(REPORT, headers=headers).status_code == 200
    assert contexts[-1]['date_from'] == (today - timedelta(days=29)).isoformat()
    assert contexts[-1]['date_to'] == today.isoformat()

    assert client.get(REPORT, query_string={'date_from': '', 'date_to': ''}, headers=headers).status_code == 200
    assert contexts[-1]['date_from'] == contexts[-1]['date_to'] == ''
    assert tuple(contexts[-1]['rows'][0]) == (
        'Активный', 3, 1, 7, 2, datetime(2026, 11, 28), 'Генерация, станции\nСправочники\nЭкология',
    )


@pytest.mark.parametrize('start,end', [('2026-11-28', '2026-11-27'), ('2026-02-30', ''), ('', '9999-12-31')])
def test_invalid_period_shows_error_without_results(report_client, start, end):
    client, contexts = report_client
    response = client.get(REPORT, query_string={'date_from': start, 'date_to': end},
                          headers={'X-Test-Role': 'superadmin'})
    assert response.status_code == 400
    assert contexts[-1]['error']
    assert not contexts[-1]['rows']
