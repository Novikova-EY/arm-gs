from types import SimpleNamespace
from unittest.mock import Mock

from app.fuel.services.equipment_groups import equipment_group_edit_services as edit_services


def _configure_regional_district_query(monkeypatch, districts):
    query = Mock()
    query.order_by.return_value = query
    query.all.return_value = districts

    regional_district_model = SimpleNamespace(
        query=object(),
        name="name",
        id="id",
    )
    version_filter = Mock(return_value=query)
    monkeypatch.setattr(edit_services, "RegionalDistrict", regional_district_model)
    monkeypatch.setattr(edit_services, "filter_by_explicit_db_version", version_filter)
    return query, version_filter, regional_district_model


def test_regional_district_choices_deduplicate_labels_and_keep_selected_id(monkeypatch):
    districts = [
        SimpleNamespace(id=11, name="Тестовая область"),
        SimpleNamespace(id=12, name="Тестовая область"),
        SimpleNamespace(id=13, name="Тестовая область"),
        SimpleNamespace(id=14, name="Тестовая область"),
        SimpleNamespace(id=15, name="Тестовая область"),
        SimpleNamespace(id=16, name="Тестовая область"),
        SimpleNamespace(id=17, name="Другой регион"),
    ]
    query, version_filter, model = _configure_regional_district_query(
        monkeypatch, districts
    )

    choices = edit_services._regional_district_choices(
        SimpleNamespace(regional_district_id=14), 7
    )

    assert choices == [
        ("", "–"),
        ("14", "Тестовая область"),
        ("17", "Другой регион"),
    ]
    version_filter.assert_called_once_with(model.query, model, 7)
    query.order_by.assert_called_once_with(model.name, model.id)


def test_regional_district_choices_use_first_id_when_no_duplicate_is_selected(monkeypatch):
    districts = [
        SimpleNamespace(id=21, name="Тестовая область"),
        SimpleNamespace(id=22, name="Тестовая область"),
    ]
    _configure_regional_district_query(monkeypatch, districts)

    choices = edit_services._regional_district_choices(
        SimpleNamespace(regional_district_id=None), 7
    )

    assert choices == [("", "–"), ("21", "Тестовая область")]
