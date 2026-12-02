/* Period selection is a draft until the user explicitly applies a snapshot. */
(function () {
    "use strict";
    const sources = [
        ["gs5", "СиПР (5 лет)"], ["gs10", "ГС (10 лет)"],
        ["gs10trim", "ГС (10 лет без min и max)"], ["sample", "Выбранный период"],
        ["manual", "Ручной ввод"],
    ];
    const states = new Set();
    const rows = new WeakMap();
    let table;
    let api;
    let resetModal;
    let resetModalInstance;
    let resetModalState = null;
    let resetModalSaving = false;
    let resetModalSaved = false;
    let navigationModal;
    let navigationModalInstance;
    let pendingNavigation = null;
    let navigationAfterClose = null;
    let navigationSaving = false;

    function numberText(value) {
        return value == null ? "" : String(value).replace(/\s/g, "").replace(",", ".");
    }

    function snapshot(input) {
        return {
            input, value: input.value, title: input.getAttribute("title"),
            database: input.getAttribute("data-db-coefficient") || "",
            origin: JSON.parse(input.getAttribute("data-coeff-origin") || "null"),
        };
    }

    function restore(cell) {
        cell.input.value = cell.value;
        if (cell.title == null) cell.input.removeAttribute("title");
        else cell.input.setAttribute("title", cell.title);
        const td = cell.input.closest("td");
        if (cell.title == null) td.removeAttribute("title");
        else td.setAttribute("title", cell.title);
    }

    function restoreDraftCell(state, cell) {
        const year = cell.input.getAttribute("data-slice");
        const individual = state.individual.has(year);
        syncProtectedIndicator(cell, individual);
        if (!individual) {
            restore(cell);
            return;
        }
        const raw = state.individual.get(year);
        const number = numberText(raw) === "" ? null : Number(numberText(raw));
        if (number == null || Number.isFinite(number)) setValue(cell, number);
        else {
            cell.input.value = raw;
            cell.input.removeAttribute("title");
            cell.input.closest("td").removeAttribute("title");
        }
    }

    function protectedCell(cell) {
        return cell.database !== "" && (!cell.origin || cell.origin.source === "individual" ||
            Number(numberText(cell.origin.value)) !== Number(numberText(cell.database)));
    }

    function syncProtectedIndicator(cell, individual, ignoreProtected) {
        const td = cell.input.closest("td");
        const show = individual || (!ignoreProtected && protectedCell(cell));
        let badge = td.querySelector(".pd-coeff-manual-badge");
        if (show && !badge) {
            badge = document.createElement("span");
            badge.className = "pd-coeff-manual-badge";
            badge.textContent = "Р";
            badge.title = "Ручной коэффициент – не изменится при автовыборе источника";
            badge.setAttribute("aria-label", badge.title);
            td.appendChild(badge);
        } else if (!show && badge) {
            badge.remove();
        }
    }

    function setValue(cell, value) {
        cell.input.value = value == null ? "" : api.format(value);
        const td = cell.input.closest("td");
        if (value == null) {
            cell.input.removeAttribute("title");
            td.removeAttribute("title");
        } else {
            cell.input.setAttribute("title", String(value).replace(".", ","));
            td.setAttribute("title", String(value).replace(".", ","));
        }
    }

    function hasManualCoefficients(state) {
        return state.individual.size > 0 || state.cells.some(cell => protectedCell(cell));
    }

    function syncButtons(state) {
        const coefficient = api.sourceNumber(state.mwRow, state.select.value);
        const available = state.cells.length > 0 && coefficient != null && Number.isFinite(coefficient);
        state.apply.disabled = state.busy || (!state.dirty && !available);
        state.cancel.disabled = state.busy || (!state.dirty && state.select.value === state.savedSource && !hasManualCoefficients(state));
        if (state.replaceIndividual) {
            state.cancel.title = "Отменить сброс ручных коэффициентов";
            state.cancel.setAttribute("aria-label", "Отменить сброс ручных коэффициентов");
        } else if (hasManualCoefficients(state)) {
            state.cancel.title = "Сбросить ручные коэффициенты по выбранному источнику";
            state.cancel.setAttribute("aria-label", "Сбросить ручные коэффициенты по выбранному источнику");
        } else {
            state.cancel.title = "Отменить изменения";
            state.cancel.setAttribute("aria-label", "Отменить изменения коэффициентов");
        }
    }

    function setStatus(state, message, error) {
        state.status.textContent = message;
        state.panel.title = message;
        state.select.setAttribute("aria-invalid", error ? "true" : "false");
        syncButtons(state);
    }

    function savedStatus(state) {
        const origins = state.cells.map(cell => cell.origin).filter(Boolean);
        const common = origins.find(origin => origin.source !== "individual");
        if (common) {
            const name = sources.find(item => item[0] === common.source);
            return "Подстановка: " + (name ? name[1] : common.source) + " = " + common.value.replace(".", ",");
        }
        return state.cells.some(cell => cell.database !== "") ? "Сохранено по годам" : "Не применен";
    }

    function preview(state) {
        const source = state.select.value;
        if (!source) return;
        const coefficient = api.sourceNumber(state.mwRow, source);
        if (coefficient == null || !Number.isFinite(coefficient)) {
            state.candidate = null;
            state.cells.forEach(cell => restoreDraftCell(state, cell));
            state.dirty = state.individual.size > 0;
            setStatus(state, "У источника нет значения. Выберите другой источник.", true);
            api.refresh();
            return;
        }
        state.candidate = {source, value: coefficient};
        for (const cell of state.cells) {
            const year = cell.input.getAttribute("data-slice");
            if ((!state.replaceIndividual && protectedCell(cell)) || state.individual.has(year)) {
                restoreDraftCell(state, cell);
                continue;
            }
            setValue(cell, coefficient);
            if (state.replaceIndividual) syncProtectedIndicator(cell, false, true);
        }
        state.dirty = true;
        setStatus(state, "Предварительный расчет, не сохранен");
        api.refresh();
    }

    function cancel(state) {
        state.cells.forEach(restore);
        state.candidate = null;
        state.individual.clear();
        state.replaceIndividual = false;
        state.cells.forEach(cell => syncProtectedIndicator(cell, false));
        state.manualAwaitingValue = false;
        state.dirty = false;
        state.select.value = state.savedSource;
        setStatus(state, savedStatus(state));
        api.refresh();
    }

    function ensureResetModal() {
        if (resetModal) return;
        resetModal = document.createElement("div");
        resetModal.id = "pdCoeffManualResetModal";
        resetModal.className = "modal fade pd-coeff-manual-reset-modal";
        resetModal.tabIndex = -1;
        resetModal.setAttribute("aria-hidden", "true");
        resetModal.setAttribute("aria-labelledby", "pdCoeffManualResetTitle");
        resetModal.setAttribute("aria-describedby", "pdCoeffManualResetDescription");
        resetModal.innerHTML = '<div class="modal-dialog modal-dialog-centered"><div class="modal-content">' +
            '<div class="modal-header"><h2 id="pdCoeffManualResetTitle" class="modal-title fs-5">Сохранить изменения?</h2>' +
            '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Закрыть"></button></div>' +
            '<div class="modal-body"><p id="pdCoeffManualResetDescription" class="pd-coeff-reset-description mb-0"></p>' +
            '<div class="pd-coeff-reset-feedback alert alert-danger mt-3 mb-0" role="alert" hidden></div></div>' +
            '<div class="modal-footer"><button type="button" class="btn btn-secondary pd-coeff-reset-cancel" data-bs-dismiss="modal">Отмена</button>' +
            '<button type="button" class="btn btn-success pd-coeff-reset-save">Сохранить</button></div></div></div>';
        document.body.appendChild(resetModal);
        resetModalInstance = window.bootstrap.Modal.getOrCreateInstance(resetModal);
        resetModal.addEventListener("hidden.bs.modal", () => {
            const state = resetModalState;
            resetModalState = null;
            if (state && !resetModalSaved) cancel(state);
            resetModalSaved = false;
        });
        resetModal.addEventListener("hide.bs.modal", event => {
            if (resetModalSaving && !resetModalSaved) event.preventDefault();
        });
        resetModal.querySelector(".pd-coeff-reset-save").addEventListener("click", saveResetModal);
    }

    function openResetModal(state) {
        ensureResetModal();
        resetModalState = state;
        resetModalSaved = false;
        const source = state.select.value || state.savedSource;
        const coefficient = api.sourceNumber(state.mwRow, source);
        const sourceName = sources.find(item => item[0] === source);
        resetModal.querySelector(".pd-coeff-reset-description").textContent =
            "Ручные значения будут заменены значениями источника «" + (sourceName ? sourceName[1] : source) + "».";
        const feedback = resetModal.querySelector(".pd-coeff-reset-feedback");
        feedback.textContent = "";
        feedback.hidden = true;
        resetModal.querySelector(".pd-coeff-reset-save").disabled = coefficient == null || !Number.isFinite(coefficient);
        resetModalInstance.show();
    }

    async function saveResetModal() {
        const state = resetModalState;
        if (!state || resetModalSaving) return;
        const source = state.select.value || state.savedSource;
        const coefficient = api.sourceNumber(state.mwRow, source);
        const saveButton = resetModal.querySelector(".pd-coeff-reset-save");
        const feedback = resetModal.querySelector(".pd-coeff-reset-feedback");
        if (coefficient == null || !Number.isFinite(coefficient)) {
            feedback.textContent = "У выбранного источника нет значения для сброса ручных коэффициентов.";
            feedback.hidden = false;
            return;
        }
        resetModalSaving = true;
        saveButton.disabled = true;
        state.individual.clear();
        state.manualAwaitingValue = false;
        state.replaceIndividual = true;
        preview(state);
        try {
            const saved = await apply(state, {showAlert: false});
            if (saved) {
                resetModalSaved = true;
                resetModalInstance.hide();
            } else {
                feedback.textContent = state.status.textContent || "Не удалось сохранить коэффициенты. Повторите попытку.";
                feedback.hidden = false;
                saveButton.disabled = false;
            }
        } finally {
            resetModalSaving = false;
        }
    }

    async function apply(state, options) {
        options = options || {};
        if (state.busy || !state.cells.length) return false;
        if (!state.dirty) preview(state);
        if (!state.dirty) return false;
        const first = state.cells[0].input;
        const entries = state.cells.filter(cell => state.candidate ||
            state.individual.has(cell.input.getAttribute("data-slice"))).map(cell => {
            const year = cell.input.getAttribute("data-slice");
            const individual = state.individual.has(year);
            return {
                year: Number(year), initial: cell.database, individual,
                value: individual ? (cell.input.getAttribute("title") || cell.input.value) : state.candidate.value,
            };
        });
        const payload = api.payload(first, first.value);
        Object.assign(payload, {
            period: state.period, base_year: Number(table.getAttribute("data-coeff-base-year")),
            source: state.candidate ? state.candidate.source : "individual",
            coefficient: state.candidate ? state.candidate.value : null,
            replace_individual: state.replaceIndividual, years: entries,
        });
        state.busy = true;
        state.cells.forEach(cell => { cell.input.disabled = true; });
        state.select.disabled = true;
        setStatus(state, "Сохранение...");
        try {
            const response = await api.save(table.getAttribute("data-apply-coefficients-url"), payload);
            const byYear = new Map(response.values.map(item => [String(item.year), item]));
            state.cells = state.cells.map(cell => {
                const result = byYear.get(cell.input.getAttribute("data-slice"));
                if (!result) {
                    restore(cell);
                    return cell;
                }
                const value = result.value === "" ? null : Number(result.value);
                setValue(cell, value);
                cell.input.setAttribute("data-initial", cell.input.value);
                cell.input.setAttribute("data-db-coefficient", result.value);
                cell.input.setAttribute("data-coeff-origin", JSON.stringify({
                    source: result.source, period: state.period, base_year: payload.base_year, value: result.value,
                }));
                const updated = snapshot(cell.input);
                syncProtectedIndicator(updated, false);
                return updated;
            });
            state.savedSource = state.select.value;
            state.candidate = null;
            state.individual.clear();
            state.replaceIndividual = false;
            state.manualAwaitingValue = false;
            state.dirty = false;
            setStatus(state, "Сохранено" + (response.skipped_years.length ? "; индивидуальные коэффициенты сохранены" : ""));
            api.refresh();
            return true;
        } catch (error) {
            const message = (error && error.message) || "Не удалось сохранить. Повторите сохранение.";
            setStatus(state, message, true);
            if (options.showAlert !== false) window.alert(message);
            return false;
        } finally {
            state.busy = false;
            state.cells.forEach(cell => { cell.input.disabled = false; });
            state.select.disabled = false;
            syncButtons(state);
        }
    }

    function buildPanel(kRow, mwRow, period, inputs) {
        const panel = document.createElement("div");
        panel.className = "pd-coeff-period-panel";
        panel.setAttribute("data-coeff-period", period);
        const periodLabel = period === "medium" ? "среднесрочного периода" : "долгосрочного периода";
        const select = document.createElement("select");
        select.className = "form-select form-select-sm pd-coeff-period-source";
        select.setAttribute("aria-label", "Источник коэффициента " + periodLabel);
        sources.forEach(([value, name]) => {
            const option = document.createElement("option");
            option.value = value;
            option.textContent = name;
            select.appendChild(option);
        });
        select.value = period === "long" ? "gs10" : "gs5";
        panel.appendChild(select);
        const actions = document.createElement("div");
        actions.className = "pd-coeff-period-actions";
        const applyButton = document.createElement("button");
        applyButton.type = "button";
        applyButton.className = "btn btn-sm btn-outline-success pd-coeff-period-apply";
        applyButton.textContent = "✓";
        applyButton.setAttribute("aria-label", "Сохранить коэффициенты " + periodLabel);
        applyButton.title = "Сохранить для всех плановых лет периода, не заменяя индивидуальные коэффициенты";
        const cancelButton = document.createElement("button");
        cancelButton.type = "button";
        cancelButton.className = "btn btn-sm btn-outline-danger pd-coeff-period-cancel";
        cancelButton.textContent = "×";
        cancelButton.setAttribute("aria-label", "Отменить изменения коэффициентов " + periodLabel);
        cancelButton.title = "Отменить изменения";
        actions.appendChild(applyButton);
        actions.appendChild(cancelButton);
        panel.appendChild(actions);
        const status = document.createElement("span");
        status.className = "pd-coeff-period-status visually-hidden";
        status.setAttribute("role", "status");
        panel.appendChild(status);
        const state = {kRow, mwRow, period, panel, cells: inputs.map(snapshot), select,
            apply: applyButton, cancel: cancelButton, status, individual: new Map(),
            candidate: null, dirty: false, busy: false, manualAwaitingValue: false, replaceIndividual: false,
            savedSource: period === "long" ? "gs10" : "gs5"};
        state.cells.forEach(cell => syncProtectedIndicator(cell, false));
        const saved = state.cells.map(cell => cell.origin).find(origin => origin && origin.source !== "individual");
        if (saved) state.savedSource = select.value = saved.source;
        if (!inputs.length) {
            select.disabled = true;
            setStatus(state, "Загрузите годы этого периода");
        } else {
            setStatus(state, savedStatus(state));
        }
        select.addEventListener("change", () => {
            if (!select.value) {
                state.manualAwaitingValue = false;
                cancel(state);
            } else {
                state.manualAwaitingValue = select.value === "manual" &&
                    api.sourceNumber(state.mwRow, "manual") == null;
                preview(state);
            }
        });
        applyButton.addEventListener("click", () => apply(state));
        cancelButton.addEventListener("click", () => {
            if (hasManualCoefficients(state)) openResetModal(state);
            else cancel(state);
        });
        inputs.forEach(input => {
            input.addEventListener("input", event => {
                if (event.pdSummaryCoefficientRefresh) return;
                const year = input.getAttribute("data-slice");
                state.individual.set(year, input.value);
                syncProtectedIndicator(snapshot(input), true);
                state.dirty = true;
                setStatus(state, "Предварительный расчет, не сохранен");
                const toggle = document.getElementById("pdCoeffMixinColsToggle");
                if (toggle && table.classList.contains("pd-coeff-hide-mixin-columns")) toggle.click();
            });
        });
        const manualInput = kRow.querySelector("input.pd-coeff-manual-input");
        if (manualInput) {
            manualInput.addEventListener("input", () => {
                if (select.value !== "manual" || !state.manualAwaitingValue) return;
                if (api.sourceNumber(state.mwRow, "manual") != null) state.manualAwaitingValue = false;
                preview(state);
            });
        }
        states.add(state);
        return panel;
    }

    function init(root, calculationApi) {
        table = root;
        api = calculationApi;
        for (const state of states) if (!table.contains(state.kRow)) states.delete(state);
        table.querySelectorAll('tr.summary-row-coeff-k[data-parameter-key^="combined_on_"]').forEach(kRow => {
            if (rows.has(kRow)) return;
            const inputs = Array.from(kRow.querySelectorAll("input.pd-coeff-medium-k-input"));
            if (!table.hasAttribute("data-apply-coefficients-url")) return;
            const mwRow = api.mwRow(kRow);
            for (const period of ["medium", "long"]) {
                const sourceCell = kRow.querySelector('td.summary-coeff-source-cell[data-coeff-source-period="' + period + '"]');
                sourceCell.replaceChildren(buildPanel(kRow, mwRow, period, inputs.filter(input =>
                    input.closest("td").getAttribute("data-coeff-year-segment") === period)));
            }
            rows.set(kRow, true);
        });
        for (const state of states) {
            sources.forEach(([value, name]) => {
                const option = Array.from(state.select.options).find(item => item.value === value);
                const number = api.sourceNumber(state.mwRow, value);
                option.title = name + ": " + (number == null ? "нет данных" : api.format(number));
            });
            syncButtons(state);
        }
    }

    function hasDrafts() {
        return Array.from(states).some(state => state.dirty || state.busy);
    }

    async function saveDrafts() {
        for (const state of states) {
            if (!state.dirty) continue;
            if (!(await apply(state, {showAlert: false}))) return false;
        }
        return !hasDrafts();
    }

    function discardDrafts() {
        if (Array.from(states).some(state => state.busy)) return false;
        for (const state of states) if (state.dirty) cancel(state);
        return true;
    }

    function ensureNavigationModal() {
        if (navigationModal) return;
        navigationModal = document.createElement("div");
        navigationModal.id = "pdCoeffUnsavedChangesModal";
        navigationModal.className = "modal fade pd-coeff-unsaved-changes-modal";
        navigationModal.tabIndex = -1;
        navigationModal.setAttribute("aria-hidden", "true");
        navigationModal.setAttribute("aria-labelledby", "pdCoeffUnsavedChangesTitle");
        navigationModal.setAttribute("aria-describedby", "pdCoeffUnsavedChangesDescription");
        navigationModal.innerHTML = '<div class="modal-dialog modal-dialog-centered"><div class="modal-content">' +
            '<div class="modal-header"><h2 id="pdCoeffUnsavedChangesTitle" class="modal-title fs-5">Несохраненные изменения</h2></div>' +
            '<div class="modal-body"><p id="pdCoeffUnsavedChangesDescription" class="mb-0">Сохранить изменения коэффициентов перед переходом?</p>' +
            '<div class="pd-coeff-unsaved-feedback alert alert-danger mt-3 mb-0" role="alert" hidden></div></div>' +
            '<div class="modal-footer"><button type="button" class="btn btn-success pd-coeff-unsaved-save">Сохранить</button>' +
            '<button type="button" class="btn btn-outline-danger pd-coeff-unsaved-discard">Не сохранять</button>' +
            '<button type="button" class="btn btn-secondary pd-coeff-unsaved-cancel">Отмена</button></div></div></div>';
        document.body.appendChild(navigationModal);
        navigationModalInstance = window.bootstrap.Modal.getOrCreateInstance(navigationModal);
        const saveButton = navigationModal.querySelector(".pd-coeff-unsaved-save");
        const discardButton = navigationModal.querySelector(".pd-coeff-unsaved-discard");
        const cancelButton = navigationModal.querySelector(".pd-coeff-unsaved-cancel");
        const feedback = navigationModal.querySelector(".pd-coeff-unsaved-feedback");
        navigationModal.addEventListener("hidden.bs.modal", () => {
            const navigate = navigationAfterClose;
            navigationAfterClose = null;
            pendingNavigation = null;
            if (navigate) navigate();
        });
        cancelButton.addEventListener("click", () => {
            pendingNavigation = null;
            navigationAfterClose = null;
            navigationModalInstance.hide();
        });
        saveButton.addEventListener("click", async () => {
            if (navigationSaving) return;
            navigationSaving = true;
            saveButton.disabled = true;
            discardButton.disabled = true;
            cancelButton.disabled = true;
            feedback.hidden = true;
            try {
                if (!(await saveDrafts())) {
                    const failedState = Array.from(states).find(state => state.dirty || state.busy);
                    feedback.textContent = failedState && failedState.status.textContent ||
                        "Не удалось сохранить изменения. Повторите попытку.";
                    feedback.hidden = false;
                    return;
                }
                navigationAfterClose = pendingNavigation;
                pendingNavigation = null;
                navigationModalInstance.hide();
            } finally {
                navigationSaving = false;
                saveButton.disabled = false;
                discardButton.disabled = false;
                cancelButton.disabled = false;
            }
        });
        discardButton.addEventListener("click", () => {
            if (!discardDrafts()) {
                feedback.textContent = "Дождитесь завершения сохранения.";
                feedback.hidden = false;
                return;
            }
            navigationAfterClose = pendingNavigation;
            pendingNavigation = null;
            navigationModalInstance.hide();
        });
    }

    function requestNavigation(navigate) {
        if (!hasDrafts()) {
            navigate();
            return true;
        }
        if (Array.from(states).some(state => state.busy)) return false;
        ensureNavigationModal();
        pendingNavigation = navigate;
        navigationModal.querySelector(".pd-coeff-unsaved-feedback").hidden = true;
        navigationModalInstance.show();
        return false;
    }

    function confirmDiscard() {
        if (!hasDrafts()) return true;
        if (Array.from(states).some(state => state.busy)) return false;
        if (!window.confirm("Подбор коэффициентов не сохранен. Отменить подбор и продолжить?")) return false;
        for (const state of states) if (state.dirty) cancel(state);
        return true;
    }

    window.pdCoeffPeriods = {init, hasDrafts, saveDrafts, discardDrafts, confirmDiscard, requestNavigation};
    document.addEventListener("click", event => {
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
            event.shiftKey || event.altKey) return;
        const link = event.target.closest && event.target.closest("a[href]");
        if (!link || link.target && link.target !== "_self" || link.hasAttribute("download")) return;
        let url;
        try {
            url = new URL(link.href, window.location.href);
        } catch (error) {
            return;
        }
        if (!/^https?:$/.test(url.protocol) || url.href === window.location.href ||
            (url.pathname === window.location.pathname && url.search === window.location.search && url.hash)) return;
        event.preventDefault();
        requestNavigation(() => { window.location.href = url.href; });
    });
    document.addEventListener("submit", event => {
        if (event.defaultPrevented) return;
        const form = event.target;
        if (!hasDrafts() || !(form instanceof HTMLFormElement) || form.target && form.target !== "_self") return;
        event.preventDefault();
        const submitter = event.submitter;
        requestNavigation(() => {
            if (typeof form.requestSubmit === "function") {
                if (submitter) form.requestSubmit(submitter);
                else form.requestSubmit();
            } else {
                HTMLFormElement.prototype.submit.call(form);
            }
        });
    });
    window.addEventListener("keydown", event => {
        const key = String(event.key || "").toLowerCase();
        const reload = key === "f5" || ((event.ctrlKey || event.metaKey) && key === "r");
        if (!reload || !hasDrafts()) return;
        event.preventDefault();
        event.stopPropagation();
        requestNavigation(() => window.location.reload());
    }, true);
    window.addEventListener("beforeunload", event => {
        if (!hasDrafts()) return;
        event.preventDefault();
        event.returnValue = "";
    });
})();
