from pathlib import Path


MACHINE_TEMPLATE = (
    Path(__file__).resolve().parents[2]
    / "app"
    / "templates"
    / "generation"
    / "stations"
    / "machine_details.html"
)


def test_machine_fuel_cells_compare_with_equipment_group_extra_fuel():
    template = MACHINE_TEMPLATE.read_text(encoding="utf-8")

    assert 'id="machine-fuel-table"' in template
    assert 'data-module-extra-fuel="{{ module_extra_fuel or \'\' }}"' in template
    assert "td.fuel-module-mismatch" in template
    assert "normalizeFuel(selectedOption) !== normalizeFuel(expectedFuel)" in template
    assert "table.addEventListener('change'" in template


def test_machine_tes_type_table_shows_ved_type_and_highlights_differences():
    template = MACHINE_TEMPLATE.read_text(encoding="utf-8")

    assert 'id="machine-tes-type-module-table"' in template
    assert 'Тип ТЭС (по модулю Топливо)' in template
    assert 'data-module-tes-type="{{ module_tes_type or \'\' }}"' in template
    assert "td.tes-module-mismatch" in template
    assert "updateTesTypeMismatchHighlights" in template
    assert template.index('id="machine-tes-type-module-table"') < template.index(
        'id="machine-fuel-module-table"'
    )
