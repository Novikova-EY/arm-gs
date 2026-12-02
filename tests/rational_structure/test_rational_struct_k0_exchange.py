from datetime import date
from types import SimpleNamespace


def _patch_calculation_query(monkeypatch, result):
    from app.api.services import rational_struct_k0_exchange_services as service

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


def test_k0_dataset_exports_only_active_matrix_cells_with_placeholder_codes(monkeypatch):
    calculation = SimpleNamespace(
        number=12,
        calculation_date=date(2026, 11, 25),
        transfer_sections=[
            SimpleNamespace(name="z1--z3", cells=[
                SimpleNamespace(membership=1, energy_zone=SimpleNamespace(number="3")),
                SimpleNamespace(membership=0, energy_zone=SimpleNamespace(number="4")),
            ]),
            SimpleNamespace(name="2", cells=[
                SimpleNamespace(membership=1, energy_zone=SimpleNamespace(number="2")),
                SimpleNamespace(membership=1, energy_zone=SimpleNamespace(number="4")),
            ]),
        ],
    )
    service, calls, calculation_model = _patch_calculation_query(monkeypatch, calculation)

    payload = service.load_rational_struct_k0_dataset(version_id=37)

    assert payload["dataset"] == "rational_struct_k0"
    assert payload["version"] == "№12 от 25.11.2026"
    assert "external_code" in payload["comment"]
    assert "заглушка" in payload["comment"]
    assert "номер и дату расчета" in payload["comment"]
    assert payload["rows"] == [
        {
            "gs_k0_koef": 1.0,
            "Имя зоны начала (k0)": "z1",
            "Имя зоны конца (k0)": "z3",
            "external_code": "00000000-0000-0000-0010-000000000001",
        },
        {
            "gs_k0_koef": 1.0,
            "Имя зоны начала (k0)": "z2",
            "Имя зоны конца (k0)": "z2",
            "external_code": "00000000-0000-0000-0010-000000000002",
        },
        {
            "gs_k0_koef": 1.0,
            "Имя зоны начала (k0)": "z2",
            "Имя зоны конца (k0)": "z4",
            "external_code": "00000000-0000-0000-0010-000000000003",
        },
    ]
    assert calls == [
        ("query", calculation_model),
        ("filter_by", {"database_version_id": 37}),
        ("order_by", ("id_descending",)),
    ]


def test_k0_dataset_is_empty_when_calculation_is_missing(monkeypatch):
    service, _, _ = _patch_calculation_query(monkeypatch, None)

    payload = service.load_rational_struct_k0_dataset(version_id=37)

    assert payload["rows"] == []
    assert payload["version"] == ""
    assert "не найден" in payload["comment"]
    assert "external_code" in payload["comment"]


def test_k0_dataset_is_registered_as_a_live_dataset():
    from app.api.services.exchange_api_services import DATASET_LOADERS
    from app.api.services.output_documents_catalog import build_output_document_groups

    assert "rational_struct_k0" in DATASET_LOADERS
    calculation_group = next(
        group for group in build_output_document_groups(public_datasets=DATASET_LOADERS)
        if group["title"] == "rational_struct_calc"
    )
    item = next(
        item for item in calculation_group["files"]
        if item["dataset"] == "rational_struct_k0"
    )
    assert item["kind"] == "dataset"
    assert item["enabled"] is True
