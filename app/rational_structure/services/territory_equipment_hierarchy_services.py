from collections import defaultdict
from decimal import Decimal

from app.rational_structure.services.territory_ungrouped_equipment_services import ungrouped_equipment_rows


def _has_nonzero_values(values):
    return any(Decimal(str(value or '0')) != 0 for value in values)


def _has_item_values(item):
    return item is not None and any(
        _has_nonzero_values(values)
        for metric in ('series', 'counts')
        for values in item[metric].values()
    )


def _summary_row(key, label, rows, years, unit='МВт'):
    cells = []
    for index in range(len(years)):
        value = sum((Decimal(row['cells'][index] or '0') for row in rows if row['unit'] == unit), Decimal(0))
        cells.append(str(value) if value else '')
    return dict(key=key, label=label, number='', unit=unit, note='', section=False,
                readonly=True, virtual=True, formula='', cells=cells)


def _rollup_cell_details(rows, years, unit='МВт'):
    cell_details = []
    for index in range(len(years)):
        components = defaultdict(list)
        for row in rows:
            if row['unit'] != unit:
                continue
            for component in (row.get('cell_details') or [[] for _ in years])[index]:
                components[component.get('label', ''), component.get('sign', 1)].extend(
                    component['aggregates'])
        cell_details.append([
            dict(label=label, sign=sign, aggregates=aggregates)
            for (label, sign), aggregates in components.items() if aggregates
        ])
    return cell_details


def _station_type_cell_details(station_details, station_type, years, total_years, block_index):
    source_by_year = station_details.get(station_type, {})
    result = []
    for year in years:
        source_year = total_years[year] if block_index == 0 and total_years else year
        aggregates = source_by_year.get(source_year, [])
        result.append([dict(label='', sign=1, aggregates=aggregates)] if aggregates else [])
    return result


