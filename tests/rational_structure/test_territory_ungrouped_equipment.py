from decimal import Decimal
from io import BytesIO
import re
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

from test_territory_data import database, http_client, territory_database, territory_client
from test_territory_equipment import runtime_row, sources
from app.rational_structure.services import territory_equipment_services as equipment
from app.rational_structure.services.territory_equipment_hierarchy_services import build_equipment_hierarchy
from app.rational_structure.services.territory_ungrouped_equipment_services import (
    ungrouped_equipment_rows, ungrouped_equipment_series,
)


def test_empty_equipment_rows_are_removed_but_populated_identity_remains():
    rows = []
    for index in range(4):
        rows.append(dict(key=f'original_{index}', label='Исходный блок', number='18', unit='МВт',
                         note='', section=False, cells=['']))
        rows.append(dict(key=f'empty_{index}', label='Пустая группа', number='', unit='МВт',
                         note='', section=False, cells=[''], equipment_identity=('aes', 'empty'),
                         generation_type='АЭС', virtual=True))
        rows.append(dict(key=f'diagnostic_{index}', label='Без группы оборудования', number='', unit='МВт',
                         note='', section=False, cells=['1760'] if index == 0 else [''],
                         equipment_identity=('aes', 'populated'), equipment_diagnostic=True,
                         generation_type='АЭС', virtual=True))

    totals = {'ГАЭС': [0], 'СНЭЭ': [0]}
    result = build_equipment_hierarchy(rows, [], totals, [2025], totals, ungrouped={})
    equipment_rows = [row for row in result if row.get('equipment_identity') == ('aes', 'populated')]

    assert len(equipment_rows) == 4
    assert [row['cells'] for row in equipment_rows].count(['1760']) == 1
    assert all(row['label'] != 'Пустая группа' for row in result)


def test_zero_ungrouped_series_does_not_create_diagnostic_rows():
    rows = [dict(key=f'original_{index}', label='Исходный блок', number='18', unit='МВт',
                 note='', section=False, cells=['']) for index in range(4)]
    blocks = ('total', 'first', 'second', 'remaining')
    item = {
        metric: {block: [Decimal(0)] for block in blocks}
        for metric in ('series', 'counts')
    }

    result = build_equipment_hierarchy(
        rows, [], {'ГАЭС': [0], 'СНЭЭ': [0]}, [2025], {'ГАЭС': [0], 'СНЭЭ': [0]},
        ungrouped={('АЭС', ''): item})

    assert all(row['label'] != 'Без группы оборудования' for row in result)


def test_empty_ungrouped_items_do_not_create_placeholder_rows():
    rows = [dict(key=f'original_{index}', label='Исходный блок', number='18', unit='МВт',
                 note='', section=False, cells=['']) for index in range(4)]
    result = build_equipment_hierarchy(
        rows, [], {'ГАЭС': [0], 'СНЭЭ': [0]}, [2025], {'ГАЭС': [0], 'СНЭЭ': [0]}, ungrouped={})

    assert len(result) >= 4
    assert all(row['label'] != 'Без группы оборудования' for row in result)


def test_ungrouped_remaining_details_show_total_and_both_deductions():
    rows = [runtime_row(1, None, first=2026, second=None),
            runtime_row(2, None, first=None, second=2026)]
    powers = [(machine, None, 2024, Decimal(100)) for machine in (1, 2)]
    item = ungrouped_equipment_series(rows, [], powers, [2026], 2024, 1)['ТЭС', 'газ']

    count_row, power_row = ungrouped_equipment_rows(item, 'ТЭС', 'газ', 'remaining', [2026])

    assert count_row['cells'] == ['']
    assert [(component['label'], component['sign']) for component in power_row['cell_details'][0]] == [
        ('Всего', 1), ('− Первый ресурс', -1), ('− Второй ресурс', -1)]
    assert [len(component['aggregates']) for component in power_row['cell_details'][0]] == [2, 1, 1]


