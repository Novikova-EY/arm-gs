from pathlib import Path


def test_station_header_reference_filters_follow_display_order():
    template = Path("app/templates/generation/stations/stations.html").read_text(
        encoding="utf-8"
    )
    station_services = Path(
        "app/generation/services/station_services/station_services.py"
    ).read_text(encoding="utf-8")
    station_type_services = Path(
        "app/common/services/get_services/stations/station_type_get_services.py"
    ).read_text(encoding="utf-8")
    tes_type_services = Path(
        "app/common/services/get_services/stations/tes_type_get_services.py"
    ).read_text(encoding="utf-8")
    tes_machine_type_services = Path(
        "app/common/services/get_services/stations/tes_machine_type_get_services.py"
    ).read_text(encoding="utf-8")
    sorting_services = Path("app/common/services/sorting_services.py").read_text(
        encoding="utf-8"
    )

    ordered_template_loops = (
        "station_type in station_type_name",
        "tes_type in tes_type_names",
        "tes_machine_type in tes_machine_type_names",
        "fuel_type in fuel_type_names",
    )
    for loop in ordered_template_loops:
        before_loop = template.split(f"{{% for {loop} %}}", 1)[0]
        assert "data-filter-preserve-order" in before_loop.rsplit("<ul ", 1)[-1]
    assert "if station_type.name|lower ==" not in template
    assert "if tes_type.name|lower ==" not in template
    assert "if tes_machine_type.name|lower ==" not in template
    assert "if fuel_type.name|lower ==" not in template

    assert "station_type_query.all(), key=_station_type_display_order_key" in station_services
    assert "TesType.display_order.asc().nullslast()" in station_services
    assert "TesMachineType.display_order.asc().nullslast()" in station_services
    assert "EquipmentGroupType.display_order.asc().nullslast()" in station_services
    assert "StationType.display_order.asc().nullslast()" in station_type_services
    assert "TesType.display_order.asc().nullslast()" in tes_type_services
    assert "TesMachineType.display_order.asc().nullslast()" in tes_machine_type_services
    assert "display_order = getattr(ft, \"display_order\", None)" in sorting_services


def test_station_type_options_sort_by_display_order_with_unset_values_last():
    from types import SimpleNamespace

    from app.generation.services.station_services.station_services import (
        _station_type_display_order_key,
    )

    options = [
        SimpleNamespace(id=261, name="не указано", display_order=None),
        SimpleNamespace(id=264, name="ГАЭС", display_order=3),
        SimpleNamespace(id=262, name="АЭС", display_order=1),
        SimpleNamespace(id=266, name="ВЭС", display_order=6),
        SimpleNamespace(id=263, name="ГЭС", display_order=2),
    ]

    ordered = sorted(options, key=_station_type_display_order_key)
    assert [option.name for option in ordered] == [
        "АЭС",
        "ГЭС",
        "ГАЭС",
        "ВЭС",
        "не указано",
    ]
