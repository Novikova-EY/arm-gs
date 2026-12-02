# -*- coding: utf-8 -*-
"""Строки зарубежного импорта и экспорта в балансах ЭЭ."""

from __future__ import annotations

from decimal import Decimal

import pytest
from flask import Flask

from app.energy_balance.routes import ee_balance_routes as routes
from app.energy_balance.services import ee_balance_page_services as page_services
from app.energy_balance.services import ee_import_export_page_services as import_export_services


def test_import_export_page_forwards_balance_scope_filters(monkeypatch):
    observed = {}
    monkeypatch.setattr(
        import_export_services,
        "get_ee_transfers_page_data",
        lambda **kwargs: observed.update(kwargs) or {"all_rows": []},
    )
    monkeypatch.setattr(import_export_services, "get_union_energy_systems_map", lambda: {})
    monkeypatch.setattr(
        import_export_services, "get_union_energy_system_display_order_map", lambda: {}
    )
    monkeypatch.setattr(import_export_services, "get_year_feature_dict", lambda: {})
    monkeypatch.setattr(import_export_services, "get_ee_default_start_year", lambda: 2017)
    monkeypatch.setattr(import_export_services, "load_ee_import_export_oes_values", lambda **kwargs: {})
    monkeypatch.setattr(
        import_export_services,
        "classify_ee_balance_generation_years",
        lambda years, _features: ([], years),
    )

    import_export_services.get_ee_import_export_page_data(
        start_year=2026,
        end_year=2026,
        filters={"union_energy_system_filter": 10},
    )

    assert observed["filters"] == {"union_energy_system_filter": 10}


def test_scoped_balance_does_not_render_empty_import_export_placeholders(monkeypatch):
    monkeypatch.setattr(page_services, "_ee_transfer_filters", lambda *args: {})
    monkeypatch.setattr(
        page_services,
        "get_ee_import_export_page_data",
        lambda **kwargs: {"hierarchy": []},
    )
    regional_sheet = {
        "slug": "res-10",
        "territory": {"kind": "res", "id": 10},
        "severo_zapad_child": True,
    }
    sheets = [regional_sheet]

    rows, inputs = page_services._ee_import_export_rows_for_sheet(
        regional_sheet,
        sheets,
        [2026, 2031],
        1,
        [2031],
        [2026],
    )

    assert rows == []
    assert inputs == {}


@pytest.mark.parametrize(
    "slug",
    ["1-sz-ees", "2-sz-ees-vostok", "kaliningradskaya-sz-ees", "sz-88"],
)
def test_synchronous_zone_trade_rows_use_a_zone_specific_scope(monkeypatch, slug):
    observed = {}
    zone = {
        "slug": slug,
        "group": page_services.GROUP_SZ,
        "layout": "sz1" if slug == "1-sz-ees" else "oes_standard",
        "territory": {"kind": "sa", "id": 88},
    }
    kaliningrad = {
        "slug": "kaliningradskaya-sz-ees",
        "group": page_services.GROUP_SZ,
        "territory": {"kind": "sa", "id": 13},
    }
    sheets = [zone, kaliningrad] if slug != kaliningrad["slug"] else [zone]
    monkeypatch.setattr(
        page_services,
        "_ee_transfer_filters",
        lambda *_args: {"regional_district_filter": [701]},
    )
    monkeypatch.setattr(
        page_services,
        "_synchronous_area_source_res_ids",
        lambda _sheet: frozenset({999, 1000}),
    )

    def get_page_data(**kwargs):
        observed.update(kwargs)
        return {
            "hierarchy": [
                {
                    "ues_id": 10,
                    "rows": [
                        {
                            "direction": "export",
                            "country_id": 9,
                            "country_name": "Финляндия",
                            "periods": {2026: Decimal("-2")},
                        },
                    ],
                },
                {
                    "ues_id": 20,
                    "rows": [
                        {
                            "direction": "export",
                            "country_id": 9,
                            "country_name": "Финляндия",
                            "periods": {2026: Decimal("-3")},
                        },
                        {
                            "direction": "import",
                            "country_id": 9,
                            "country_name": "Финляндия",
                            "periods": {2026: Decimal("4")},
                        },
                    ],
                },
            ]
        }

    monkeypatch.setattr(page_services, "get_ee_import_export_page_data", get_page_data)
    rows, inputs = page_services._ee_import_export_rows_for_sheet(
        zone, sheets, [2026], 1, [2026], [],
    )

    assert observed["balance_sheet_slug"] == slug
    assert observed["filters"] == {"regional_district_filter": [701]}
    assert observed["excluded_source_res_ids"] == (
        {999, 1000} if slug == "1-sz-ees" else set()
    )
    assert inputs["ee_export_total"] == {2026: Decimal("5")}
    assert inputs["ee_import_total"] == {2026: Decimal("4")}
    assert {row["key"] for row in rows} == {
        "ee_export_total", "ee_export_country_9", "ee_import_total", "ee_import_country_9",
    }


