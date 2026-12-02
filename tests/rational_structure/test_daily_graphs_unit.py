# -*- coding: utf-8 -*-
"""Проверки хранения и маршрутов суточных графиков."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask, render_template
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader
import pytest

import app.electrical_intensity.models  # noqa: F401
from app.rational_structure.models.daily_graph_value_model import DailyGraphValue
from app.rational_structure.models.daily_graph_zone_model import DailyGraphZone
from app.rational_structure.routes import daily_graph_routes as routes
from app.rational_structure.services import daily_graph_services as services
from app.refdata.models.energy_systems.energy_zone_model import EnergyZone


class FakeResult:
    def __init__(self, values):
        self._values = values

    def all(self):
        return self._values


class FakeSession:
    def __init__(self, zones=(), values=(), save_item=None, energy_zones=None):
        self.zones = list(zones)
        self.values = list(values)
        self.energy_zones = energy_zones or [
            SimpleNamespace(number=str(number), name=f"Справочник зона {number}")
            for number in range(1, 14)
        ]
        self.save_item = save_item
        self.added = []
        self.inserted = []
        self.commits = 0

    def scalars(self, statement):
        entity = statement.column_descriptions[0]["entity"]
        if entity is EnergyZone:
            return FakeResult(self.energy_zones)
        return FakeResult(self.zones if entity is DailyGraphZone else self.values)

    def execute(self, _statement):
        return FakeResult([])

    def add(self, item):
        self.added.append(item)

    def flush(self):
        pass

    def bulk_insert_mappings(self, model, rows):
        self.inserted.append((model, rows))

    def scalar(self, _statement):
        return self.save_item

    def commit(self):
        self.commits += 1



@pytest.fixture(autouse=True)
def active_refdata_version(monkeypatch):
    monkeypatch.setattr(services, "get_current_db_version_id", lambda: 46)


def test_ensure_daily_graph_data_seeds_all_values_without_overwriting(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(services, "db", SimpleNamespace(session=session))

    inserted_count = services.ensure_daily_graph_data()

    assert inserted_count == 13 * 12 * 24
    assert len(session.added) == 13
    assert session.added[0].name == "Справочник зона 1"
    model, rows = session.inserted[0]
    assert model is DailyGraphValue
    assert len(rows) == 13 * 12 * 24
    assert rows[0] == {
        "zone_number": 1,
        "month_number": 1,
        "hour_number": 1,
        "value": Decimal("0.937"),
    }
    assert rows[-1]["zone_number"] == 13
    assert rows[-1]["month_number"] == 12
    assert rows[-1]["hour_number"] == 24
    assert rows[-1]["value"] == Decimal("0.862")


def test_daily_graphs_page_data_returns_sorted_rows_for_all_months(monkeypatch):
    session = FakeSession(
        zones=[DailyGraphZone(zone_number=1, name="Первая"), DailyGraphZone(zone_number=2, name="Вторая")],
        values=[
            DailyGraphValue(zone_number=2, month_number=4, hour_number=2, value=Decimal("0.75")),
            DailyGraphValue(zone_number=1, month_number=4, hour_number=1, value=Decimal("1.000")),
            DailyGraphValue(zone_number=1, month_number=5, hour_number=1, value=Decimal("0.8")),
        ],
    )
    monkeypatch.setattr(services, "db", SimpleNamespace(session=session))

    month_groups = services.daily_graphs_page_data()

    assert len(month_groups) == 12
    assert month_groups[3]["name"] == "Апрель"
    assert [row["number"] for row in month_groups[3]["zones"]] == [1, 2]
    assert month_groups[3]["zones"][0]["name"] == "Справочник зона 1"
    assert month_groups[3]["zones"][1]["name"] == "Справочник зона 2"
    assert month_groups[3]["zones"][0]["values"][0] == "1"
    assert month_groups[3]["zones"][1]["values"][1] == "0.75"
    assert len(month_groups[3]["zones"][0]["values"]) == 24
    assert month_groups[4]["zones"][0]["values"][0] == "0.8"


def test_daily_graph_export_dataset_uses_profile_values_ref_uuids_and_year_stubs(monkeypatch):
    session = FakeSession(
        values=[
            DailyGraphValue(zone_number=1, month_number=1, hour_number=1, value=Decimal("0.937")),
            DailyGraphValue(zone_number=1, month_number=1, hour_number=2, value=Decimal("0.924")),
            DailyGraphValue(zone_number=1, month_number=12, hour_number=24, value=Decimal("0.862")),
            DailyGraphValue(zone_number=2, month_number=1, hour_number=1, value=Decimal("0.906")),
        ]
    )
    monkeypatch.setattr(services, "db", SimpleNamespace(session=session))
    metadata_payload = {
        "version": "№1 от 17.11.2026",
        "rows": [
            {"Номер зоны для рац.структуры": 1, "external_code": "zone-1-ref-uuid"},
            {"Номер зоны для рац.структуры": 2, "external_code": "zone-2-ref-uuid"},
        ],
    }
    with patch(
        "app.api.services.rational_struct_zones_exchange_services.load_rational_struct_zones_dataset",
        return_value=metadata_payload,
    ) as load_metadata:
        dataset = services.daily_graph_export_dataset(database_version=37)

    assert load_metadata.call_args.kwargs == {"version_id": 37}
    assert dataset["dataset"] == "rational_struct_load_graf_import_to_java"
    assert dataset["version"] == "№1 от 17.11.2026"
    assert dataset["comment"] == (
        "Выгружаются значения из таблицы «Суточные графики» выбранного расчета. "
        "external_code передает ref_uuid энергозоны из справочника «Энергозоны». "
        "Поле version содержит номер и дату расчета."
    )
    expected_rows = []
    for zone_number, external_code, profile in (
        (1, "zone-1-ref-uuid", [(1, 0.937), (2, 0.924), (288, 0.862)]),
        (2, "zone-2-ref-uuid", [(1, 0.906)]),
    ):
        for period, value in profile:
            expected_rows.append(
                {
                    "Код энергозоны": zone_number,
                    "Год": "2017–2020",
                    "Период": period,
                    "Значение нагрузки, МВт": value,
                    "external_code": external_code,
                }
            )
    assert dataset["rows"] == expected_rows


def test_daily_graph_mock_export_route_returns_fresh_json():
    app = Flask(__name__)
    dataset = {"dataset": "rational_struct_load_graf_import_to_java", "rows": []}
    commits = []
    fake_db = SimpleNamespace(session=SimpleNamespace(commit=lambda: commits.append(True)))
    with (
        app.test_request_context("/static/mocks/rational_struct_load_graf_import_to_java.json"),
        patch.object(routes, "db", fake_db),
        patch.object(routes, "ensure_daily_graph_data") as ensure,
        patch.object(routes, "daily_graph_export_dataset", return_value=dataset),
    ):
        response = routes.daily_graphs_mock_export.__wrapped__()

    assert response.get_json() == dataset
    assert response.headers["Cache-Control"] == "no-store"
    ensure.assert_called_once_with()
    assert commits == [True]


def test_save_daily_graph_value_accepts_decimal_comma(monkeypatch):
    item = SimpleNamespace(value=Decimal("0.5"))
    session = FakeSession(save_item=item)
    monkeypatch.setattr(services, "db", SimpleNamespace(session=session))

    saved = services.save_daily_graph_value(3, 2, 24, "0,875")

    assert saved == Decimal("0.875")
    assert item.value == Decimal("0.875")
    assert session.commits == 1


@pytest.mark.parametrize(
    "zone, month, hour, value",
    [(0, 1, 1, "1"), (1, 13, 1, "1"), (1, 1, 25, "1"), (1, 1, 1, "-0.1"), (1, 1, 1, "NaN")],
)
def test_save_daily_graph_value_rejects_invalid_coordinates_and_values(
    monkeypatch, zone, month, hour, value
):
    session = FakeSession()
    monkeypatch.setattr(services, "db", SimpleNamespace(session=session))

    with pytest.raises(ValueError):
        services.save_daily_graph_value(zone, month, hour, value)
    assert session.commits == 0


def test_daily_graph_template_renders_values_from_zone_mapping():
    app = Flask(__name__)
    template_dir = Path(__file__).resolve().parents[2] / "app" / "templates"
    app.jinja_loader = ChoiceLoader(
        [
            DictLoader({"base.html": "{% block content %}{% endblock %}"}),
            FileSystemLoader(template_dir),
        ]
    )

    with app.test_request_context("/rational_structure/daily_graphs"):
        html = render_template(
            "rational_structure/daily_graphs.html",
            page_title="Суточные графики",
            month_groups=[
                {
                    "number": 1,
                    "name": "Январь",
                    "zones": [{"number": 1, "name": "Тестовая зона", "values": ["0.937"]}],
                },
                {
                    "number": 2,
                    "name": "Февраль",
                    "zones": [{"number": 1, "name": "Тестовая зона", "values": ["0.812"]}],
                },
            ],
            can_edit=False,
            current_user=SimpleNamespace(is_authenticated=True),
            url_for=lambda endpoint, **kwargs: f"/{endpoint}",
        )

    assert 'href="/daily_graphs_mock_export"' in html
    assert "Январь" in html
    assert "Февраль" in html
    assert html.count('class="daily-graphs-value-readonly"') == 2
    assert "0.937" in html
    assert "0.812" in html


def test_daily_graph_page_route_passes_data_for_all_months():
    app = Flask(__name__)
    fake_db = SimpleNamespace(session=SimpleNamespace(commit=lambda: None))
    month_groups = [
        {
            "number": month_number,
            "name": month_name,
            "zones": [{"number": 1, "name": "Кольско-Карельская", "values": ["0.937"] * 24}],
        }
        for month_number, month_name in ((1, "Январь"), (2, "Февраль"))
    ]
    with (
        app.test_request_context("/rational_structure/daily_graphs?month=13"),
        patch.object(routes, "db", fake_db),
        patch.object(routes, "ensure_daily_graph_data") as ensure,
        patch.object(routes, "daily_graphs_page_data", return_value=month_groups) as get_month_groups,
        patch.object(routes, "can_edit_rational_structure", return_value=False),
        patch.object(routes, "render_template", return_value="page") as render,
    ):
        response = routes.daily_graphs.__wrapped__()

    assert response == "page"
    ensure.assert_called_once_with()
    get_month_groups.assert_called_once_with()
    assert render.call_args.kwargs["month_groups"] == month_groups
    assert render.call_args.kwargs["can_edit"] is False


def test_daily_graph_update_route_forbids_read_only_users():
    app = Flask(__name__)
    with (
        app.test_request_context(
            "/rational_structure/daily_graphs/value",
            method="PATCH",
            json={"zone_number": 1, "month_number": 1, "hour_number": 1, "value": "0.9"},
        ),
        patch.object(routes, "can_edit_rational_structure", return_value=False),
        patch.object(routes, "save_daily_graph_value") as save,
    ):
        response, status = routes.daily_graphs_update_value.__wrapped__()

    assert status == 403
    assert response.get_json() == {"ok": False, "error": "Недостаточно прав для редактирования."}
    save.assert_not_called()


def test_daily_graph_update_route_saves_the_requested_cell():
    app = Flask(__name__)
    with (
        app.test_request_context(
            "/rational_structure/daily_graphs/value",
            method="PATCH",
            json={"zone_number": 4, "month_number": 8, "hour_number": 19, "value": "0,91"},
        ),
        patch.object(routes, "can_edit_rational_structure", return_value=True),
        patch.object(routes, "save_daily_graph_value", return_value=Decimal("0.91")) as save,
    ):
        response = routes.daily_graphs_update_value.__wrapped__()

    assert response.get_json() == {"ok": True, "value": "0.91"}
    save.assert_called_once_with(4, 8, 19, "0,91")
