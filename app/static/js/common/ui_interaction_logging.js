(function () {
    const script = document.currentScript;
    if (!script || !script.dataset.logUrl || !script.dataset.originEndpoint) {
        return;
    }

    const logUrl = script.dataset.logUrl;
    const originEndpoint = script.dataset.originEndpoint;
    const pageTitle = script.dataset.pageTitle || document.title;
    const rationalStructure = /^(rational_structure_module_bp|rational_structure_bp)\./.test(originEndpoint);
    const clickTargets = 'button, input[type="button"], input[type="submit"], input[type="reset"], input[type="image"], [role="button"], [role="tab"], [data-bs-toggle="tab"], [data-bs-toggle="pill"], .nav-link, a.btn, [data-log-tiles] a.home-outline__tile'
        + (rationalStructure ? ', summary, a.home-outline__tile' : '');

    function cleanLabel(value) {
        return String(value || '').replace(/\s+/g, ' ').trim().slice(0, 250);
    }

    function labelFor(element) {
        if (element instanceof HTMLInputElement) {
            return cleanLabel(element.value || element.getAttribute('aria-label') || element.title || element.name);
        }
        return cleanLabel(
            element.getAttribute('aria-label') ||
            element.innerText?.trim() ||
            element.textContent?.trim() ||
            element.title ||
            element.id ||
            (rationalStructure ? 'Кнопка без подписи' : '')
        );
    }

    function controlChangeLabel(element) {
        const label = cleanLabel(
            element.getAttribute('aria-label') ||
            element.labels?.[0]?.textContent ||
            element.closest('label')?.textContent ||
            element.title ||
            element.name ||
            element.id ||
            'Элемент управления'
        );
        if (element instanceof HTMLSelectElement) {
            const selected = element.selectedOptions[0];
            return cleanLabel(`${label}: ${selected?.textContent || element.value || 'пусто'}`);
        }
        if (element instanceof HTMLInputElement && ['checkbox', 'radio'].includes(element.type)) {
            const value = element.type === 'checkbox'
                ? (element.checked ? 'включено' : 'выключено')
                : (element.value || 'выбрано');
            return cleanLabel(`${label}: ${value}`);
        }
        const value = String(element.value || '').trim();
        return cleanLabel(`${label}: ${value || 'значение очищено'}`);
    }

    function sendEvent(eventType, element, eventLabel) {
        const label = cleanLabel(eventLabel || labelFor(element));
        if (!label) {
            return;
        }

        const payload = JSON.stringify({
            event_type: eventType,
            label: label,
            origin_endpoint: originEndpoint,
            page_title: pageTitle,
            origin_path: window.location.pathname
        });
        const body = new Blob([payload], { type: 'application/json' });

        if (navigator.sendBeacon && navigator.sendBeacon(logUrl, body)) {
            return;
        }
        fetch(logUrl, {
            method: 'POST',
            body: body,
            credentials: 'same-origin',
            keepalive: true
        }).catch(function () {});
    }

    function isTabControl(element) {
        if (element.matches('[role="tab"], [data-bs-toggle="tab"], [data-bs-toggle="pill"], .nav-tabs .nav-link, .nav-pills .nav-link')) {
            return true;
        }
        if (element.closest('[role="tablist"], .nav-tabs, .nav-pills, [class*="tabs"]')) {
            return true;
        }
        return element instanceof HTMLAnchorElement && Boolean(element.closest('nav, [role="navigation"]'));
    }

    document.addEventListener('click', function (event) {
        if (!(event.target instanceof Element)) {
            return;
        }
        const element = event.target.closest(clickTargets);
        if (!element || element.getAttribute('data-log-ignore') !== null) {
            return;
        }

        sendEvent('button_click', element);
        if (isTabControl(element) && !element.matches('[data-bs-toggle="tab"], [data-bs-toggle="pill"]')) {
            sendEvent('tab_visit', element);
        }
    }, rationalStructure);

    document.addEventListener('change', function (event) {
        const element = event.target;
        if (!(element instanceof HTMLInputElement || element instanceof HTMLSelectElement
            || element instanceof HTMLTextAreaElement)) {
            return;
        }
        if (element.matches('.rs-cell-input, [data-log-ignore]')) {
            return;
        }
        if (element instanceof HTMLInputElement
            && ['button', 'submit', 'reset', 'image', 'hidden', 'password', 'file'].includes(element.type)) {
            return;
        }
        sendEvent('control_change', element, controlChangeLabel(element));
    });

    document.addEventListener('shown.bs.tab', function (event) {
        if (event.target instanceof Element) {
            sendEvent('tab_visit', event.target);
        }
    });

    document.querySelectorAll(
        '[role="tab"][aria-selected="true"], .nav-tabs .nav-link.active, .nav-pills .nav-link.active, [class*="tabs"] a.btn-primary, [role="navigation"] a.btn-primary'
    ).forEach(function (element) {
        sendEvent('tab_visit', element);
    });
})();