def test_northwest_tabs_use_their_own_res_and_do_not_share_saved_values(monkeypatch):
    center = page_services.SEVERO_ZAPAD_CENTER_SLUG
    countries = [{"id": 9, "name": "Финляндия"}]
    transfers = [
        {"from_res_id": res, "ues_id": 410, "to_country_id": country, "periods": {2026: Decimal(value)}}
        for res, country, value in (
            (10, 9, "-20"), (20, 9, "3"), (30, 9, "-4"),
            (40, 9, "16"), (50, 9, "-5"), (40, None, "100"), (40, 19, "100"),
        )
    ]
    # На странице перетоков фильтр РЭС также может включать связанные субъекты РФ.
    district_row = {"from_res_id": None, "ues_id": 410, "to_country_id": 9,
                    "periods": {2026: Decimal("100")}}

    def transfer_page(*, filters, **kwargs):
        if filters.get("regional_energy_system_filter"):
            return {"all_rows": [*transfers, district_row], "foreign_border_country_list": countries}
        return {"all_rows": [row for row in transfers if row["to_country_id"] != 19],
                "foreign_border_country_list": countries}

    monkeypatch.setattr(import_export_services, "get_ee_transfers_page_data", transfer_page)
    monkeypatch.setattr(import_export_services, "get_union_energy_systems_map", lambda: {410: "Северо-Запад"})
    monkeypatch.setattr(import_export_services, "get_union_energy_system_display_order_map", lambda: {})
    monkeypatch.setattr(import_export_services, "get_ee_default_start_year", lambda: 2026)
    monkeypatch.setattr(import_export_services, "get_year_feature_dict", lambda: {})
    overrides = {}
    monkeypatch.setattr(import_export_services, "load_ee_import_export_oes_values",
                        lambda *, sheet_slug, years, version_id=None: overrides.get(sheet_slug, {}))
    whole = {"slug": "severo-zapad", "territory": {"kind": "ues", "id": 410}}
    regions = [{"slug": f"res-{res}", "territory": {"kind": "res", "id": res},
                "severo_zapad_child": True} for res in (10, 20, 30)]
    center_sheet = {**whole, "slug": center}
    sheets = [whole, center_sheet, *regions]

    def trade_values(sheet):
        rows, values = page_services._ee_import_export_rows_for_sheet(
            sheet, sheets, [2026, 2031], 1, [2031], [2026],
            excluded_source_res_ids=frozenset({10, 20, 30}) if sheet == center_sheet else frozenset(),
        )
        if sheet != whole:
            assert all(row["editable_years"] == [2026, 2031] for row in rows if row.get("country_id"))
        return {key: years.get(2026) for key, years in values.items() if key.endswith("_total")}

    assert trade_values(whole) == {"ee_export_total": Decimal("10")}
    assert trade_values(center_sheet) == {"ee_import_total": Decimal("11")}
    assert trade_values(regions[0]) == {"ee_export_total": Decimal("20")}
    assert trade_values(regions[1]) == {"ee_import_total": Decimal("3")}
    assert trade_values(regions[2]) == {"ee_export_total": Decimal("4")}

    overrides[center] = {(410, 9, 2026): Decimal("99")}
    overrides["res-10"] = {(410, 9, 2026): None}
    assert trade_values(center_sheet) == {"ee_import_total": Decimal("99")}
    assert trade_values(regions[0]) == {"ee_export_total": None}
    assert trade_values(regions[1]) == {"ee_import_total": Decimal("3")}
    assert trade_values(whole) == {"ee_export_total": Decimal("10")}


