# -*- coding: utf-8 -*-
"""Юнит-тесты JSON-выгрузки импорта/экспорта по зарубежным странам."""
from types import SimpleNamespace

from app.api.services import power_energy_export_import_country_exchange_services as svc


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *_args):
        return self

    def all(self):
        return self.rows


def test_country_dataset_uses_page_values_and_foreign_country_uuid(monkeypatch):
    monkeypatch.setattr(svc, "load_exchange_years", lambda _version_id: [2024, 2025])
    page_calls = []
    monkeypatch.setattr(
        svc,
        "get_ee_import_export_page_data",
        lambda **kwargs: page_calls.append(kwargs)
        or {
            "year_features": {2024: "Факт"},
            "hierarchy": [
                {
                    "rows": [
                        {
                            "country_id": 3,
                            "direction": "import",
                            "periods": {2024: "12.5", 2025: None},
                        },
                        {
                            "country_id": 3,
                            "direction": "export",
                            "periods": {2024: "-2.5"},
                        },
                        {
                            "country_id": 3,
                            "direction": "import",
                            "periods": {2024: "1.5"},
                        },
                    ]
                }
            ]
        },
    )
    model = type(
        "ForeignBorderCountryStub",
        (),
        {"query": _Query([SimpleNamespace(id=3, name="Норвегия", ref_uuid="country-uuid")])},
    )
    monkeypatch.setattr(svc, "ForeignBorderCountry", model)
    monkeypatch.setattr(svc, "version_filter", lambda *_args: True)
    monkeypatch.setattr(
        svc,
        "dataset_envelope",
        lambda dataset, **kwargs: {"dataset": dataset, **kwargs},
    )

    payload = svc.load_power_energy_export_import_country_dataset(
        version_id=46, year=2024
    )

    assert page_calls == [{
        "start_year": 2024,
        "end_year": 2024,
        "rounding_digits": 0,
        "version_id": 46,
    }]
    assert payload["dataset"] == "power_energy_export_import_country"
    assert payload["database_version"] == 46
    assert payload["comment"] == ""
    assert payload["rows"] == [
        {
            "Страна/ЕЭС": "Норвегия",
            "Год": 2024,
            "Энергия (экспорт), млн кВт•ч": 2.5,
            "Мощность (экспорт), МВт": None,
            "Энергия (импорт), млн кВт•ч": 14,
            "Мощность (импорт), МВт": None,
            "Тип инф.ИЭ": "фактический",
            "Сальдо переток мощности, МВт": None,
            "Сальдо переток энергии, млн кВт•ч": 11.5,
            "external_code": "country-uuid",
        }
    ]
