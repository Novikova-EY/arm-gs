from types import SimpleNamespace

from app.generation.services.machine_services import machine_services
from app.refdata.models.refdata_for_stations.technologies.equipment_group_model import (
    EquipmentGroupType,
)


def _form():
    return SimpleNamespace(
        id_gen_company=SimpleNamespace(choices=[], data=None),
        id_energy_area=SimpleNamespace(choices=[], data=None),
        id_machine_type=SimpleNamespace(choices=[], data=None),
        id_tes_machine_type=SimpleNamespace(choices=[], data=None),
        id_equipment_group=SimpleNamespace(choices=[], data=317),
        id_condition_type=SimpleNamespace(choices=[], data=None),
    )


def _patch_choices(monkeypatch, equipment_group_choices):
    def get_choices_with_default(model, *_args, **_kwargs):
        if model is EquipmentGroupType:
            return [(0, "не указано"), *equipment_group_choices]
        return [(0, "не указано")]

    monkeypatch.setattr(
        machine_services.choices_cache,
        "get_choices_with_default",
        get_choices_with_default,
    )
    monkeypatch.setattr(
        machine_services.choices_cache,
        "get_choices",
        lambda *_args, **_kwargs: [],
    )


def test_machine_details_keeps_linked_type_missing_from_versioned_choices(monkeypatch):
    _patch_choices(monkeypatch, [])
    form = _form()
    machine = SimpleNamespace(
        id_equipment_group=317,
        equipment_group=SimpleNamespace(name="ТЭЦ<90 ата"),
    )

    machine_services._fill_main_form_choices(form, machine)

    assert (317, "ТЭЦ<90 ата") in form.id_equipment_group.choices
    assert form.id_equipment_group.data == 317


def test_machine_details_does_not_duplicate_type_already_in_choices(monkeypatch):
    _patch_choices(monkeypatch, [(317, "ТЭЦ<90 ата")])
    form = _form()
    machine = SimpleNamespace(
        id_equipment_group=317,
        equipment_group=SimpleNamespace(name="ТЭЦ<90 ата"),
    )

    machine_services._fill_main_form_choices(form, machine)

    assert form.id_equipment_group.choices.count((317, "ТЭЦ<90 ата")) == 1


def test_machine_details_filters_equipment_group_types_by_station_technology_and_order(monkeypatch):
    _patch_choices(
        monkeypatch,
        [(31, "High order"), (32, "Wrong technology"), (33, "Low order"), (34, "No display order")],
    )
    groups = [
        SimpleNamespace(id=31, name="High order", display_order=20, station_type=SimpleNamespace(name="ТЭС")),
        SimpleNamespace(id=32, name="Wrong technology", display_order=1, station_type=SimpleNamespace(name="ГЭС")),
        SimpleNamespace(id=33, name="Low order", display_order=5, station_type=SimpleNamespace(name=" тэс ")),
        SimpleNamespace(id=34, name="No display order", display_order=None, station_type=SimpleNamespace(name="ТЭС")),
    ]

    monkeypatch.setattr(machine_services, "_load_equipment_group_records", lambda _ids: groups)
    form = _form()
    station = SimpleNamespace(station_type=SimpleNamespace(name="ТЭС"))

    machine_services._fill_main_form_choices(form, machine=None, station=station)

    assert form.id_equipment_group.choices == [
        (0, "не указано"),
        (33, "Low order"),
        (31, "High order"),
        (34, "No display order"),
    ]


def test_machine_details_keeps_only_matching_legacy_group_when_missing_from_choices(monkeypatch):
    _patch_choices(monkeypatch, [])
    monkeypatch.setattr(machine_services, "_load_equipment_group_records", lambda _ids: [])
    form = _form()
    machine = SimpleNamespace(
        id_equipment_group=317,
        equipment_group=SimpleNamespace(
            id=317,
            name="Legacy matching group",
            display_order=4,
            station_type=SimpleNamespace(name="ТЭС"),
        ),
    )
    station = SimpleNamespace(station_type=SimpleNamespace(name="тэс"))

    machine_services._fill_main_form_choices(form, machine, station)

    assert form.id_equipment_group.choices == [(0, "не указано"), (317, "Legacy matching group")]


def test_machine_details_uses_canonical_equipment_group_types_without_alias_duplicates(monkeypatch):
    _patch_choices(
        monkeypatch,
        [(31, "ТЭЦ-130"), (41, "ТЭЦ-130")],
    )
    groups = [
        SimpleNamespace(
            id=31,
            name="ТЭЦ-130",
            display_order=1,
            canonical_equipment_group_id=None,
            station_type=SimpleNamespace(name="ТЭС"),
        ),
        SimpleNamespace(
            id=41,
            name="ТЭЦ-130",
            display_order=1,
            canonical_equipment_group_id=31,
            station_type=SimpleNamespace(name="ТЭС"),
        ),
    ]
    monkeypatch.setattr(machine_services, "_load_equipment_group_records", lambda _ids: groups)
    form = _form()
    form.id_equipment_group.data = 41
    machine = SimpleNamespace(
        id_equipment_group=41,
        equipment_group=groups[1],
    )
    station = SimpleNamespace(station_type=SimpleNamespace(name="ТЭС"))

    machine_services._fill_main_form_choices(form, machine, station)

    assert form.id_equipment_group.choices == [(0, "не указано"), (31, "ТЭЦ-130")]
    assert form.id_equipment_group.data == 31