def test_scoped_zone_includes_only_member_district_transfers(monkeypatch):
    observed = {}
    monkeypatch.setattr(
        import_export_services,
        "get_ee_transfers_page_data",
        lambda **kwargs: observed.update(kwargs) or {
            "all_rows": [
                {"from_rd_id": 701, "ues_id": 10, "to_country_id": 9,
                 "periods": {2026: Decimal("4")}},
                {"from_rd_id": 702, "ues_id": 10, "to_country_id": 9,
                 "periods": {2026: Decimal("100")}},
            ],
            "foreign_border_country_list": [{"id": 9, "name": "Финляндия"}],
        },
    )
    monkeypatch.setattr(
        import_export_services, "get_union_energy_systems_map", lambda: {10: "ОЭС А"}
    )
    monkeypatch.setattr(
        import_export_services, "get_union_energy_system_display_order_map", lambda: {}
    )
    monkeypatch.setattr(import_export_services, "get_year_feature_dict", lambda: {})
    monkeypatch.setattr(import_export_services, "get_ee_default_start_year", lambda: 2026)
    monkeypatch.setattr(
        import_export_services,
        "classify_ee_balance_generation_years",
        lambda years, _features: ([], years),
    )
    monkeypatch.setattr(
        import_export_services, "load_ee_import_export_oes_values", lambda **_kwargs: {}
    )

    result = import_export_services.get_ee_import_export_page_data(
        start_year=2026,
        end_year=2026,
        filters={"regional_district_filter": [701]},
        balance_sheet_slug="sz-13",
    )

    assert observed["filters"] == {"regional_district_filter": [701]}
    assert result["hierarchy"][0]["rows"][0]["periods"] == {2026: Decimal("4")}


def test_scoped_zone_values_replace_the_country_aggregate(monkeypatch):
    overrides = {}
    monkeypatch.setattr(
        import_export_services,
        "get_ee_transfers_page_data",
        lambda **_kwargs: {
            "all_rows": [
                {"from_res_id": 11, "ues_id": 10, "to_country_id": 9,
                 "periods": {2026: Decimal("-2")}},
                {"from_res_id": 22, "ues_id": 20, "to_country_id": 9,
                 "periods": {2026: Decimal("-100")}},
                {"from_res_id": 23, "ues_id": 20, "to_country_id": 9,
                 "periods": {2026: Decimal("1000")}},
            ],
            "foreign_border_country_list": [{"id": 9, "name": "Финляндия"}],
        },
    )
    monkeypatch.setattr(
        import_export_services,
        "get_union_energy_systems_map",
        lambda: {10: "ОЭС А", 20: "ОЭС Б"},
    )
    monkeypatch.setattr(
        import_export_services, "get_union_energy_system_display_order_map", lambda: {}
    )
    monkeypatch.setattr(import_export_services, "get_year_feature_dict", lambda: {})
    monkeypatch.setattr(import_export_services, "get_ee_default_start_year", lambda: 2026)
    monkeypatch.setattr(
        import_export_services,
        "classify_ee_balance_generation_years",
        lambda years, _features: ([], years),
    )
    monkeypatch.setattr(
        import_export_services,
        "load_ee_import_export_oes_values",
        lambda *, sheet_slug, **_kwargs: overrides.get(sheet_slug, {}),
    )

    def page_values():
        return import_export_services.get_ee_import_export_page_data(
            start_year=2026,
            end_year=2026,
            filters={"union_energy_system_filter": [10, 20]},
            balance_sheet_slug="1-sz-ees",
            excluded_source_res_ids=frozenset({22, 23}),
        )

    result = page_values()
    rows = result["hierarchy"][0]["rows"]
    assert [(row["direction"], row["periods"][2026]) for row in rows] == [
        ("export", Decimal("-2")),
    ]

    overrides["1-sz-ees"] = {(10, 9, 2026): Decimal("9")}
    result = page_values()
    rows = result["hierarchy"][0]["rows"]
    assert [(row["direction"], row["periods"][2026]) for row in rows] == [
        ("import", Decimal("9")),
    ]


