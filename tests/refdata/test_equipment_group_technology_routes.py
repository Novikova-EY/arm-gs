import types
from unittest.mock import patch


def test_technology_availability_page_uses_profiles_and_three_fixed_values(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.technology_availability_routes"
    statuses = [
        types.SimpleNamespace(id=1, name="открытая", database_version_id=7),
        types.SimpleNamespace(id=2, name="закрытая", database_version_id=7),
        types.SimpleNamespace(id=3, name="–", database_version_id=7),
    ]
    with (
        patch(f"{route}.get_equipment_group_technology_list") as get_profiles,
        patch(f"{route}.get_technology_availability_list_full", return_value=statuses),
        patch(f"{route}.render_template", return_value="rendered") as render,
    ):
        get_profiles.return_value = types.SimpleNamespace(
            items=[],
            page=1,
            per_page=25,
            pages=1,
            equipment_group_names=["КЭС"],
            station_types=[types.SimpleNamespace(id=4, name="ТЭС")],
        )
        response = client.get("/refdata/technology_availability")

    assert response.status_code == 200
    assert [item.name for item in render.call_args.kwargs["technology_availabilities"]] == [
        "открытая", "закрытая", "–"
    ]
    assert get_profiles.call_args.kwargs == {"page": 1, "per_page": 25, "search": None}
    assert render.call_args.kwargs["equipment_group_names"] == ["КЭС"]
    assert render.call_args.kwargs["station_types"][0].name == "ТЭС"


def test_technology_availability_header_exposes_availability_filter_options():
    from pathlib import Path
    from app.refdata.services.refdata_for_stations.technologies.equipment_group_technology_services import (
        COLUMN_FILTER_FIELDS,
    )

    source = Path(
        "app/templates/refdata/refdata_for_stations/technologies/technology_availability/technology_availability.html"
    ).read_text(encoding="utf-8")

    assert source.count("technology_availability_header(7, 'Доступность технологии')") == 2
    assert source.count("pagination.refdata_filter_options[index].options|tojson") == 1
    assert COLUMN_FILTER_FIELDS[7] == "technology_availability"
    for index, label in enumerate((
        "№",
        "Порядок отображения",
        "Тип группы оборудования",
        "Тип станции",
        "Тип АЭС/ТЭС",
        "Тип блочности",
        "Тип основного топлива",
        "Доступность технологии",
    )):
        assert source.count(f"technology_availability_header({index}, '{label}')") == 2


def test_technology_availability_post_updates_moved_profile_fields(client):
    route = "app.refdata.routes.refdata_for_stations.technologies.technology_availability_routes"
    with (
        patch(f"{route}.current_user", types.SimpleNamespace(has_admin=True)),
        patch(f"{route}.update_equipment_group_identity_service") as update_identity,
        patch(f"{route}.update_equipment_group_technology_service") as update,
    ):
        response = client.post(
            "/refdata/technology_availability",
            data={
                "profile_ids[]": ["54"],
                "equipment_group_ids[]": ["54"],
                "equipment_group_names[]": ["Группа АЭС"],
                "station_types[]": ["9"],
                "original_equipment_group_names[]": ["Старая группа"],
                "original_station_types[]": ["4"],
                "display_orders[]": ["5"],
                "technology_availability_ids[]": ["8"],
                "technology_block_types[]": ["Блочная"],
                "tes_types[]": ["ТЭЦ"],
                "main_fuel_types[]": ["Газ"],
            },
        )

    assert response.status_code in (302, 303)
    assert update_identity.call_args.args[0] == [{
        "equipment_group_id": "54",
        "name": "Группа АЭС",
        "station_type_id": "9",
    }]
    assert update.call_args.args[0] == [{
        "profile_id": "54",
        "display_order": "5",
        "technology_availability_id": "8",
        "technology_block_type": "Блочная",
        "tes_type": "ТЭЦ",
        "main_fuel_type": "Газ",
    }]
