from decimal import Decimal
from types import SimpleNamespace

from app.rational_structure.services.calculation_parameters_services import (
    _lcoe_modernization_cost_for_technology,
    _technology_modernization_cost,
)


def test_technology_modernization_cost_uses_lcoe_derived_row_value():
    technology = SimpleNamespace(
        name="ВЭС",
        equipment_group_type_id=41,
        energy_zone_id=7,
    )
    parameters = {
        "rows": [{"key": "1039", "source_values": {"equipment-41": "57.75"}}],
        "columns": [{
            "key": "equipment-41",
            "label": "ВЭС",
            "group_columns": [{
                "key": "equipment-41",
                "group_id": 41,
                "energy_zone_id": 7,
                "power_range": "",
            }],
        }],
    }

    assert _lcoe_modernization_cost_for_technology(technology, parameters) == Decimal("57.75")


def test_modernization_formula_is_applied_to_all_technology_types():
    assert _technology_modernization_cost("ВЭС", Decimal("96.25")) == Decimal("57.750")
