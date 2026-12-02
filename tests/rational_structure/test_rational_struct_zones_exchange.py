from datetime import date
from decimal import Decimal
from types import SimpleNamespace


def _patch_exchange_queries(monkeypatch, calculation, energy_zones=()):
    from app.api.services import rational_struct_zones_exchange_services as service

    queried_models = []

    class CalculationQuery:
        def filter_by(self, **kwargs):
            assert kwargs == {"database_version_id": 37}
            return self

        def order_by(self, expression):
            assert expression == calculation_model.id.desc()
            return self

        def first(self):
            return calculation

    class EnergyZoneQuery:
        def filter(self, expression):
            assert expression == ("database_version_id", 37)
            return self

        def all(self):
            return list(energy_zones)

    class Session:
        def query(self, model):
            queried_models.append(model)
            if model is calculation_model:
                return CalculationQuery()
            if model is energy_zone_model:
                return EnergyZoneQuery()
            raise AssertionError(f"Unexpected model: {model!r}")

    calculation_model = SimpleNamespace(
        id=SimpleNamespace(desc=lambda: "id_descending")
    )
    class VersionField:
        def __eq__(self, value):
            return ("database_version_id", value)

    energy_zone_model = SimpleNamespace(database_version_id=VersionField())
    monkeypatch.setattr(service, "RationalStructureCalculation", calculation_model)
    monkeypatch.setattr(service, "EnergyZone", energy_zone_model)
    monkeypatch.setattr(service, "resolve_database_version", lambda version_id: (37, "v37"))
    monkeypatch.setattr(service.db, "session", Session())
    return service, queried_models


def test_zones_dataset_uses_calculation_values_and_energy_zone_ref_uuid(monkeypatch):
    energy_zone = SimpleNamespace(number="1", ref_uuid="zone-ref-uuid")
    zone = SimpleNamespace(
        zone_number="1",
        damage_price=Decimal("200"),
        slope=Decimal("0.154"),
        forward_limit=Decimal("780"),
        reverse_limit=Decimal("765"),
    )
    calculation = SimpleNamespace(
        number=7,
        calculation_date=date(2026, 7, 1),
        zones=[zone],
    )
    service, queried_models = _patch_exchange_queries(
        monkeypatch, calculation, [energy_zone]
    )

    payload = service.load_rational_struct_zones_dataset(version_id=37)

    assert payload["dataset"] == "rational_struct_zones"
    assert payload["version"] == "№7 от 01.07.2026"
    assert payload["rows"] == [{
        "Ущербы по узлам": 200.0,
        "Коэффициенты наклона графиков нагрузки": 0.154,
        "Название зоны для рац.структуры": "z1",
        "Вектор МДП (0)": 780.0,
        "Вектор МДП (1)": 765.0,
        "Номер зоны для рац.структуры": 1,
        "external_code": "zone-ref-uuid",
    }]
    assert "external_code" in payload["comment"]
    assert "ref_uuid" in payload["comment"]
    assert "номер и дату расчета" in payload["comment"]
    assert queried_models == [service.RationalStructureCalculation, service.EnergyZone]


def test_zones_dataset_has_empty_rows_when_calculation_is_missing(monkeypatch):
    service, queried_models = _patch_exchange_queries(monkeypatch, None)

    payload = service.load_rational_struct_zones_dataset(version_id=37)

    assert payload["rows"] == []
    assert payload["version"] == ""
    assert "не найден" in payload["comment"]
    assert queried_models == [service.RationalStructureCalculation]


def test_zones_dataset_is_registered_as_a_live_dataset():
    from app.api.services.exchange_api_services import DATASET_LOADERS
    from app.api.services.output_documents_catalog import build_output_document_groups

    assert "rational_struct_zones" in DATASET_LOADERS
    calculation_group = next(
        group for group in build_output_document_groups(public_datasets=DATASET_LOADERS)
        if group["title"] == "rational_struct_calc"
    )
    item = next(
        item for item in calculation_group["files"]
        if item["dataset"] == "rational_struct_zones"
    )
    assert item["kind"] == "dataset"
    assert item["enabled"]
