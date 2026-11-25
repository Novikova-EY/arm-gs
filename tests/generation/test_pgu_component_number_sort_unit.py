from types import SimpleNamespace

from app.generation.services.station_services.groupped_services import (
    sort_pgu_components_by_number,
)


def test_pgu_components_sort_numerically_by_number_before_name_and_id():
    components = [
        SimpleNamespace(id=10, machine_number="10", machine_name="Ten"),
        SimpleNamespace(id=3, machine_number="2ГТ", machine_name="Gas turbine"),
        SimpleNamespace(id=2, machine_number="2", machine_name="Steam turbine"),
        SimpleNamespace(id=5, machine_number=None, machine_name="Z unit"),
        SimpleNamespace(id=4, machine_number="", machine_name="A unit"),
    ]

    ordered = sort_pgu_components_by_number(components)

    assert [component.id for component in ordered] == [2, 3, 10, 4, 5]


def test_pgu_components_with_same_number_use_name_then_id_as_stable_ties():
    components = [
        SimpleNamespace(id=8, machine_number="1", machine_name="Beta"),
        SimpleNamespace(id=7, machine_number="1", machine_name="Alpha"),
        SimpleNamespace(id=6, machine_number="1", machine_name="Alpha"),
    ]

    ordered = sort_pgu_components_by_number(components)

    assert [component.id for component in ordered] == [6, 7, 8]
