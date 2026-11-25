const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('app/static/js/rational_structure/technical_characteristics.js', 'utf8');

function flushPromises() {
    return new Promise((resolve) => setImmediate(resolve));
}

function element(properties = {}) {
    const handlers = {};
    return Object.assign({
        dataset: {}, value: '', disabled: false, children: [], style: {},
        classList: { add() {}, remove() {} },
        addEventListener(event, handler) { handlers[event] = handler; },
        append(...children) { this.children.push(...children); },
        setAttribute() {},
        matches(selector) { return selector === "input[name='technical_inspection_code']"; },
        emit(event, target = this) { return handlers[event]?.call(this, { preventDefault() {}, target }); },
    }, properties);
}

function fixture({ card = false, importPage = false, fail = false, pgu = false, htmlStatus = null, redirected = false } = {}) {
    const input = card ? element({ value: 'old-001', dataset: {} }) : null;
    if (pgu && input) {
        delete input.dataset.machineId;
        input.dataset.pguMachineId = '161';
    }
    const list = { replaceChildren() {}, append(row) {
        const renderedInput = row.children[0];
        input.value = renderedInput.value;
        input.dataset.original = renderedInput.value;
    } };
    const editor = card ? element({
        dataset: { machineId: pgu ? '' : '7', pguMachineId: pgu ? '161' : '', saveUrl: '/save' },
        querySelectorAll(selector) { return selector === 'input, button' ? [input] : [input]; },
        querySelector() { return list; },
    }) : null;
    if (card) input.emit = (event) => editor.emit(event, input);
    const year = element({ value: '2024' });
    const hiddenYear = element();
    let submitted = false;
    const form = importPage ? element({ action: '/rational_structure/technical_characteristics/import', requestSubmit() { submitted = true; } }) : null;
    const button = element();
    const file = element({ files: ['data.xlsx'], click() {} });
    const calls = [];
    const alerts = [];
    let ready;
    let assignedUrl = null;
    const context = {
        FormData: class { constructor(form) { this.form = form; } },
        document: {
            addEventListener(event, handler) { assert.equal(event, 'DOMContentLoaded'); ready = handler; },
            createElement() { return element(); },
            getElementById(id) {
                return { 'rs-year': year, rsImportForm: form, 'rs-import-year': hiddenYear,
                    'rs-import-button': button, 'rs-file': file }[id] || null;
            },
            querySelector(selector) {
                if (selector === 'input[name="technical_inspection_code"]') return input;
                if (selector === 'meta[name="csrf-token"]') return { content: 'csrf' };
                return null;
            },
            querySelectorAll(selector) { return selector === '.technical-inspection-codes-editor' ? (editor ? [editor] : []) : [{}]; },
        },
        window: {
            alert(message) { alerts.push(message); },
            setTimeout(callback) { callback(); },
            location: { assign(url) { assignedUrl = url; } },
        },
        fetch: async (url, options) => {
            if (importPage) {
                calls.push({ url, options });
                return url.endsWith('/import') ? {
                    ok: true, status: 202, redirected: false,
                    headers: { get: () => 'application/json' },
                    json: async () => ({ job_id: 'job-1' }),
                } : {
                    ok: true, status: 200, redirected: false,
                    headers: { get: () => 'application/json' },
                    json: async () => ({ status: 'completed', redirect_url: '/technical_characteristics?year=2023' }),
                };
            }
            const body = JSON.parse(options.body);
            calls.push({ url, options, body });
            return {
                ok: !fail && (htmlStatus === null || htmlStatus < 400),
                status: htmlStatus ?? (fail ? 400 : 200), redirected,
                headers: { get: () => htmlStatus === null ? 'application/json' : 'text/html' },
                json: async () => {
                    assert.equal(htmlStatus, null, 'HTML must not be parsed as JSON');
                    return fail ? { ok: false, error: 'Ошибка' } :
                        { ok: true, equipment_codes: body.equipment_codes };
                },
            };
        },
    };
    vm.runInNewContext(source, context);
    // Bootstrap is loaded after the content block, before DOMContentLoaded.
    context.bootstrap = { Tooltip: function () {} };
    ready();
    return { input, editor, year, hiddenYear, form, button, file, calls, alerts,
        submitted: () => submitted, assignedUrl: () => assignedUrl };
}