def test_ungrouped_uses_explicit_card_type_and_preserves_other_fuels():
    groups = [SimpleNamespace(id=1, name='ВВЭР-1000', id_technology_type=2),
              SimpleNamespace(id=2, name='Не указано', id_technology_type=None)]
    rows = [runtime_row(1, None, fuel='NUCLEAR'), runtime_row(2, 1, fuel='NUCLEAR'),
            runtime_row(3, None, fuel='MAZUT'), runtime_row(4, 2, fuel='GAZ'),
            runtime_row(5, 0, fuel='UGOL'), runtime_row(6, 999, fuel='GAZ', zone=2),
            runtime_row(7, None, part=70), runtime_row(7, None, part=71)]
    rows[0]['values']['L'] = 'ВВЭР-1000'
    rows.append(rows[-1])
    powers = [(row['machine_id'], row['pgu_machine_id'], year, Decimal(10))
              for row in rows for year in (2024, 2026)]
    data = ungrouped_equipment_series(rows, groups, powers, [2024, 2026], 2024, 1)
    assert set(data) == {('АЭС', ''), ('ТЭС', 'прочие'), ('ТЭС', 'газ'), ('ТЭС', 'уголь')}
    assert data['АЭС', '']['series']['total'] == [10, 10]
    assert data['ТЭС', 'газ']['series']['total'] == [30, 30]
    assert data['ТЭС', 'газ']['counts']['total'] == [3, 3]
    assert data['ТЭС', 'газ']['series']['first'] == [0, 30]
    assert {item['number'] for item in data['ТЭС', 'газ']['contributors']['series']['total'][0]} == {'4', '70', '71'}
    assert data['ТЭС', 'прочие']['series']['total'] == [10, 10]


@pytest.mark.parametrize('zone', [0, 1])
def test_diagnostic_rows_in_all_blocks_visible_readonly_detailed_and_exported(territory_client, sources, monkeypatch, zone):
    rows, groups, technologies, powers, base = sources
    rows[0]['equipment_group_type_id'] = None
    monkeypatch.setattr(equipment, 'load_territory_equipment_sources',
                        lambda version: (rows, groups, technologies, powers, base))
    client, _ = territory_client
    query = dict(energy_zone_id=zone, sheet='equipment', start_year=2025, end_year=2026)
    response = client.get('/rational_structure/territory_inputs', query_string=query)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    diagnostics = [(attrs, body) for attrs, body in re.findall(r'<tr([^>]*)>(.*?)</tr>', html, re.S)
                   if 'data-equipment-diagnostic' in attrs and 'data-equipment-verification' not in attrs]
    assert len(diagnostics) == 4 * 2
    assert 'Всего до проведения мероприятий: Для лет' not in html
    assert not re.search(r'ungrouped_(?:total|first|second|remaining)_(?:ВИЭ|ГЭС|ГАЭС|СНЭЭ)_', html)
    for attrs, body in diagnostics:
        assert '>Без группы оборудования</th>' in body
        assert 'data-value-row' not in attrs and 'name="value_' not in body
        if 'data-equipment-group=' in attrs:
            assert 'Тип группы оборудования в карточке не задан.' in body
        else:
            assert 'Повторно в итог не включается' in body
    assert 'data-equipment-row-key="tes_total_1_газ_None"' in html
    assert 'aria-controls="equipment-tes_total_1_газ_None-2025"' in html
    assert 'ungrouped_total_ТЭС_газ_series' not in html
    ungrouped = [body for attrs, body in re.findall(r'<tr([^>]*)>(.*?)</tr>', html, re.S)
                 if '>Без группы оборудования</th>' in body and 'data-equipment-verification' not in attrs]
    assert len(ungrouped) == len(diagnostics)
    assert 'Станция 1, 1 – Агрегат 1' in re.sub(r'<[^>]+>', '', html)
    result = client.get('/rational_structure/territory_inputs/export', query_string=query)
    assert result.status_code == 200
    book = load_workbook(BytesIO(result.data))
    try:
        diagnostic = [row for row in book.active.values if row[1] == 'Без группы оборудования'
                      and row[-1]]
        assert len(diagnostic) == len(diagnostics)
        assert any(row[2] == 'МВт' and row[3] == 150 for row in diagnostic)
    finally:
        book.close()

