const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
    constructor(dataset = {}) {
        this.dataset = dataset;
        this.children = [];
        this.handlers = {};
        this.attributes = {};
        this.hidden = false;
        this.checked = true;
        this.value = '';
        const classes = new Set();
        this.classList = {
            toggle(name, active) { if (active) classes.add(name); else classes.delete(name); },
            contains: name => classes.has(name),
        };
    }
    append(...children) { this.children.push(...children); }
    addEventListener(name, handler) { this.handlers[name] = handler; }
    emit(name) { this.handlers[name]?.({currentTarget: this}); }
    click() { this.emit('click'); }
    getAttribute(name) { return this.attributes[name]; }
    setAttribute(name, value) { this.attributes[name] = value; }
    querySelector() { return null; }
    querySelectorAll() { return this.children; }
}

function fixture({extraGroup = false, metrics = false} = {}) {
    const controls = Object.fromEntries(['toggle', 'search', 'all', 'options', 'status', 'apply', 'reset']
        .map(name => [name, new Element()]));
    const filter = new Element();
    filter.querySelector = selector => controls[selector.slice('[data-equipment-filter-'.length, -1)];
    const emptyButton = new Element();
    emptyButton.setAttribute('aria-pressed', 'true');
    const rows = [];
    for (const block of ['b0', 'b1', 'b2', 'b3', 'check']) {
        for (const [label, raw, rollup, technology] of [
            ['Группа А', '0', undefined, 'ТЭС'], ['Группа Б', '5', undefined, 'АЭС'],
            ['Без группы', '0', undefined, 'ТЭС'], ['Всего', '100', 'block', undefined],
            ['ТЭС', '100', 'type', 'ТЭС'], ['АЭС', '0', 'type', 'АЭС'],
            ['ГЭС', '', 'type', 'ГЭС'],
        ]) {
            const row = new Element({equipmentBlock: block, equipmentFilterLabel: label,
                equipmentFilterTechnology: technology, equipmentFilterTechnologyLabel: technology,
                equipmentRollup: rollup, equipmentUnit: 'МВт',
                equipmentGroup: ['Группа А', 'Без группы', 'ТЭС'].includes(label) ? `${block}_tes`
                    : ['Группа Б', 'АЭС'].includes(label) ? `${block}_АЭС` : `${block}_${label}`,
                equipmentGenerationType: label});
            row.append(new Element({rawValue: raw}));
            rows.push(row);
        }
        if (extraGroup) {
            const row = new Element({equipmentBlock: block, equipmentFilterLabel: 'Группа В',
                equipmentFilterTechnology: 'ГЭС', equipmentFilterTechnologyLabel: 'ГЭС',
                equipmentUnit: 'МВт', equipmentGroup: `${block}_ГЭС`});
            row.append(new Element({rawValue: '10'}));
            rows.push(row);
        }
    }
    if (metrics) {
        for (const block of ['b0', 'b1', 'b2', 'b3', 'check']) {
            const originals = rows.filter(row => row.dataset.equipmentBlock === block);
            for (const original of originals.filter(row => row.dataset.equipmentFilterTechnology || row.dataset.equipmentGenerationType === 'ТЭС')) {
                const count = new Element({...original.dataset, equipmentUnit: 'шт'});
                const countValue = original.dataset.equipmentFilterLabel === 'Без группы' ? '0'
                    : original.dataset.equipmentFilterTechnology === 'ТЭС' ? '2' : '3';
                count.append(new Element({rawValue: countValue}));
                rows.push(count);
            }
            for (const unit of ['МВт', 'шт']) {
                const thermal = new Element({equipmentBlock: block, equipmentUnit: unit,
                    equipmentRollup: 'thermal', equipmentGroup: `${block}_thermal`, equipmentFilterLabel: 'Все ТЭС',
                    equipmentFilterTechnology: 'ТЭС', equipmentFilterTechnologyLabel: 'ТЭС'});
                thermal.append(new Element({rawValue: '100'}));
                rows.push(thermal);
            }
            const storage = originals.find(row => row.dataset.equipmentFilterLabel === 'ГЭС');
            storage.children[0].dataset.rawValue = '50';
            storage.children[0].textContent = '50,0';
            storage.children[0].title = '50';
        }
    }
    const checks = rows.filter(row => row.dataset.equipmentBlock === 'check');
    const sources = ['b0', 'b1', 'b2', 'b3'].map(block => rows.filter(row => row.dataset.equipmentBlock === block));
    sources.forEach((block, blockIndex) => block.forEach((row, index) => { row.dataset.equipmentRowKey = `${blockIndex}_${index}`; }));
    checks.forEach((row, index) => {
        row.dataset.equipmentCheckSources = JSON.stringify(sources.map(block => block[index].dataset.equipmentRowKey));
        if (row.dataset.equipmentRollup) row.dataset.equipmentRollup = row.dataset.equipmentRollup === 'block' ? 'verification' : 'verification_type';
        delete row.dataset.equipmentGroup;
    });
    const editor = new Element();
    editor.dataset.rounding = '1';
    editor.querySelector = selector => ({'[data-equipment-filter]': filter, '#territory-empty-rows': emptyButton})[selector] || null;
    editor.querySelectorAll = selector => ({
        '[data-equipment-block]': rows,
            '[data-equipment-filter-technology]': rows.filter(row => row.dataset.equipmentFilterTechnology),
        '[data-value-row]': rows.filter(row => !row.dataset.equipmentRollup),
        '[data-equipment-group]': rows.filter(row => row.dataset.equipmentGroup),
        '[data-equipment-rollup]': rows.filter(row => row.dataset.equipmentRollup),
        '[data-equipment-row-key]': rows.filter(row => row.dataset.equipmentRowKey),
        '[data-equipment-check-sources]': checks,
    })[selector] || [];
    vm.runInNewContext(fs.readFileSync('app/static/js/rational_structure/territory_cells.js', 'utf8'), {
        document: {querySelector: () => editor, createElement: () => new Element()},
        window: {addEventListener() {}}, Intl,
    });
    const choose = ids => {
        filter.emit('show.bs.dropdown');
        controls.options.children.forEach((label, index) => { label.children[0].checked = ids.includes(String(index + 1)); });
        controls.apply.click();
    };
    return {controls, rows, filter, emptyButton, choose};
}