def test_sync_zone_patch_saves_to_its_own_scope(monkeypatch):
    app = Flask(__name__)
    zone = {
        "slug": "1-sz-ees",
        "group": page_services.GROUP_SZ,
        "territory": {"kind": "sa", "id": 13},
    }
    monkeypatch.setattr(routes, "get_ee_balance_sheet", lambda _slug: zone)
    monkeypatch.setattr(routes, "classify_ee_balance_generation_years", lambda years: ([], years))
    saved = []
    monkeypatch.setattr(
        routes,
        "update_ee_import_export_value",
        lambda **kwargs: saved.append(kwargs) or {"year": 2031, "value": Decimal("4")},
    )
    payload = {"ues_id": 410, "year": 2031, "direction": "import", "country_id": 9, "value": "4"}

    with app.test_request_context(method="PATCH", json=payload):
        response = routes.ee_balance_import_export_value.__wrapped__("1-sz-ees")

    assert response.get_json()["ok"]
    assert saved[0]["sheet_slug"] == "1-sz-ees"


@pytest.mark.parametrize("slug", [page_services.SEVERO_ZAPAD_CENTER_SLUG, "res-10"])
def test_balance_patch_saves_to_the_requested_northwest_tab(monkeypatch, slug):
    app = Flask(__name__)
    monkeypatch.setattr(routes, "get_ee_balance_sheet", lambda slug: {"territory": {"id": 410}})
    monkeypatch.setattr(routes, "_severo_zapad_region_sheets", lambda sheets: [{"slug": "res-10"}])
    monkeypatch.setattr(routes, "classify_ee_balance_generation_years", lambda years: (years, []))
    monkeypatch.setattr(routes, "current_ee_balance_generation_years", lambda years: [2026])
    saved = []

    def save(**kwargs):
        saved.append(kwargs)
        return {"year": 2026, "value": Decimal("-2.5")}

    monkeypatch.setattr(routes, "update_ee_import_export_value", save)
    payload = {"ues_id": 410, "year": 2026, "direction": "export", "country_id": 9, "value": "2,5"}
    with app.test_request_context(method="PATCH", json=payload):
        response = routes.ee_balance_import_export_value.__wrapped__(slug)
    assert response.get_json()["ok"]
    assert saved[0]["sheet_slug"] == slug
    assert saved[0]["direction"] == "export"
    assert saved[0]["raw_value"] == "2,5"

    payload["year"] = 2024
    with app.test_request_context(method="PATCH", json=payload):
        response, status = routes.ee_balance_import_export_value.__wrapped__(slug)
    assert status == 400
    assert not response.get_json()["ok"]
    assert len(saved) == 1