test('machine card sends previous code and updates it after a successful save', async () => {
    const ui = fixture({ card: true });
    assert.equal(ui.input.dataset.original, 'old-001');
    ui.input.value = 'new-002';
    await ui.input.emit('change');
    await flushPromises();
    assert.equal(ui.calls.length, 1);
    assert.deepEqual(ui.calls[0].body, {
        machine_id: '7', pgu_machine_id: null, equipment_codes: ['new-002'],
    });
    assert.equal(ui.calls[0].options.headers['X-CSRFToken'], 'csrf');
    assert.equal(ui.input.dataset.original, 'new-002');
    assert.equal(ui.input.disabled, false);
    await ui.input.emit('change');
    await flushPromises();
    assert.equal(ui.calls.length, 1);
});

test('machine card restores the saved code after a failed request', async () => {
    const ui = fixture({ card: true, fail: true });
    ui.input.value = 'bad-code';
    await ui.input.emit('change');
    await flushPromises();
    assert.equal(ui.input.value, 'old-001');
    assert.equal(ui.input.dataset.original, 'old-001');
    assert.equal(ui.input.disabled, false);
    assert.deepEqual(ui.alerts, ['Ошибка']);
});

test('PGU card sends the component ID as provided by the HTML dataset', async () => {
    const ui = fixture({ card: true, pgu: true });
    ui.input.value = 'new-002';
    await ui.input.emit('change');
    await flushPromises();
    assert.deepEqual(ui.calls[0].body, {
        machine_id: null, pgu_machine_id: '161', equipment_codes: ['new-002'],
    });
    assert.equal(ui.input.value, 'new-002');
    assert.equal(ui.input.disabled, false);
    assert.deepEqual(ui.alerts, []);
});

for (const status of [403, 404, 500, 502]) {
    test(`machine card reports HTTP ${status} without parsing HTML as JSON`, async () => {
        const ui = fixture({ card: true, htmlStatus: status });
        ui.input.value = 'new-002';
        await ui.input.emit('change');
        await flushPromises();
        assert.equal(ui.input.value, 'old-001');
        assert.equal(ui.input.dataset.original, 'old-001');
        assert.equal(ui.input.disabled, false);
        assert.equal(ui.alerts.length, 1);
        assert.match(ui.alerts[0], new RegExp(`HTTP ${status}`));
    });
}

for (const options of [{ htmlStatus: 200, redirected: true }, { htmlStatus: 401 }]) {
    test(`machine card reports an expired session (${JSON.stringify(options)})`, async () => {
        const ui = fixture({ card: true, ...options });
        ui.input.value = 'new-002';
        await ui.input.emit('change');
        await flushPromises();
        assert.equal(ui.input.value, 'old-001');
        assert.equal(ui.input.disabled, false);
        assert.deepEqual(ui.alerts, ['Сессия истекла. Обновите страницу и войдите снова.']);
    });
}

test('import keeps the year only as a return filter and tracks the background job', async () => {
    const ui = fixture({ importPage: true });
    assert.equal(ui.hiddenYear.value, '2024');
    ui.year.value = '2023';
    ui.year.emit('change');
    assert.equal(ui.hiddenYear.value, '2023');
    ui.file.emit('change');
    assert.equal(ui.submitted(), true);
    await ui.form.emit('submit');
    assert.equal(ui.button.disabled, true);
    assert.equal(ui.calls.length, 2);
    assert.equal(ui.calls[0].options.headers['X-Requested-With'], 'XMLHttpRequest');
    assert.equal(ui.assignedUrl(), '/technical_characteristics?year=2023');
});