const excluded = row => row.classList.contains('territory-group-filter-hidden');

test('one technology applies to all blocks and verification, keeping its rows and hiding recalculated zero totals', () => {
    const ui = fixture();
    assert.equal(ui.controls.options.children.length, 3);
    ui.choose(['1']);
    for (const block of ['b0', 'b1', 'b2', 'b3', 'check']) {
        const rows = ui.rows.filter(row => row.dataset.equipmentBlock === block);
        assert.deepEqual(rows.map(excluded), [false, true, false, true, false, true, true]);
        assert.equal(Number(rows[3].children[0].dataset.rawValue), 0);
    }
    ui.emptyButton.click();
    assert.ok(ui.rows.filter(row => row.dataset.equipmentFilterTechnology === 'ТЭС').every(row => !row.hidden));
    assert.equal(ui.controls.status.textContent, '1');
});

test('multiple technologies, no selections and reset restore rows without changing other visibility classes', () => {
    const ui = fixture({extraGroup: true});
    const row = ui.rows[0];
    for (const name of ['territory-count-hidden', 'territory-transfer-hidden', 'territory-verification-hidden']) {
        row.classList.toggle(name, true);
    }
    ui.choose([]);
    assert.ok(ui.rows.filter(row => !row.dataset.equipmentRollup).every(excluded));
    ui.choose(['1', '2']);
    assert.equal(ui.controls.status.textContent, '2');
    assert.ok(ui.rows.filter(row => ['ТЭС', 'АЭС'].includes(row.dataset.equipmentFilterTechnology)).every(row => !excluded(row)));
    assert.ok(ui.rows.filter(row => row.dataset.equipmentFilterTechnology === 'ГЭС').every(excluded));
    ui.choose(['1', '2', '3']);
    assert.ok(ui.rows.every(row => !excluded(row)));
    ui.choose(['2']);
    ui.controls.reset.click();
    assert.ok(ui.rows.every(row => !excluded(row)));
    assert.equal(ui.controls.status.textContent, '');
    for (const name of ['territory-count-hidden', 'territory-transfer-hidden', 'territory-verification-hidden']) {
        assert.ok(row.classList.contains(name));
    }
    ui.filter.emit('show.bs.dropdown');
    assert.ok(ui.controls.options.children.every(label => label.children[0].checked));
});

test('search is case insensitive, select all affects only found technologies, reopening discards unapplied changes', () => {
    const ui = fixture();
    ui.filter.emit('show.bs.dropdown');
    ui.controls.all.checked = false;
    ui.controls.all.emit('change');
    ui.controls.search.value = ' аэс ';
    ui.controls.search.emit('input');
    assert.deepEqual(ui.controls.options.children.map(label => label.hidden), [true, false, true]);
    ui.controls.all.checked = true;
    ui.controls.all.emit('change');
    ui.controls.apply.click();
    assert.ok(ui.rows.filter(row => row.dataset.equipmentFilterTechnology === 'ТЭС').every(excluded));
    assert.ok(ui.rows.filter(row => row.dataset.equipmentFilterTechnology === 'АЭС').every(row => !excluded(row)));
    ui.controls.options.children[0].children[0].checked = true;
    ui.filter.emit('show.bs.dropdown');
    assert.equal(ui.controls.search.value, '');
    assert.deepEqual(ui.controls.options.children.map(label => label.children[0].checked), [false, true, false]);
});

function findRow(ui, block, label, unit = 'МВт') {
    return ui.rows.find(row => row.dataset.equipmentBlock === block
        && row.dataset.equipmentFilterLabel === label && row.dataset.equipmentUnit === unit);
}

const raw = row => row.children[0].dataset.rawValue;