def test_current_year_editing_on_ees_russia_is_scoped_to_exports_and_selected_oes(
    monkeypatch,
):
    oes_slugs = (
        "centr",
        "srednyaya-volga",
        "yug",
        "ural",
        "sibir",
        "vostok",
    )
    oes_sheets = [
        {
            "slug": slug,
            "layout": "oes_standard",
            "group": page_services.GROUP_OES,
            "is_ees_member": True,
            "territory": {"kind": "ues", "id": index},
        }
        for index, slug in enumerate(oes_slugs, start=10)
    ]
    northwest = {
        "slug": "severo-zapad",
        "layout": "oes_standard",
        "group": page_services.GROUP_OES,
        "is_ees_member": True,
        "territory": {"kind": "ues", "id": 99},
    }
    russia = {
        "slug": "ees-rossii",
        "layout": "ees_rossii",
        "group": page_services.GROUP_EES,
    }
    sheets = [russia, *oes_sheets, northwest]
    monkeypatch.setattr(
        page_services,
        "power_balance_station_list_query",
        lambda sheet, _sheets, _start, _end: (
            {"union_energy_system_filter": sheet["territory"]["id"]}
            if sheet.get("territory", {}).get("kind") == "ues"
            else {}
        ),
    )

    editable_oes_ids = page_services._current_editable_oes_ids(sheets)
    assert editable_oes_ids == set(range(10, 16))

    monkeypatch.setattr(
        page_services,
        "get_ee_import_export_page_data",
        lambda **_kwargs: {
            "hierarchy": [
                {
                    "ues_id": 10,
                    "rows": [
                        {
                            "direction": "export",
                            "country_id": 1,
                            "country_name": "A",
                            "periods": {2025: Decimal("-3")},
                        },
                        {
                            "direction": "import",
                            "country_id": 2,
                            "country_name": "B",
                            "periods": {2025: Decimal("4")},
                        },
                    ],
                },
                {
                    "ues_id": 99,
                    "rows": [
                        {
                            "direction": "export",
                            "country_id": 3,
                            "country_name": "C",
                            "periods": {2025: Decimal("-5")},
                        },
                    ],
                },
            ]
        },
    )
    trade_rows, _trade_inputs = page_services._ee_import_export_rows_for_sheet(
        russia, sheets, [2025, 2031], 1, [2031], [2025], editable_oes_ids
    )
    trade_by_key = {row["key"]: row for row in trade_rows}
    assert trade_by_key["ee_export_country_1"]["editable_years"] == [2025, 2031]
    assert trade_by_key["ee_import_country_2"]["editable_years"] == [2031]
    assert trade_by_key["ee_export_country_3"]["editable_years"] == [2031]

    monkeypatch.setattr(
        page_services,
        "get_ee_receive_transfer_oes_page_data",
        lambda **_kwargs: {
            "hierarchy": [
                {
                    "ues_id": 10,
                    "ues_name": "ОЭС Центра",
                    "rows": [
                        {
                            "direction": "receive",
                            "country_id": 11,
                            "country_name": "ОЭС Урала",
                            "periods": {2025: Decimal("2")},
                        },
                    ],
                },
                {
                    "ues_id": 99,
                    "ues_name": "ОЭС Северо-Запада",
                    "rows": [
                        {
                            "direction": "transfer",
                            "country_id": 10,
                            "country_name": "ОЭС Центра",
                            "periods": {2025: Decimal("-2")},
                        },
                    ],
                },
            ]
        },
    )
    flow_rows, _flow_inputs = page_services._ee_receive_transfer_rows_for_sheet(
        russia, sheets, [2025, 2031], 1, [2031], [2025], editable_oes_ids
    )
    flow_by_key = {row["key"]: row for row in flow_rows}
    assert flow_by_key["flow_in_oes_10_11"]["editable_years"] == [2025, 2031]
    assert flow_by_key["flow_out_oes_99_10"]["editable_years"] == [2031]


