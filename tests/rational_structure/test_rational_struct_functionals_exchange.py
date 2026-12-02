from datetime import date
from decimal import Decimal
from types import SimpleNamespace


def _patch_calculation_query(monkeypatch, result):
    from app.api.services import rational_struct_functionals_exchange_services as service

    calls = []

    class Query:
        def filter_by(self, **kwargs):
            calls.append(("filter_by", kwargs))
            return self

        def order_by(self, *args):
            calls.append(("order_by", args))
            return self

        def first(self):
            return result

    class Session:
        def query(self, model):
            calls.append(("query", model))
            return Query()

    calculation_model = SimpleNamespace(
        id=SimpleNamespace(desc=lambda: "id_descending")
    )
    monkeypatch.setattr(service, "RationalStructureCalculation", calculation_model)
    monkeypatch.setattr(service.db, "session", Session())
    return service, calls, calculation_model


def test_functionals_dataset_uses_latest_calculation_and_placeholder_codes(monkeypatch):
    calculation = SimpleNamespace(
        number=12,
        calculation_date=date(2026, 11, 25),
        functionals=[
            SimpleNamespace(name="Функционал A", unit="о.е.", maximum=Decimal("-2")),
            SimpleNamespace(name="Функционал B", unit="%", maximum=Decimal("5.25")),
        ],
    )
    service, calls, calculation_model = _patch_calculation_query(monkeypatch, calculation)

    payload = service.load_rational_struct_functionals_dataset(version_id=37)

    assert payload["dataset"] == "rational_struct_functionals"
    assert payload["version"] == "№12 от 25.11.2026"
    assert "external_code" in payload["comment"]
    assert "заглушка" in payload["comment"]
    assert "номер и дату расчета" in payload["comment"]
    assert payload["rows"] == [
        {
            "Имя функционала": "Функционал A",
            "Единица измерения функционала": "о.е.",
            "Максимальное значение функционала": -2.0,
            "external_code": "00000000-0000-0000-0008-000000000001",
        },
        {
            "Имя функционала": "Функционал B",
            "Единица измерения функционала": "%",
            "Максимальное значение функционала": 5.25,
            "external_code": "00000000-0000-0000-0008-000000000002",
        },
    ]
    assert calls == [
        ("query", calculation_model),
        ("filter_by", {"database_version_id": 37}),
        ("order_by", ("id_descending",)),
    ]


def test_functionals_dataset_is_empty_when_calculation_is_missing(monkeypatch):
    service, _, _ = _patch_calculation_query(monkeypatch, None)

    payload = service.load_rational_struct_functionals_dataset(version_id=37)

    assert payload["rows"] == []
    assert payload["version"] == ""
    assert "Расчет для выбранной версии" in payload["comment"]
