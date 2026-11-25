(function () {
    "use strict";

    const script = document.currentScript;
    const sharedLogger = document.querySelector('script[src*="ui_interaction_logging.js"]');
    const calculationSelect = document.getElementById("calculation-select");
    const parametersToggle = document.getElementById("calculation-parameters-toggle");
    const parametersTables = document.getElementById("calculation-parameters-tables");
    const energyZonesToggle = document.getElementById("calculation-energy-zones-toggle");
    const energyZoneTables = document.getElementById("calculation-energy-zone-tables");

    [[parametersToggle, parametersTables], [energyZonesToggle, energyZoneTables]].forEach(function (control) {
        const button = control[0];
        const tables = control[1];
        if (!button || !tables) {
            return;
        }
        button.addEventListener("click", function () {
            const expanded = button.getAttribute("aria-expanded") !== "true";
            button.setAttribute("aria-expanded", String(expanded));
            button.setAttribute("aria-pressed", String(expanded));
            button.classList.toggle("active", expanded);
            tables.hidden = !expanded;
        });
    });

    if (!script || !sharedLogger || !sharedLogger.dataset.logUrl || !script.dataset.originEndpoint || !calculationSelect) {
        return;
    }

    calculationSelect.addEventListener("change", function () {
        const option = calculationSelect.selectedOptions[0];
        const selection = option ? option.textContent.trim() : calculationSelect.value;
        const payload = JSON.stringify({
            event_type: "control_change",
            label: "Выбран расчет: " + selection,
            origin_endpoint: script.dataset.originEndpoint,
            page_title: script.dataset.pageTitle || document.title,
            origin_path: window.location.pathname
        });
        const body = new Blob([payload], { type: "application/json" });
        if (navigator.sendBeacon) {
            navigator.sendBeacon(sharedLogger.dataset.logUrl, body);
        } else {
            fetch(sharedLogger.dataset.logUrl, {
                method: "POST",
                body: body,
                credentials: "same-origin",
                keepalive: true
            }).catch(function () {});
        }
    });
})();