def test_balance_rows_include_country_details_and_direction_totals(monkeypatch):
    sheets = [
        {
            "slug": "ural",
            "sheet_name": "Урал",
            "layout": "oes_standard",
            "territory": {"kind": "ues", "id": 10},
        },
        {
            "slug": "centr",
            "sheet_name": "Центр",
            "layout": "oes_standard",
            "territory": {"kind": "ues", "id": 20},
        },
    ]
    monkeypatch.setattr(
        page_services,
        "power_balance_station_list_query",
        lambda sheet, _sheets, _start, _end: {
            "union_energy_system_filter": sheet["territory"]["id"]
        },
    )

    def import_export_data(*, filters, **_kwargs):
        if filters["union_energy_system_filter"] in (10, [10]):
            rows = [
                {
                    "direction": "import",
                    "country_id": 1,
                    "country_name": "Беларусь",
                    "periods": {2026: Decimal("5")},
                },
                {
                    "direction": "import",
                    "country_id": 2,
                    "country_name": "Казахстан",
                    "periods": {2026: Decimal("7")},
                },
                {
                    "direction": "export",
                    "country_id": 1,
                    "country_name": "Беларусь",
                    "periods": {2026: Decimal("-4")},
                },
            ]
        else:
            rows = [
                {
                    "direction": "import",
                    "country_id": 3,
                    "country_name": "Монголия",
                    "periods": {2026: Decimal("3")},
                },
            ]
        return {"hierarchy": [{"rows": rows}]}

    monkeypatch.setattr(page_services, "get_ee_import_export_page_data", import_export_data)

    tables = page_services.build_ee_balance_tables(
        [2026],
        inputs={
            "ural": {"consumption": {2026: Decimal("100")}},
            "centr": {"consumption": {2026: Decimal("100")}},
        },
        sheets=sheets,
        rounding_digits=1,
    )

    ural_rows = {row["key"]: row for row in tables["ural"]["rows"]}
    assert ural_rows["ee_import_country_1"]["label"] == "Импорт ЭЭ – Беларусь"
    assert ural_rows["ee_import_country_2"]["label"] == "Импорт ЭЭ – Казахстан"
    assert ural_rows["ee_import_total"]["label"] == "Импорт ЭЭ, всего"
    assert ural_rows["ee_import_total"]["formula_tooltip"] == (
        "Сумма импортов электрической энергии"
    )
    assert ural_rows["ee_import_total"]["year_values"][2026] == "12"
    assert ural_rows["ee_import_total"]["css_class"] == ural_rows["gaes_charge"]["css_class"]
    assert ural_rows["ee_import_total"]["collapsible"] is True
    assert ural_rows["ee_import_country_1"]["parent_group_key"] == "ee_import_total"
    assert ural_rows["ee_import_country_1"]["is_group_child"] is True
    assert ural_rows["ee_export_country_1"]["label"] == "Экспорт ЭЭ – Беларусь"
    assert ural_rows["ee_export_total"]["label"] == "Экспорт ЭЭ, всего"
    assert ural_rows["ee_export_total"]["formula_tooltip"] == (
        "Сумма экспортов электрической энергии"
    )
    assert ural_rows["ee_export_total"]["year_values"][2026] == "4"
    assert ural_rows["ee_export_total"]["css_class"] == ural_rows["gaes_charge"]["css_class"]
    assert ural_rows["ee_export_total"]["collapsible"] is True
    assert ural_rows["ee_export_country_1"]["parent_group_key"] == "ee_export_total"
    assert ural_rows["ee_export_country_1"]["is_group_child"] is True

    # Экспорт остается в потреблении, импорт расположен перед строкой дефицита.
    ural_keys = [row["key"] for row in tables["ural"]["rows"]]
    export_start = ural_keys.index("ee_export_total")
    demand_index = ural_keys.index("demand_total")
    import_index = ural_keys.index("ee_import_total")
    surplus_index = ural_keys.index("surplus_deficit")
    assert ural_keys[export_start:demand_index] == [
        "ee_export_total",
        "ee_export_country_1",
    ]
    assert demand_index < import_index < surplus_index
    assert ural_keys[import_index:surplus_index] == [
        "ee_import_total",
        "ee_import_country_1",
        "ee_import_country_2",
    ]
    demand_terms = ural_rows["demand_total"]["formula"]["terms"]
    assert {"row_key": "ee_export_total", "coeff": 1} in demand_terms
    assert not any(term["row_key"].startswith("ee_import") for term in demand_terms)
    surplus_terms = ural_rows["surplus_deficit"]["formula"]["terms"]
    assert {"row_key": "ee_import_total", "coeff": 1} in surplus_terms
    # Итого потребность = потребление 100 + заряд ГАЭС 0 + экспорт 4.
    assert ural_rows["demand_total"]["year_values"][2026] == "104"

    centr_rows = {row["key"]: row for row in tables["centr"]["rows"]}
    assert centr_rows["ee_import_total"]["label"] == "Импорт ЭЭ, всего"
    assert centr_rows["ee_import_total"]["year_values"][2026] == "3"
    assert centr_rows["ee_import_country_3"]["label"] == "Импорт ЭЭ – Монголия"
    assert centr_rows["ee_import_country_3"]["year_values"][2026] == "3"
    centr_terms = centr_rows["demand_total"]["formula"]["terms"]
    assert {"row_key": "ee_export", "coeff": 1} in centr_terms
    assert not any(term["row_key"].startswith("ee_import") for term in centr_terms)
    assert {"row_key": "ee_import_total", "coeff": 1} in centr_rows["surplus_deficit"]["formula"]["terms"]
    assert centr_rows["demand_total"]["year_values"][2026] == "100"


