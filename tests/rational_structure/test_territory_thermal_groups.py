from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from test_territory_data import database, http_client, territory_database, territory_client
from test_territory_equipment import runtime_row, sources, series
from app.rational_structure.services import territory_equipment_services as equipment
from app.rational_structure.services.thermal_equipment_groups import thermal_equipment_group_label


@pytest.mark.parametrize('label', ['ТЭЦ<90 ата', 'ТЭЦ-90 ата', 'ТЭЦ-130 ата'])
@pytest.mark.parametrize('fuel', ['GAZ', 'UGOL'])
@pytest.mark.parametrize('has_base', [True, False])
@pytest.mark.parametrize('reverse', [True, False])
def test_r_variants_merge_power_counts_resources_and_contributors(sources, label, fuel, has_base, reverse):
    rows, groups, _, powers, _ = sources
    groups[:] = [SimpleNamespace(id=1, name=label if has_base else f'{label} (р)', id_station_type=1),
                 SimpleNamespace(id=2, name=f'{label} (Р)', id_station_type=1)]
    if reverse:
        groups.reverse()
    rows[:] = [runtime_row(1, 1, fuel, first=2026, second=None),
               runtime_row(2, 2, fuel, first=None, second=2028)]
    powers[:] = [(machine, None, year, Decimal(machine * 10))
                 for machine in (1, 2) for year in range(2024, 2029)]
    data = series(sources, [2025, 2026, 2028])
    assert len(data) == 1
    item = data[0]
    expected_group = 'ТЭЦ-90 ата' if '90' in label else 'ТЭЦ-130 ата'
    assert item['group'] == expected_group
    if has_base:
        assert item['key'][2] == 1
    assert item['series'] == dict(total=[30, 30, 30], first=[0, 10, 10], second=[0, 0, 20], remaining=[30, 20, 0])
    assert item['counts'] == dict(total=[2, 2, 2], first=[0, 1, 1], second=[0, 0, 1], remaining=[2, 1, 0])
    assert [row['machine_id'] for row in item['contributors']['series']['total'][0]] == [1, 2]
    assert item['contributors']['series']['first'][-1][0]['machine_id'] == 1
    assert item['contributors']['series']['second'][-1][0]['machine_id'] == 2


@pytest.mark.parametrize(('name', 'expected'), [
    ('ТЭЦ<90 ата', 'ТЭЦ-90 ата'),
    ('ТЭЦ<90 ата (Р)', 'ТЭЦ-90 ата'),
    ('ТЭЦ-90 ата (Р)', 'ТЭЦ-90 ата'),
    ('ТЭЦ-130 ата (Р)', 'ТЭЦ-130 ата'),
    ('Блоки 150Т (рек)', 'Блоки 150К'),
    ('Блоки 200Т (рек)', 'Блоки 200К'),
    ('Блоки 300Т (рек)', 'Блоки 300К'),
])
def test_equipment_group_names_use_shared_thermal_labels(name, expected):
    assert thermal_equipment_group_label(name) == expected


def test_missing_groups_merge_across_technologies_and_placeholder_reference_values(sources):
    rows, groups, _, powers, _ = sources
    groups.extend(SimpleNamespace(id=group_id, name=name, id_station_type=2) for group_id, name in (
        (0, 'не указано'), (8, 'Не указано'), (9, 'Без группы оборудования'), (10, '')))
    rows[:] = [runtime_row(index, group, technology=1 if index % 2 else 2)
               for index, group in enumerate((None, None, 0, 999, 8, 9, 10), 1)]
    powers[:] = [(row['machine_id'], None, year, Decimal(10)) for row in rows for year in (2024, 2025, 2026)]
    data = series(sources, [2025, 2026])
    assert len(data) == 1
    item = data[0]
    assert item['key'] == (1, 'газ', None)
    assert item['group'] == 'Без группы оборудования'
    assert item['series']['total'] == [70, 70]
    assert item['series']['remaining'] == [70, 0]
    assert item['counts']['total'] == [7, 7]
    assert len(item['contributors']['series']['total'][0]) == 7


def test_nuclear_card_groups_are_not_merged_by_r_suffix(sources):
    rows, groups, technologies, powers, _ = sources
    technologies[:] = [SimpleNamespace(id=2, name='АЭС')]
    groups[:] = [SimpleNamespace(id=1, name='Реактор', id_station_type=2),
                 SimpleNamespace(id=2, name='Реактор (Р)', id_station_type=2)]
    rows[:] = [runtime_row(1, 1, 'NUCLEAR'), runtime_row(2, 2, 'NUCLEAR')]
    powers[:] = [(machine, None, 2024, Decimal(100)) for machine in (1, 2)]
    data = series(sources, [2025])
    assert [item['group'] for item in data] == ['Реактор', 'Реактор (Р)']
    assert [item['series']['total'] for item in data] == [[100], [100]]


@pytest.mark.parametrize(('fuel_code', 'fuel_label'), [('GAZ', 'газ'), ('UGOL', 'уголь')])
def test_r_variants_render_and_export_as_one_group_in_all_blocks(
        territory_client, sources, monkeypatch, fuel_code, fuel_label):
    rows, groups = sources[:2]
    groups[0].name = 'ТЭЦ<90 ата'
    groups[1].name = 'ТЭЦ<90 ата (Р)'
    rows[:] = rows[:2]
    rows[0]['fuel_code'] = fuel_code
    rows[1]['fuel_code'] = fuel_code
    monkeypatch.setattr(equipment, 'load_territory_equipment_sources', lambda version: sources)
    monkeypatch.setattr(
        equipment, 'load_territory_station_power_totals',
        lambda _version, _zone, years: {
            label: [0] * len(years)
            for labels in equipment.TERRITORY_STATION_POWER_LABELS.values()
            for label in labels
        },
    )
    monkeypatch.setattr(equipment, 'load_territory_station_aggregate_details', lambda *args: {})
    monkeypatch.setattr(equipment, 'load_territory_station_types', lambda _version: [])
    client, _ = territory_client
    query = dict(energy_zone_id=1, sheet='equipment', start_year=2025, end_year=2028)
    response = client.get('/rational_structure/territory_inputs', query_string=query)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '(Р)' not in html
    expected_label = f'ТЭЦ-90 ата ({fuel_label})'
    assert html.count(f'>{expected_label}</th>') == 4 * 2
    response = client.get('/rational_structure/territory_inputs/export', query_string=query)
    assert response.status_code == 200
    book = load_workbook(BytesIO(response.data))
    try:
        exported = list(book.active.values)
        expected_label = f'ТЭЦ-90 ата ({fuel_label})'
        assert sum(row[1] == expected_label for row in exported) == 4 * 2
        powers = [row for row in exported if row[1:3] == (expected_label, 'МВт')]
        assert powers[0][3:7] == (250, 250, 250, 250)
        assert not any('(Р)' in str(row[1]) for row in exported)
    finally:
        book.close()
