from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from app.power_demand.services import demand_summary_services as summary
from app.power_demand.models.territories.regional_district_demand_parameter_model import (
    RegionalDistrictDemandParameter,
)
from app.power_demand.models.energy_systems.regional_energy_system_demand_parameter_model import (
    RegionalEnergySystemDemandParameter,
)
from app.power_demand.models.energy_systems.union_energy_system_demand_parameter_model import (
    UnionEnergySystemDemandParameter,
)
from app.power_demand.models.energy_systems.energy_system_type_demand_parameter_model import (
    EnergySystemTypeDemandParameter,
)


def _slice(*, year: int | None, value: Decimal, historical: bool = False):
    return SimpleNamespace(
        is_historical_maximum=historical,
        year_number=year,
        combined_on_es=value,
    )


def test_coeff_plan_max_power_uses_subject_oes_and_ees_sums_only_for_plan_years():
    years = [2024, 2025]
    res_max = {
        "demand_model_name": RegionalEnergySystemDemandParameter.__name__,
        "parameter_key": "max_power",
        "pd_coeff_max_power_formula_kind": "res_subject_combined_on_es",
        "pd_max_power_source_hist_value": "80",
        "pd_max_power_source_hist_tooltip": "80",
        "pd_max_power_source_year_values": ["100", "110"],
        "pd_max_power_source_year_tooltips": ["100", "110"],
        "year_values": ["30", "60"],
        "year_numeric_tooltips": ["30", "60"],
        "pd_res_subject_combined_on_es_year_values": [None, "300"],
    }
    ues_max = {
        "demand_model_name": UnionEnergySystemDemandParameter.__name__,
        "parameter_key": "max_power",
        "pd_coeff_max_power_formula_kind": "oes_res_combined_on_oes",
        "id_union_energy_system": 7,
        "perimeter_variant_code": None,
        "pd_max_power_source_year_values": ["400", "500"],
        "pd_max_power_source_year_tooltips": ["400", "500"],
        "year_values": ["400", "500"],
        "year_numeric_tooltips": ["400", "500"],
    }
    ees_max = {
        "demand_model_name": EnergySystemTypeDemandParameter.__name__,
        "parameter_key": "max_power",
        "entity_kind": "oes_top_aggregate",
        "pd_coeff_max_power_formula_kind": "ees_oes_combined_on_ees",
        "perimeter_variant_code": None,
        "pd_max_power_source_year_values": ["900", "1000"],
        "pd_max_power_source_year_tooltips": ["900", "1000"],
        "year_values": ["900", "1000"],
        "year_numeric_tooltips": ["900", "1000"],
    }
    rows = [
        res_max,
        ues_max,
        {
            "demand_model_name": RegionalEnergySystemDemandParameter.__name__,
            "parameter_key": "combined_on_oes",
            "id_union_energy_system": 7,
            "id_regional_energy_system": 1,
            "year_values": ["40", "50"],
            "year_numeric_tooltips": ["40", "50"],
        },
        {
            "demand_model_name": RegionalEnergySystemDemandParameter.__name__,
            "parameter_key": "combined_on_oes",
            "id_union_energy_system": 7,
            "id_regional_energy_system": 2,
            "year_values": ["60", "70"],
            "year_numeric_tooltips": ["60", "70"],
        },
        ees_max,
        {
            "demand_model_name": UnionEnergySystemDemandParameter.__name__,
            "parameter_key": "combined_on_ees",
            "id_union_energy_system": 7,
            "year_values": ["10", "23"],
            "year_numeric_tooltips": ["10", "23"],
        },
        {
            "demand_model_name": UnionEnergySystemDemandParameter.__name__,
            "parameter_key": "combined_on_ees",
            "id_union_energy_system": 8,
            "year_values": ["20", "31"],
            "year_numeric_tooltips": ["20", "31"],
        },
    ]

    with patch.object(
        summary,
        "_union_energy_system_ids_for_energy_system_type",
        return_value=frozenset({7, 8}),
    ):
        summary._apply_coeff_plan_max_power_formulas(
            rows,
            years,
            {2024: False, 2025: True},
            rounding_digits=1,
            active_summary="oes",
        )

    assert res_max["hist_value"] == "80"
    assert res_max["year_values"] == ["100", "300"]
    assert ues_max["year_values"] == ["400", "120"]
    assert ees_max["year_values"] == ["900", "54"]


