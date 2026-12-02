from types import SimpleNamespace
from unittest.mock import Mock

from app.fuel.services.equipment_groups import equipment_group_edit_services as edit_services


def test_equipment_group_type_choices_include_only_tes_types(monkeypatch):
    query = Mock()
    query.filter.return_value = query
    query.order_by.return_value = query
    query.all.return_value = [SimpleNamespace(id=23, name="ТЭС-группа")]
    tes_condition = object()
    equipment_group_type_model = Mock()
    equipment_group_type_model.query = object()
    equipment_group_type_model.station_type.has.return_value = tes_condition
    equipment_group_type_model.display_order.asc.return_value.nullslast.return_value = "display_order"
    equipment_group_type_model.name = "name"
    equipment_group_type_model.id = "id"
    station_type_model = Mock()
    station_type_model.name.ilike.return_value = "ТЭС"
    version_filter = Mock(return_value=query)

    monkeypatch.setattr(edit_services, "EquipmentGroupType", equipment_group_type_model)
    monkeypatch.setattr(edit_services, "StationType", station_type_model)
    monkeypatch.setattr(edit_services, "filter_by_explicit_db_version", version_filter)
    monkeypatch.setattr(edit_services, "_effective_group_database_version_id", lambda group: 12)

    choices = edit_services._equipment_group_type_choices(SimpleNamespace(id=22682))

    assert choices == [("", "–"), ("23", "ТЭС-группа")]
    station_type_model.name.ilike.assert_called_once_with("тэс")
    equipment_group_type_model.station_type.has.assert_called_once_with("ТЭС")
    query.filter.assert_called_once_with(tes_condition)