def test_trade_totals_recalculate_from_country_values(monkeypatch):
    sheet = {
        "slug": "sibir", "layout": "oes_sibir",
        "territory": {"kind": "ues", "id": 4},
    }
    years = [2024, 2026, 2031]
    monkeypatch.setattr(
        page_services, "power_balance_station_list_query",
        lambda *_args: {"union_energy_system_filter": 4},
    )
    monkeypatch.setattr(
        page_services, "get_ee_import_export_page_data",
        lambda **_kwargs: {"hierarchy": [{"ues_id": 4, "rows": [
            {"direction": "import", "country_id": 1, "country_name": "Казахстан",
             "periods": {year: Decimal("5") for year in years}},
            {"direction": "import", "country_id": 2, "country_name": "Монголия",
             "periods": {year: Decimal("7") for year in years}},
            {"direction": "export", "country_id": 2, "country_name": "Монголия",
             "periods": {year: Decimal("-4") for year in years}},
        ]}]},
    )
    trade_rows, trade_inputs = page_services._ee_import_export_rows_for_sheet(
        sheet, [sheet], years, 1, [2026, 2031]
    )
    rows = page_services.build_ee_balance_rows("oes_sibir")
    rows.extend(trade_rows)
    page_services._add_import_export_to_demand_total(rows, trade_rows)
    tables = {"sibir": {"sheet": sheet, "rows": rows}}
    page_services.apply_power_balance_input_values(
        tables, {"sibir": {"consumption": {year: Decimal("100") for year in years},
                            **trade_inputs}}, rounding_digits=1,
    )
    page_services._attach_formula_tooltips(tables, {"sibir": sheet}, rounding_digits=1)
    page_services.evaluate_power_balance_tables(tables, years, rounding_digits=1)
    by_key = {row["key"]: row for row in rows}
    assert by_key["ee_import_total"]["formula_client"] == {
        "terms": [{"row_key": "ee_import_country_1"}, {"row_key": "ee_import_country_2"}]
    }
    assert by_key["ee_export_total"]["formula_client"] == {
        "terms": [{"row_key": "ee_export_country_2"}]
    }
    assert by_key["ee_import_country_1"]["editable_years"] == [2026, 2031]
    assert by_key["demand_total"]["year_values_raw"][2026] == Decimal("104")
    by_key["ee_import_country_1"]["year_values_raw"][2026] = Decimal("10.5")
    by_key["ee_export_country_2"]["year_values_raw"][2026] = Decimal("8.5")
    page_services.evaluate_power_balance_tables(tables, years, rounding_digits=1)
    assert by_key["ee_import_total"]["year_values_raw"][2026] == Decimal("17.5")
    assert by_key["ee_export_total"]["year_values_raw"][2026] == Decimal("8.5")
    assert by_key["demand_total"]["year_values_raw"][2026] == Decimal("108.5")
    assert by_key["surplus_deficit"]["year_values_raw"][2026] == Decimal("-91")
    assert by_key["demand_total"]["year_values_raw"][2024] == Decimal("104")
    assert by_key["demand_total"]["year_values_raw"][2031] == Decimal("104")
    by_key["ee_import_country_1"]["year_values_raw"][2026] = Decimal("0")
    page_services.evaluate_power_balance_tables(tables, years, rounding_digits=1)
    assert by_key["ee_import_total"]["year_values_raw"][2026] == Decimal("7")
    assert by_key["demand_total"]["year_values_raw"][2026] == Decimal("108.5")
    assert by_key["surplus_deficit"]["year_values_raw"][2026] == Decimal("-101.5")


def test_balance_formula_json_survives_html_attributes():
    import json
    from html.parser import HTMLParser
    from jinja2 import Environment, FileSystemLoader

    class RowParser(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self.row_attrs = dict(attrs)

    env = Environment(loader=FileSystemLoader("app/templates"), autoescape=True)
    source, _, _ = env.loader.get_source(env, "energy_balance/ee_balance/ee_balance_table.html")
    row_key_at = source.index('data-row-key="{{ row.key }}"')
    opening_tag = source[source.rfind("<tr", 0, row_key_at):source.index(">", row_key_at) + 1]
    template = env.from_string(opening_tag)
    formulas = [
        {"terms": [{"row_key": "flow_in_oes_4_8"}, {"row_key": "country's", "coeff": -1}]},
        {"op": "ratio", "numerator": "generation_total", "denominator": "installed_total"},
        None,
    ]
    for formula in formulas:
        external = {"2026": "12.5", "2031": "-3.5"}
        html = template.render(row={
            "key": "total", "kind": "total", "formula_client": formula,
            "formula_ext_raw": external,
        })
        parser = RowParser()
        parser.feed(html)
        assert json.loads(parser.row_attrs["data-formula"]) == formula
        assert json.loads(parser.row_attrs["data-ext-raw"]) == external

