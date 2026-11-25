const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('electrical intensity charts initialize only when observed near viewport', () => {
    const source = fs.readFileSync('app/static/js/electrical_intensity_charts.js', 'utf8');
    const hosts = [{ dataset: {} }, { dataset: {} }, { dataset: {} }];
    const observed = [];
    const timers = [];
    class LazyObserver {
        constructor(callback) { this.callback = callback; }
        observe(host) { observed.push(host); }
        unobserve() {}
    }
    const document = {
        readyState: 'complete',
        querySelectorAll(selector) {
            if (selector === '.lt-ei-scatter-chart-host') return hosts;
            return [];
        },
        getElementById: () => null
    };
    const window = {
        IntersectionObserver: LazyObserver,
        addEventListener() {}
    };
    vm.runInNewContext(source, {
        document,
        window,
        Chart: function Chart() {},
        IntersectionObserver: LazyObserver,
        setTimeout(callback, delay) { timers.push({ callback, delay }); }
    });

    assert.deepEqual(observed, hosts);
    assert.deepEqual(timers, []);
});
