"""Summary note edits are committed and returned without changing the text."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.power_demand.services import demand_parameter_services as parameters


@pytest.mark.parametrize("value", [
    "Нужен ручной ввод К совм по годам",
    " Примечание с завершающим пробелом ",
    "Строка 1\nСтрока 2\n",
    "",
])
def test_summary_note_save_commits_exact_text(monkeypatch, value):
    row = SimpleNamespace(
        __table__=SimpleNamespace(columns={"note": object()}),
        id=7,
        database_version_id=1,
        id_union_energy_system=42,
        is_historical_maximum=True,
        perimeter_variant_code=None,
        note="Старое значение",
    )
    second_version_row = SimpleNamespace(
        __table__=SimpleNamespace(columns={"note": object()}),
        id=8,
        database_version_id=2,
        id_union_energy_system=42,
        is_historical_maximum=True,
        perimeter_variant_code=None,
        note="Старое значение",
    )
    rows = {1: row, 2: second_version_row}
    model = SimpleNamespace(
        id_union_energy_system=42,
        query=SimpleNamespace(get=lambda row_id: row if row_id == 7 else None),
    )
    session = MagicMock()
    monkeypatch.setattr(parameters, "all_database_version_ids_for_refdata", lambda: [1, 2])
    monkeypatch.setattr(parameters, "get_current_version", lambda: 1)
    monkeypatch.setattr(parameters, "_username", lambda: "editor")
    monkeypatch.setattr(parameters, "_summary_demand_model_class", lambda _: model)
    monkeypatch.setattr(parameters, "_validate_summary_parent_binding", lambda *args: None)
    monkeypatch.setattr(parameters, "_resolve_summary_parent_id_for_version", lambda *args: 42)
    monkeypatch.setattr(parameters, "_resolve_perimeter_variant_for_save", lambda _: None)
    monkeypatch.setattr(
        parameters,
        "find_demand_row_for_summary_slice_resolving_pvc",
        lambda *args, **kwargs: rows[kwargs["database_version_id"]],
    )
    monkeypatch.setattr(parameters, "_summary_row_pd_snapshot", lambda _: {})
    monkeypatch.setattr(parameters, "_maybe_log_pd_summary_cell", lambda *args, **kwargs: None)
    monkeypatch.setattr(parameters.db, "session", session)

    displayed = parameters.save_demand_summary_cell(
        "UnionEnergySystemDemandParameter",
        "entity_note",
        value,
        rounding_digits=1,
        row_id=7,
        slice_key="hist",
        parent_fk_column="id_union_energy_system",
        parent_id=42,
        summary_log_scope="oes",
    )

    expected = value if value else "–"
    assert row.note == (value if value else None)
    assert second_version_row.note == (value if value else None)
    assert displayed == expected
    session.commit.assert_called_once()
    session.refresh.assert_called_once_with(row)

