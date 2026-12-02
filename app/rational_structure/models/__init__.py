from .daily_graph_value_model import DailyGraphValue
from .daily_graph_zone_model import DailyGraphZone
from .equipment_technical_characteristic_model import EquipmentTechnicalCharacteristic
from .calculation_workbook_model import CalculationWorkbook
from .calculation_model import (
    RationalStructureCalculation,
    RationalStructureCalculationParameter,
    RationalStructureCalculationFunctional,
    RationalStructureCalculationZone,
    RationalStructureCalculationTransferSection,
    RationalStructureCalculationTransferCell,
    RationalStructureCalculationTechnology,
)
from .technical_inspection_code_model import TechnicalInspectionCode
from .territory_input_model import TerritoryInput
from .territory_discount_rate_model import TerritoryDiscountRate

# Старое имя используется сервисами импорта и страницами турбин.
TurbineTechnicalCharacteristic = EquipmentTechnicalCharacteristic

__all__ = [
    "CalculationWorkbook",
    "DailyGraphValue",
    "DailyGraphZone",
    "RationalStructureCalculation",
    "RationalStructureCalculationParameter",
    "RationalStructureCalculationFunctional",
    "RationalStructureCalculationZone",
    "RationalStructureCalculationTransferSection",
    "RationalStructureCalculationTransferCell",
    "RationalStructureCalculationTechnology",
    "EquipmentTechnicalCharacteristic",
    "TechnicalInspectionCode",
    "TerritoryInput",
    "TerritoryDiscountRate",
    "TurbineTechnicalCharacteristic",
]
