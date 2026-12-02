from decimal import Decimal
from types import SimpleNamespace


def test_thermal_minimum_power_uses_zone_group_and_remaining_equipment_value(monkeypatch, app):
    from app.generation.services import lcoe_calculation_parameters
    from app.refdata.services import year_management_services
    from app.rational_structure.services import (
        calculation_parameters_services as calculation_services,
        territory_equipment_services,
        territory_input_page_services,
        territory_input_services,
    )
    import sqlalchemy

    class Inspector:
        @staticmethod
        def has_table(_name, schema=None):
            return True

    monkeypatch.setattr(sqlalchemy, "inspect", lambda _engine: Inspector())
    monkeypatch.setattr(
        territory_input_services,
        "build_territory_input_context",
        lambda _version, _zone, sheet: {"years": [2026, 2042]},
    )
    monkeypatch.setattr(
        territory_input_page_services,
        "territory_reference_years",
        lambda _version: ([2026, 2042], {2042: "план"}),
    )
    monkeypatch.setattr(
        year_management_services,
        "get_current_year_info",
        lambda _version: {"sipr_end": 2030},
    )
    groups = [SimpleNamespace(id=44, name="Блоки 150К")]
    source_technologies = [SimpleNamespace(id=5, name="ТЭС")]
    monkeypatch.setattr(
        territory_equipment_services,
        "load_territory_equipment_sources",
        lambda _version: ([object()], groups, source_technologies, [], 2025),
    )
    seen_zones = []

    def equipment_series(_runtime, _groups, _types, _powers, years, _base_year, zone_id, *, total_years):
        seen_zones.append((zone_id, years, total_years))
        amount = Decimal("123.45") if zone_id == 1 else Decimal("-67.85")
        return [{
            "key": (5, "газ", 44),
            "series": {"remaining": [amount]},
        }]

    monkeypatch.setattr(territory_equipment_services, "equipment_series", equipment_series)
    monkeypatch.setattr(calculation_services, "_closed_equipment_group_ids", lambda _groups, _version: set())
    monkeypatch.setattr(lcoe_calculation_parameters, "_lcoe_equipment_group_family", lambda _name: None)

    technologies = [
        SimpleNamespace(
            id=1, energy_zone_id=1, technology_type_id=5, fuel_category="gas",
            equipment_group_type_id=44,
        ),
        SimpleNamespace(
            id=2, energy_zone_id=2, technology_type_id=5, fuel_category="gas",
            equipment_group_type_id=44,
        ),
    ]

    from app.extensions import db
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    db.init_app(app)
    monkeypatch.setattr(db.session, "remove", lambda: None, raising=False)
    with app.app_context():
        result = calculation_services._thermal_minimum_power_from_territory(
            7, technologies, {5: "ТЭС"},
        )

    assert result == {
        1: (Decimal("123.45"), (("int", "44"),)),
        2: (0.4, (("int", "44"),)),
    }
    assert seen_zones == [
        (1, [2042], {2042: 2030}),
        (2, [2042], {2042: 2030}),
    ]


def test_automatic_pmin_refresh_replaces_stale_negative_value(monkeypatch):
    from app.rational_structure.services import calculation_parameters_services as services

    row = SimpleNamespace(
        id=1, energy_zone_id=2, technology_type_id=3, equipment_group_type_id=4,
        fuel_category="gas", planned_station_id=None, name="Group", technology_number=1,
        numeric_values={"minimum_power": -110.0},
    )
    monkeypatch.setattr(
        services,
        "_automatic_technology_values",
        lambda _version: {
            (2, 3, 4, "gas", False): {
                "numeric_values": {"minimum_power": 0.4},
                "technology_number": 1,
            },
        },
    )

    assert services._refresh_automatic_technology_values(
        SimpleNamespace(technologies=[row]), 1,
    )
    assert row.numeric_values["minimum_power"] == 0.4