test('filtered totals sum selected technologies by year and unit, including thermal totals and signed verification', () => {
    const ui = fixture({extraGroup: true, metrics: true});
    for (const [index, block] of ['b0', 'b1', 'b2', 'b3'].entries()) {
        const first = findRow(ui, block, 'Группа А');
        const second = findRow(ui, block, 'Группа Б');
        first.children[0].dataset.rawValue = ['0.1', '0', '0', '0.1'][index];
        second.children[0].dataset.rawValue = ['0.2', '0.01', '0.02', '0.1'][index];
        first.append(new Element({rawValue: '0.0000000001'}));
        second.append(new Element({rawValue: '0.0000000002'}));
        for (const row of ui.rows.filter(row => row.dataset.equipmentBlock === block
            && row.dataset.equipmentUnit === 'МВт' && row !== first && row !== second)) {
            row.append(new Element({rawValue: row.dataset.equipmentFilterLabel === 'Без группы' ? '0' : '100'}));
        }
    }
    for (const row of ui.rows.filter(row => row.dataset.equipmentBlock === 'check' && row.dataset.equipmentUnit === 'МВт')) {
        row.append(new Element({rawValue: '0'}));
    }
    ui.choose(['1', '2']);
    for (const [index, block] of ['b0', 'b1', 'b2', 'b3'].entries()) {
        for (const [label, expected] of [['ТЭС', ['0.1', '', '', '0.1'][index]],
            ['АЭС', ['0.2', '0.01', '0.02', '0.1'][index]],
            ['Всего', ['0.3', '0.01', '0.02', '0.2'][index]]]) {
            const summary = findRow(ui, block, label);
            assert.equal(raw(summary), expected);
        }
        assert.equal(findRow(ui, block, 'ТЭС').children[1].dataset.rawValue, '0.0000000001');
        assert.equal(findRow(ui, block, 'АЭС').children[1].dataset.rawValue, '0.0000000002');
        assert.equal(findRow(ui, block, 'Всего').children[1].dataset.rawValue, '0.0000000003');
        for (const label of ['ТЭС', 'Все ТЭС']) {
            const count = findRow(ui, block, label, 'шт');
            assert.equal(raw(count), '2');
            assert.equal(count.children[0].textContent, '2');
        }
        assert.equal(raw(findRow(ui, block, 'ГЭС')), '');
        assert.ok(excluded(findRow(ui, block, 'ГЭС')));
    }
    for (const label of ['ТЭС', 'Все ТЭС']) {
        const check = findRow(ui, 'check', label);
        assert.equal(raw(check), '0');
        assert.equal(check.children[1].dataset.rawValue, '-0.0000000002');
        assert.ok(!check.children[0].classList.contains('territory-verification-error'));
    }
    for (const label of ['АЭС', 'Всего']) {
        const check = findRow(ui, 'check', label);
        assert.equal(raw(check), '0.07');
        assert.equal(check.children[1].dataset.rawValue, label === 'АЭС' ? '-0.0000000004' : '-0.0000000006');
        assert.ok(check.children[0].classList.contains('territory-verification-error'));
    }
    assert.equal(raw(findRow(ui, 'check', 'Все ТЭС', 'шт')), '-4');
    assert.equal(raw(findRow(ui, 'b0', 'Группа В')), '10');
});

test('selected technologies without equipment groups keep their precomputed totals', () => {
    const ui = fixture();
    for (const block of ['b0', 'b1', 'b2', 'b3']) {
        const category = findRow(ui, block, 'ГЭС');
        category.children[0].dataset.rawValue = '50';
        category.children[0].textContent = '50,0';
        category.children[0].title = '50';
    }
    ui.choose(['3']);
    for (const block of ['b0', 'b1', 'b2', 'b3']) {
        assert.equal(raw(findRow(ui, block, 'ГЭС')), '50');
        assert.equal(raw(findRow(ui, block, 'Всего')), '50');
    }
});

test('changing selection does not accumulate sums and reset restores full totals including types without group leaves', () => {
    const ui = fixture({extraGroup: true, metrics: true});
    ui.choose(['2']);
    assert.equal(raw(findRow(ui, 'b0', 'Всего')), '5');
    assert.equal(raw(findRow(ui, 'b0', 'ГЭС')), '');
    ui.choose(['3']);
    assert.equal(raw(findRow(ui, 'b0', 'Всего')), '10');
    ui.choose([]);
    assert.ok(ui.rows.filter(row => row.dataset.equipmentRollup).every(excluded));
    ui.controls.reset.click();
    for (const block of ['b0', 'b1', 'b2', 'b3']) {
        assert.equal(raw(findRow(ui, block, 'ГЭС')), '10');
        assert.equal(findRow(ui, block, 'ГЭС').children[0].textContent, '10,0');
        assert.equal(findRow(ui, block, 'ГЭС').children[0].title, '10');
        assert.equal(raw(findRow(ui, block, 'ТЭС')), '');
        assert.equal(raw(findRow(ui, block, 'Все ТЭС')), '');
        assert.equal(raw(findRow(ui, block, 'Всего')), '15');
    }
    assert.equal(raw(findRow(ui, 'check', 'Всего')), '-30');
    ui.choose(['2']);
    ui.choose(['1', '2', '3']);
    assert.equal(raw(findRow(ui, 'b0', 'Всего')), '15');
});
