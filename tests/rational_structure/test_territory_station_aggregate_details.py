from decimal import Decimal

from app.rational_structure.services.territory_equipment_hierarchy_services import build_equipment_hierarchy
from app.rational_structure.services.territory_equipment_services import _station_aggregate_details


def _aggregate(station_type, station_id, machine_id, power, station='Station'):
    return dict(
        year=None, station=station, number=str(machine_id), name=f'Machine {machine_id}',
        power=Decimal(power), station_id=station_id, machine_id=machine_id, pgu_machine_id=None,
    )


def test_station_aggregate_details_classifies_hydro_by_station_total_and_keeps_other_types():
    records = [
        (1, 'ГЭС', 'Hydro 1', 11, '1', 'Unit 1', 2025, 25),
        (1, 'ГЭС', 'Hydro 1', 12, '2', 'Unit 2', 2025, 25),
        (2, 'ГЭС', 'Hydro 2', 21, '1', 'Unit 1', 2025, 49),
        (3, 'ВЭС', 'Wind', 31, '1', 'Unit 1', 2025, 30),
        (4, 'СЭС', 'Solar', 41, '1', 'Unit 1', 2025, 20),
        (5, 'ГАЭС', 'Pump storage', 51, '1', 'Unit 1', 2025, 100),
        (6, 'СНЭЭ', 'Storage', 61, '1', 'Unit 1', 2025, 40),
    ]

    details = _station_aggregate_details(records)

    assert [item['machine_id'] for item in details['ГЭС более 50 МВт'][2025]] == [11, 12]
    assert [item['machine_id'] for item in details['ГЭС до 50 МВт'][2025]] == [21]
    assert details['ВЭС'][2025][0]['power'] == 30
    assert details['СЭС'][2025][0]['power'] == 20
    assert details['ГАЭС'][2025][0]['power'] == 100
    assert details['СНЭЭ'][2025][0]['power'] == 40


def test_equipment_rollups_include_station_aggregate_details_in_every_block():
    years = [2025]
    details = {
        'ГАЭС': {2025: [_aggregate('ГАЭС', 5, 51, 100)]},
        'СНЭЭ': {2025: [_aggregate('СНЭЭ', 6, 61, 40)]},
    }
    rows = []
    for block in range(4):
        rows.append(dict(key=f'block-{block}', number='18', label='Block', note='', cells=[''],
                         unit='МВт', section=False))
        for key, label, value in (
                ('hydro-small', 'ГЭС до 50 МВт', 20),
                ('wind', 'ВЭС', 30), ('solar', 'СЭС', 10)):
            aggregate = _aggregate(label, block + 1, block * 10 + value, value)
            rows.append(dict(key=f'{key}-{block}', number='', label=label, note='', cells=[str(value)],
                             unit='МВт', section=False,
                             cell_details=[[dict(label='', sign=1, aggregates=[aggregate])]]))

    hierarchy = build_equipment_hierarchy(
        rows, ['ВЭС', 'СЭС', 'ГАЭС', 'СНЭЭ', 'ГЭС'],
        {'ГАЭС': [Decimal(100)], 'СНЭЭ': [Decimal(40)]}, years,
        {'ГАЭС': [Decimal(100)], 'СНЭЭ': [Decimal(40)]},
        station_aggregate_details=details, total_years={2025: 2025})

    for block in range(4):
        rows_by_label = {row['label']: row for row in hierarchy if row.get('equipment_block') == f'equipment_block_{block}'}
        assert rows_by_label['ГЭС']['cell_details'][0][0]['aggregates'][0]['station'] == 'Station'
        assert len(rows_by_label['ВИЭ']['cell_details'][0][0]['aggregates']) == 2
        if block in (0, 3):
            assert rows_by_label['ГАЭС']['cell_details'][0][0]['aggregates'][0]['machine_id'] == 51
            assert rows_by_label['СНЭЭ']['cell_details'][0][0]['aggregates'][0]['machine_id'] == 61
        assert rows_by_label['Block']['cell_details'][0]