def test_multi_subject_res_max_power_is_sum_of_subject_combined_on_es():
    districts = [SimpleNamespace(id=1), SimpleNamespace(id=2)]
    demand_rows = {
        1: [_slice(year=None, value=Decimal("10.25"), historical=True),
            _slice(year=2025, value=Decimal("100.125"))],
        2: [_slice(year=None, value=Decimal("20.35"), historical=True),
            _slice(year=2025, value=Decimal("200.125"))],
    }

    with patch.object(
        summary.dps,
        "get_demand_rows",
        side_effect=lambda model, fk, parent_id: demand_rows[parent_id],
    ) as get_rows:
        totals = summary._sum_subject_combined_on_es_by_slice(districts)

    assert get_rows.call_args_list[0].args == (
        RegionalDistrictDemandParameter,
        "id_regional_district",
        1,
    )
    assert totals == {
        "hist": Decimal("30.60"),
        2025: Decimal("300.250"),
    }

    entity = summary.SummaryEntity(
        label="Тестовая РЭС",
        depth=1,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[],
        demand_model_name=RegionalEnergySystemDemandParameter.__name__,
        parent_fk_column="id_regional_energy_system",
        parent_id=3,
        id_regional_energy_system=3,
        res_max_power_from_subject_combined_on_es=totals,
    )
    row = summary._flatten_entity(entity, [2025, 2026], rounding_digits=1)[0]

    assert row["hist_value"] == "30,6"
    assert row["year_values"] == ["300,3", "–"]


def test_res_entity_builder_attaches_subject_combined_on_es_sum():
    districts = [
        SimpleNamespace(id=1, name="Субъект 1", energy_units=[]),
        SimpleNamespace(id=2, name="Субъект 2", energy_units=[]),
    ]
    demand_rows = {
        1: [_slice(year=2025, value=Decimal("100"))],
        2: [_slice(year=2025, value=Decimal("200"))],
    }

    def get_rows(model, fk, parent_id):
        if model is RegionalDistrictDemandParameter:
            return demand_rows[parent_id]
        return []

    with (
        patch.object(summary.dps, "get_demand_rows", side_effect=get_rows),
        patch.object(summary, "_energy_units_for_federal_district_subject", return_value=[]),
        patch.object(summary, "_build_regional_district_entity", return_value=SimpleNamespace()),
    ):
        entity = summary._build_regional_energy_system_entity(
            SimpleNamespace(id=3, name="Тестовая РЭС", regional_districts=districts, energy_units=[]),
            ues_id=7,
            res_parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        )

    assert entity.res_max_power_from_subject_combined_on_es == {2025: Decimal("300")}


def test_multi_subject_res_without_values_still_has_an_empty_formula_sum():
    with patch.object(summary.dps, "get_demand_rows", return_value=[]):
        total = summary._sum_subject_combined_on_es_by_slice(
            [SimpleNamespace(id=1), SimpleNamespace(id=2)]
        )

    assert total == {}


def test_single_subject_res_is_not_replaced_by_subject_combined_on_es_sum():
    with patch.object(summary.dps, "get_demand_rows") as get_rows:
        total = summary._sum_subject_combined_on_es_by_slice([SimpleNamespace(id=1)])

    assert total is None
    get_rows.assert_not_called()
    entity = summary.SummaryEntity(
        label="Одиночная РЭС",
        depth=1,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[
            SimpleNamespace(
                id=1,
                is_historical_maximum=False,
                year_number=2025,
                max_power_consumption_mw=Decimal("77"),
            )
        ],
        demand_model_name=RegionalEnergySystemDemandParameter.__name__,
        parent_fk_column="id_regional_energy_system",
        parent_id=4,
        id_regional_energy_system=4,
        res_max_power_from_subject_combined_on_es=total,
    )
    row = summary._flatten_entity(entity, [2025], rounding_digits=1)[0]

    assert row["year_values"] == ["77"]