def test_thermal_minimum_power_collapses_matching_family_and_blanks_zero(monkeypatch, app):
    from app.generation.services import lcoe_calculation_parameters
    from app.refdata.services import year_management_services
    from app.rational_structure.services import (
        calculation_parameters_services as calculation_services,
        territory_equipment_services,
        territory_input_page_services,
        territory_input_services,
    )
    import sqlalchemy

    class Inspector:
        @staticmethod
        def has_table(_name, schema=None):
            return True

    monkeypatch.setattr(sqlalchemy, "inspect", lambda _engine: Inspector())
    monkeypatch.setattr(
        territory_input_services,
        "build_territory_input_context",
        lambda _version, _zone, sheet: {"years": [2042]},
    )
    monkeypatch.setattr(territory_input_page_services, "territory_reference_years", lambda _version: ([], {}))
    monkeypatch.setattr(year_management_services, "get_current_year_info", lambda _version: {"sipr_end": None})
    groups = [SimpleNamespace(id=44, name="Блоки 150К")]
    source_technologies = [SimpleNamespace(id=5, name="ТЭС")]
    monkeypatch.setattr(
        territory_equipment_services,
        "load_territory_equipment_sources",
        lambda _version: ([object()], groups, source_technologies, [], 2025),
    )
    monkeypatch.setattr(
        territory_equipment_services,
        "equipment_series",
        lambda *_args, **_kwargs: [{
            "key": (5, "газ", "lcoe:family:open"),
            "series": {"remaining": [Decimal("0")]},
        }],
    )
    monkeypatch.setattr(calculation_services, "_closed_equipment_group_ids", lambda _groups, _version: set())
    monkeypatch.setattr(lcoe_calculation_parameters, "_lcoe_equipment_group_family", lambda _name: "family")

    row = SimpleNamespace(
        id=1, energy_zone_id=1, technology_type_id=5, fuel_category="gas",
        equipment_group_type_id=44,
    )

    from app.extensions import db
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    db.init_app(app)
    monkeypatch.setattr(db.session, "remove", lambda: None, raising=False)
    with app.app_context():
        result = calculation_services._thermal_minimum_power_from_territory(7, [row], {5: "ТЭС"})

    assert result == {1: (None, (("str", "lcoe:family:open"),))}


def test_collapsed_thermal_minimum_power_counts_each_territory_source_once(monkeypatch):
    from app.generation.services import lcoe_calculation_parameters
    from app.rational_structure.services import calculation_parameters_services

    monkeypatch.setattr(
        lcoe_calculation_parameters,
        "_lcoe_equipment_group_family",
        lambda _name: "family",
    )
    groups = {
        44: SimpleNamespace(name="Группа 1", technology_availability=SimpleNamespace(name="Открытая")),
        45: SimpleNamespace(name="Группа 2", technology_availability=SimpleNamespace(name="Открытая")),
    }

    def row(row_id, group_id, value, identity):
        text = format(value, "f")
        return {
            "id": row_id,
            "energy_zone_id": 1,
            "technology_type_name": "ТЭС",
            "equipment_group_type_id": group_id,
            "fuel_category": "gas",
            "is_closed": False,
            "planned_station_id": None,
            "name": f"Группа {group_id}",
            "aggregates": [],
            "numeric_values": {"minimum_power": text},
            "audit_numeric_values": {"minimum_power": text},
            "minimum_power_from_equipment": True,
            "minimum_power_source_identity": identity,
        }

    family_rows = [
        row(1, 44, Decimal("40.45"), (("str", "lcoe:family:open"),)),
        row(2, 45, Decimal("40.45"), (("str", "lcoe:family:open"),)),
    ]
    collapsed_family = calculation_parameters_services._collapse_thermal_equipment_rows(
        family_rows, groups,
    )[0]
    assert collapsed_family["numeric_values"]["minimum_power"] == "40.5"

    direct_rows = [
        row(3, 44, Decimal("10.1"), (("int", "44"),)),
        row(4, 45, Decimal("20.2"), (("int", "45"),)),
    ]
    collapsed_groups = calculation_parameters_services._collapse_thermal_equipment_rows(
        direct_rows, groups,
    )[0]
    assert collapsed_groups["numeric_values"]["minimum_power"] == "30.3"
