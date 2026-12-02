from types import SimpleNamespace

from flask import Flask, g


def test_load_generation_machines_changes_uses_version_and_page_event_rows(
    monkeypatch,
):
    from app.api.services import generation_machines_changes_exchange_services as svc

    station = SimpleNamespace(
        name="Станция",
        external_code="station-code",
        group=SimpleNamespace(name="Группа станции"),
        machines=[
            SimpleNamespace(
                machine_number=1,
                machine_name="Агрегат",
                display_name="Объект рынка",
                machine_group="Группа 1",
                external_code="machine-code",
                tes_machine_type=SimpleNamespace(name="Тип ТЭС"),
                machine_type=None,
                powers_by_year=[
                    {"year": 2032, "event": "commission", "p_ust": 10},
                    {
                        "year": 2037,
                        "event": "before_modernization",
                        "p_ust": 20,
                    },
                    {
                        "year": 2037,
                        "event": "after_modernization",
                        "p_ust": 30,
                        "display_machine_name": "Новый объект",
                    },
                    {"year": 2037, "event": "change_power", "p_ust": 10},
                ],
            )
        ],
    )
    source_calls = []

    monkeypatch.setattr(
        svc, "resolve_database_version", lambda version_id: (46, "ГС 2042")
    )
    monkeypatch.setattr(
        svc, "exchange_years_bounds", lambda version_id: (2023, 2042)
    )
    monkeypatch.setattr(
        svc,
        "get_year_feature_dict",
        lambda: {2023: "факт", 2024: "текущий (оценка)", 2025: "план"},
    )

    def load_source(**kwargs):
        source_calls.append((g.current_db_version, kwargs))
        return {"stations": {"stations": [station]}}

    monkeypatch.setattr(svc, "_load_station_changes_data", load_source)

    app = Flask(__name__)
    with app.app_context():
        g.current_db_version = 37
        payload = svc.load_generation_machines_changes_dataset(version_id=46)
        assert g.current_db_version == 37

    assert source_calls == [
        (
            46,
            {
                "filters": {"changes_mode": "plan"},
                "per_page": "all",
                "page": 1,
                "rounding_digits": 1,
                "start_year": 2023,
                "end_year": 2042,
                "show_all": True,
            },
        )
    ]
    assert payload["dataset"] == "generation_machines_changes"
    assert payload["database_version"] == 46
    assert payload["version_number"] == "ГС 2042"
    assert payload["version"] == 46
    assert payload["comment"] == ""
    assert len(payload["rows"]) == 4

    commissioning, before, after, delta = payload["rows"]
    assert commissioning["Ввод мощности, МВт"] == 10.0
    assert commissioning["Вывод из эксплуатации, МВт"] == 0.0
    assert commissioning["Последний отчетный год (факт)"] == 2023
    assert commissioning["Наименование группы генерирующих объектов"] == "Группа 1"
    assert commissioning["Генерирующий объект оптового/розничного рынка"] == (
        "Объект рынка"
    )
    assert commissioning["Тип генерирующего объекта"] == "Тип ТЭС"
    assert commissioning["external_code"] == "machine-code"
    assert commissioning["station_external_code"] == "station-code"
    assert before["До модернизации, МВт"] == 20.0
    assert after["После модернизации, МВт"] == 30.0
    assert after["Генерирующий объект оптового/розничного рынка"] == "Новый объект"
    assert delta["Изменение мощности, МВт"] == 10.0