def test_oes_and_ees_max_power_are_summed_from_combined_on_oes():
    def demand_slice(value: Decimal, *, historical: bool = False):
        return SimpleNamespace(
            id=None,
            is_historical_maximum=historical,
            year_number=None if historical else 2025,
            combined_on_oes=value,
        )

    def res_entity(res_id: int, ues_id: int, year_value: int, hist_value: int):
        return summary.SummaryEntity(
            label=f"РЭС {res_id}",
            depth=1,
            parameters=(("combined_on_oes", "Совмещенное потребление мощности ОЭС, МВт"),),
            demand_rows=[
                demand_slice(Decimal(hist_value), historical=True),
                demand_slice(Decimal(year_value)),
            ],
            entity_kind="child",
            demand_model_name=RegionalEnergySystemDemandParameter.__name__,
            parent_fk_column="id_regional_energy_system",
            parent_id=res_id,
            id_union_energy_system=ues_id,
            id_regional_energy_system=res_id,
        )

    def ues_entity(ues_id: int, res_rows: list[summary.SummaryEntity]):
        return summary.SummaryEntity(
            label=f"ОЭС {ues_id}",
            depth=1,
            parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
            demand_rows=[],
            entity_kind="group",
            children=res_rows,
            demand_model_name=UnionEnergySystemDemandParameter.__name__,
            parent_fk_column="id_union_energy_system",
            parent_id=ues_id,
            id_union_energy_system=ues_id,
        )

    ees_entity = summary.SummaryEntity(
        label="ЕЭС России",
        depth=0,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[],
        entity_kind="oes_top_aggregate",
        demand_model_name=EnergySystemTypeDemandParameter.__name__,
        parent_fk_column="id_energy_system_type",
        parent_id=99,
    )
    entities = [
        ees_entity,
        ues_entity(10, [res_entity(1, 10, 100, 10), res_entity(2, 10, 200, 20)]),
        ues_entity(20, [res_entity(3, 20, 50, 5)]),
    ]

    with (
        patch.object(summary, "get_year_feature_dict", return_value={}),
        patch.object(summary, "_union_energy_system_ids_for_energy_system_type", return_value=frozenset({10, 20})),
    ):
        context = summary._build_summary_context(
            entities=entities,
            page_title="Тест",
            active_summary="oes",
            rounding_digits=1,
            start_year=2025,
            end_year=2025,
            filter_year_list=[2025],
        )
        summary._enrich_ees_russia_max_power_from_oes_max_power(
            context["summary_rows"], context["years"], rounding_digits=1
        )

    rows = context["summary_rows"]
    ees_max = next(row for row in rows if row["demand_model_name"] == EnergySystemTypeDemandParameter.__name__)
    ues_max_rows = [
        row for row in rows
        if row["demand_model_name"] == UnionEnergySystemDemandParameter.__name__
    ]
    assert [row["year_values"] for row in ues_max_rows] == [["300"], ["50"]]
    assert [row["hist_value"] for row in ues_max_rows] == ["30", "5"]
    assert ees_max["year_values"] == ["350"]
    assert ees_max["hist_value"] == "35"


def test_ees_max_power_uses_matching_oes_perimeter_variant():
    ees_row = {
        "entity_kind": "oes_top_aggregate",
        "demand_model_name": EnergySystemTypeDemandParameter.__name__,
        "parameter_key": "max_power",
        "perimeter_variant_code": "with_nt",
        "year_values": ["–"],
        "year_numeric_tooltips": [""],
    }
    ues_rows = [
        {
            "demand_model_name": UnionEnergySystemDemandParameter.__name__,
            "parameter_key": "max_power",
            "id_union_energy_system": 10,
            "perimeter_variant_code": "with_nt",
            "year_values": ["150"],
            "year_numeric_tooltips": ["150"],
        },
        {
            "demand_model_name": UnionEnergySystemDemandParameter.__name__,
            "parameter_key": "max_power",
            "id_union_energy_system": 10,
            "perimeter_variant_code": None,
            "year_values": ["100"],
            "year_numeric_tooltips": ["100"],
        },
        {
            "demand_model_name": UnionEnergySystemDemandParameter.__name__,
            "parameter_key": "max_power",
            "id_union_energy_system": 20,
            "perimeter_variant_code": None,
            "year_values": ["200"],
            "year_numeric_tooltips": ["200"],
        },
    ]
    rows = [ees_row, *ues_rows]

    with patch.object(
        summary,
        "_union_energy_system_ids_for_energy_system_type",
        return_value=frozenset({10, 20}),
    ):
        summary._enrich_ees_russia_max_power_from_oes_max_power(rows, [2025], rounding_digits=0)

    assert ees_row["year_values"] == ["350"]


def test_first_oes_page_keeps_all_oes_rows_needed_for_ees_max_power():
    ees = summary.SummaryEntity(
        label="ЕЭС России",
        depth=0,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[],
        entity_kind="oes_top_aggregate",
        demand_model_name=EnergySystemTypeDemandParameter.__name__,
        parent_fk_column="id_energy_system_type",
        parent_id=99,
    )
    visible_ues = summary.SummaryEntity(
        label="ОЭС 10",
        depth=0,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[],
        entity_kind="group",
        demand_model_name=UnionEnergySystemDemandParameter.__name__,
        parent_fk_column="id_union_energy_system",
        parent_id=10,
        id_union_energy_system=10,
    )
    other_ues = summary.SummaryEntity(
        label="ОЭС 20",
        depth=0,
        parameters=(("max_power", "Максимальное потребление мощности, МВт"),),
        demand_rows=[],
        entity_kind="group",
        demand_model_name=UnionEnergySystemDemandParameter.__name__,
        parent_fk_column="id_union_energy_system",
        parent_id=20,
        id_union_energy_system=20,
    )

    with (
        patch.object(summary, "_resolve_union_energy_system_id_by_name_cf", return_value=None),
        patch.object(summary, "_resolve_regional_energy_system_id_by_name_cf", return_value=None),
        patch.object(summary, "_expand_summary_entities_perimeter_variants", side_effect=lambda entities: entities),
    ):
        dependencies = summary._oes_page_formula_dependency_entities(
            [ees, visible_ues, other_ues],
            [ees, visible_ues],
            {"page": 1},
        )

    assert [entity.id_union_energy_system for entity in dependencies] == [20]
