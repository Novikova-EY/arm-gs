const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('app/static/js/common/ui_interaction_logging.js', 'utf8');

class Element {
    constructor({label = '', selectorMatch = false, parentLabel = null} = {}) {
        this.textContent = label;
        this.innerText = label;
        this.id = '';
        this.title = '';
        this.attributes = {};
        this.selectorMatch = selectorMatch;
        this.parentLabel = parentLabel;
    }
    getAttribute(name) { return this.attributes[name] || null; }
    matches() { return this.selectorMatch; }
    closest(selector) {
        if (selector === 'label') return this.parentLabel;
        return this.selectorMatch && selector.includes('button') ? this : null;
    }
}

class HTMLInputElement extends Element {
    constructor({type = 'text', value = '', checked = false, ...properties} = {}) {
        super(properties);
        this.type = type;
        this.value = value;
        this.checked = checked;
        this.name = '';
        this.labels = [];
    }
}

class HTMLSelectElement extends Element {
    constructor(properties = {}) {
        super(properties);
        this.value = properties.value || '';
        this.name = '';
        this.labels = [];
        this.selectedOptions = [{textContent: properties.selected || ''}];
    }
}

class HTMLTextAreaElement extends Element {
    constructor(properties = {}) {
        super(properties);
        this.value = properties.value || '';
        this.name = '';
        this.labels = [];
    }
}

class HTMLAnchorElement extends Element {}

function fixture() {
    const handlers = {};
    const beacons = [];
    const document = {
        currentScript: {dataset: {
            logUrl: '/log/ui-event',
            originEndpoint: 'rational_structure_module_bp.territory_inputs',
            pageTitle: 'Исходные данные по территориям',
        }},
        title: 'Исходные данные по территориям',
        addEventListener: (name, handler, capture) => {
            handlers[name] = handler;
            if (name === 'click') handlers.captureClick = capture;
        },
        querySelectorAll: () => [],
    };
    vm.runInNewContext(source, {
        document,
        window: {location: {pathname: '/rational_structure/territory_inputs'}},
        navigator: {sendBeacon: (url, body) => { beacons.push({url, body}); return true; }},
        Blob,
        Element,
        HTMLInputElement,
        HTMLSelectElement,
        HTMLTextAreaElement,
        HTMLAnchorElement,
    });
    return {handlers, beacons};
}

async function recordedEvents(beacons) {
    return Promise.all(beacons.map(async ({url, body}) => ({url, ...JSON.parse(await body.text())})));
}

test('logs changes to controls with their label and selected value', async () => {
    const ui = fixture();
    const control = new HTMLSelectElement({selected: '2026'});
    control.labels = [{textContent: 'Год окончания'}];
    control.value = '2026';

    ui.handlers.change({target: control});

    const [event] = await recordedEvents(ui.beacons);
    assert.equal(event.url, '/log/ui-event');
    assert.equal(event.event_type, 'control_change');
    assert.equal(event.label, 'Год окончания: 2026');
    assert.equal(event.origin_endpoint, 'rational_structure_module_bp.territory_inputs');
    assert.equal(event.origin_path, '/rational_structure/territory_inputs');
});

test('logs button clicks and avoids duplicate generic logs for autosaved cells', async () => {
    const ui = fixture();
    const button = new Element({label: 'Показать пустые строки', selectorMatch: true});
    ui.handlers.click({target: button});

    const cell = new HTMLInputElement({type: 'text', value: '12'});
    cell.matches = selector => selector === '.rs-cell-input, [data-log-ignore]';
    ui.handlers.change({target: cell});

    const events = await recordedEvents(ui.beacons);
    assert.equal(events.length, 1);
    assert.equal(events[0].event_type, 'button_click');
    assert.equal(events[0].label, 'Показать пустые строки');
});

test('logs clicks on tile content inside an opted-in hub', async () => {
    const ui = fixture();
    const tile = new HTMLAnchorElement({label: 'Гидротурбины (Техинспекция)'});
    const span = new Element();
    span.closest = selector => selector.includes('[data-log-tiles] a.home-outline__tile') ? tile : null;

    ui.handlers.click({target: span});

    const [event] = await recordedEvents(ui.beacons);
    assert.equal(ui.beacons.length, 1);
    assert.equal(event.event_type, 'button_click');
    assert.equal(event.label, 'Гидротурбины (Техинспекция)');
});

test('logs module hub tiles and expandable sections even when a widget stops bubbling', async () => {
    const ui = fixture();
    const tile = new HTMLAnchorElement({label: 'Данные по территориям'});
    const summary = new Element({label: 'Источник и особенности расчета'});
    tile.closest = selector => selector.endsWith('summary, a.home-outline__tile') ? tile : null;
    summary.closest = selector => selector.includes(', summary,') ? summary : null;

    assert.equal(ui.handlers.captureClick, true);
    ui.handlers.click({target: tile});
    ui.handlers.click({target: summary});
    assert.deepEqual((await recordedEvents(ui.beacons)).map(event => event.label), [
        'Данные по территориям', 'Источник и особенности расчета',
    ]);
});

test('does not send password values to the interaction log', async () => {
    const ui = fixture();
    const password = new HTMLInputElement({type: 'password', value: 'secret'});

    ui.handlers.change({target: password});

    assert.equal(ui.beacons.length, 0);
});

test('logs checkbox state changes', async () => {
    const ui = fixture();
    const label = new Element({label: 'Технология А'});
    const checkbox = new HTMLInputElement({type: 'checkbox', checked: true, parentLabel: label});

    ui.handlers.change({target: checkbox});

    const [event] = await recordedEvents(ui.beacons);
    assert.equal(event.event_type, 'control_change');
    assert.equal(event.label, 'Технология А: включено');
});