def build_equipment_hierarchy(rows, station_types, station_totals, years, initial_station_totals, *,
                              ungrouped=None, station_aggregate_details=None, total_years=None):
    populated_identities = {
        row['equipment_identity'] for row in rows
        if row.get('equipment_identity') is not None and _has_nonzero_values(row['cells'])
    }
    rows = [row for row in rows if row.get('equipment_identity') is None
            or row['equipment_identity'] in populated_identities]
    type_by_label = {'ГЭС до 50 МВт': 'ГЭС', 'ГЭС более 50 МВт': 'ГЭС', 'ВЭС': 'ВИЭ', 'СЭС': 'ВИЭ'}
    technology_order = {name: index for index, name in enumerate(station_types)}
    type_order = []
    for name in [*station_types, 'АЭС', 'ГЭС', 'ТЭС', 'ВИЭ', 'ГАЭС', 'СНЭЭ']:
        name = 'ВИЭ' if name in ('ВЭС', 'СЭС') else name
        if name in ('АЭС', 'ГЭС', 'ТЭС', 'ВИЭ', 'ГАЭС', 'СНЭЭ') and name not in type_order:
            type_order.append(name)
    blocks = []
    for row in rows:
        if str(row['number']).strip() == '18':
            blocks.append([row, []])
        elif blocks:
            blocks[-1][1].append(row)
    result = []
    for block_index, (original, children) in enumerate(blocks):
        block_key = f'equipment_block_{block_index}'
        groups = defaultdict(list)
        for row in children:
            if row['section']:
                continue
            generation_type = row.get('generation_type') or type_by_label.get(row['label'])
            if generation_type is not None:
                fuel = row.get('generation_fuel', '') if generation_type == 'ТЭС' else ''
                groups[generation_type, fuel].append(row)
        group_rows = []
        body = []
        for generation_type in type_order:
            fuels = [fuel for kind, fuel in groups if kind == generation_type] or ['']
            if generation_type == 'ТЭС' and any(fuels):
                fuels.sort(key=lambda fuel: (fuel != 'газ', fuel != 'уголь', fuel))
                thermal_leaves = [row for fuel in fuels for row in groups[generation_type, fuel]]
                thermal_key = f'{block_key}_tes'
                units = ['шт', 'МВт'] if any(row['unit'] == 'шт' for row in thermal_leaves) else ['МВт']
                for unit in units:
                    summary = _summary_row(f'{thermal_key}_{unit}', 'ТЭС', thermal_leaves, years, unit=unit)
                    summary.update(subsection=True, equipment_rollup='thermal', equipment_group=thermal_key,
                                   equipment_block=block_key, equipment_parent=block_key,
                                   equipment_identity=('thermal', unit),
                                   equipment_filter_technology='ТЭС', equipment_filter_technology_label='ТЭС',
                                   cell_details=_rollup_cell_details(thermal_leaves, years, unit))
                    body.append(summary)
            for fuel in fuels:
                label = f'ТЭС ({fuel})' if fuel else generation_type
                group_key = f'{block_key}_type_{len(group_rows)}'
                leaves = groups[generation_type, fuel]
                if generation_type == 'ВИЭ':
                    leaves.sort(key=lambda row: technology_order.get(row['label'], len(station_types)))
                summary = _summary_row(group_key, label, leaves, years)
                summary.update(subsection=True, equipment_rollup='type', equipment_group=group_key,
                               equipment_block=block_key, equipment_parent=block_key,
                               equipment_identity=('type', generation_type, fuel, 'МВт'),
                               equipment_filter_technology=generation_type,
                               equipment_filter_technology_label=generation_type,
                               cell_details=_rollup_cell_details(leaves, years))
                if generation_type in ('ГАЭС', 'СНЭЭ') and block_index in (0, 3):
                    totals = initial_station_totals if block_index == 0 else station_totals
                    summary['cells'] = [str(value) if value else ''
                                        for value in totals[generation_type]]
                    summary['cell_details'] = _station_type_cell_details(
                        station_aggregate_details or {}, generation_type, years, total_years, block_index)
                group_rows.append(summary)
                count_leaves = [row for row in leaves if row['unit'] == 'шт']
                if count_leaves:
                    count_summary = _summary_row(f'{group_key}_counts', label, count_leaves, years, unit='шт')
                    count_summary.update(subsection=True, equipment_rollup='type', equipment_group=group_key,
                                         equipment_block=block_key, equipment_parent=block_key,
                                         equipment_identity=('type', generation_type, fuel, 'шт'),
                                         equipment_filter_technology=generation_type,
                                         equipment_filter_technology_label=generation_type)
                    body.append(count_summary)
                body.append(summary)
                for row in leaves:
                    body.append(dict(row, equipment_parent=block_key, equipment_group=group_key,
                                     equipment_block=block_key, equipment_identity=row.get(
                                         'equipment_identity', ('leaf', generation_type, row['label'], row['unit'])),
                                     equipment_filter_technology=generation_type,
                                     equipment_filter_technology_label=generation_type))
                has_ungrouped_leaf = any(row['label'] == 'Без группы оборудования' for row in leaves)
                if ungrouped is not None and generation_type in ('ТЭС', 'АЭС') and not has_ungrouped_leaf:
                    item = ungrouped.get((generation_type, fuel))
                    block = ('total', 'first', 'second', 'remaining')[block_index]
                    if _has_item_values(item):
                        for row in ungrouped_equipment_rows(
                                item, generation_type, fuel, block, years):
                            # Диагностический срез уже входит в leaves; отсутствие equipment_group исключает повторный счет в JS.
                            body.append(dict(row, equipment_parent=block_key, equipment_block=block_key,
                                             equipment_filter_technology=generation_type,
                                             equipment_filter_technology_label=generation_type))
        total = _summary_row(original['key'], original['label'], group_rows, years)
        total['cell_details'] = _rollup_cell_details(group_rows, years)
        total.update(number='18', note=original['note'], equipment_rollup='block', equipment_block=block_key,
                     equipment_identity=('block',))
        result.extend([total, *body])
    return result


def build_equipment_verification_rows(rows, years):
    blocks = defaultdict(dict)
    for row in rows:
        blocks[row['equipment_block']][row['equipment_identity']] = row
    formula = ('Всего до проведения мероприятий − Первый ресурс − Второй ресурс '
               '− Всего за вычетом первого и второго ресурса.')
    result = []
    for identity, original in blocks['equipment_block_0'].items():
        sources = [blocks[f'equipment_block_{index}'].get(identity) for index in range(4)]
        cells = [str(Decimal(sources[0]['cells'][index] or '0') - sum(
            (Decimal(source['cells'][index] or '0') for source in sources[1:] if source is not None), Decimal(0)))
                 for index in range(len(years))]
        key = f'equipment_check_{len(result)}'
        row = dict(original, key=key, number='', cells=cells, note='', readonly=True, virtual=True,
                   formula=formula, cell_details=[], equipment_verification=True,
                   verification_sources=[source['key'] if source is not None else None for source in sources],
                   verification_errors=[Decimal(value) != 0 for value in cells],
                   equipment_block='equipment_check')
        if original.get('equipment_rollup') == 'block':
            row.update(label='Проверка', equipment_parent=None, equipment_rollup='verification')
        else:
            row.update(equipment_parent='equipment_check', equipment_rollup='verification_type'
                       if original.get('equipment_rollup') else None)
        row.pop('equipment_group', None)
        result.append(row)
    return result
