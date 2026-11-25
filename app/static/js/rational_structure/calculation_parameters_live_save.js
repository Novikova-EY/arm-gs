(function () {
    "use strict";

    const form = document.getElementById("optimization-parameters-form");
    if (!form) return;

    const selector = ".rs-optimization-input[data-parameter-key], .rs-optimization-input[data-save-table]";
    const csrfInput = form.querySelector('input[name="csrf_token"]');
    const status = document.getElementById("optimization-save-status");
    const saves = new WeakMap();
    const timers = new WeakMap();

    function mark(field, state, message) {
        field.classList.remove("is-saving", "is-save-success", "is-save-error");
        if (state) field.classList.add(state);
        const fieldStatus = field.closest(".modal")?.querySelector("[aria-live='polite']") || status;
        if (message) {
            field.setAttribute("aria-invalid", "true");
            field.title = message;
            if (fieldStatus) fieldStatus.textContent = message;
        } else {
            field.removeAttribute("aria-invalid");
            field.removeAttribute("title");
        }
    }

    async function saveField(field) {
        if (field.readOnly || field.disabled) return;
        if (saves.has(field)) return saves.get(field);

        const task = (async function () {
            while (field.value !== field.dataset.savedValue) {
                const sentValue = field.value;
                if ((!field.value && field.dataset.allowEmpty !== "true") || !field.checkValidity()) {
                    mark(field, "is-save-error", "Введите корректное значение.");
                    return;
                }

                mark(field, "is-saving");
                try {
                    const response = await fetch(form.dataset.saveUrl, {
                        method: "POST",
                        credentials: "same-origin",
                        headers: {
                            "Content-Type": "application/json",
                            "X-CSRFToken": csrfInput ? csrfInput.value : "",
                            "X-Requested-With": "XMLHttpRequest"
                        },
                        body: JSON.stringify(savePayload(field, sentValue))
                    });
                    const result = await response.json().catch(function () { return null; });
                    if (!response.ok || !result || !result.ok) {
                        if (field.value !== sentValue) continue;
                        mark(field, "is-save-error", result && result.error || "Не удалось сохранить значение.");
                        return;
                    }

                    const savedValue = String(result.value);
                    applyUpdates(field, result.updates);
                    field.dataset.savedValue = savedValue;
                    if (field.value === sentValue) field.value = savedValue;
                    if (field.value === savedValue) {
                        mark(field, "is-save-success", "Значение сохранено.");
                        const fieldStatus = field.closest(".modal")?.querySelector("[aria-live='polite']") || status;
                        if (fieldStatus) fieldStatus.textContent = "Значение сохранено.";
                        return;
                    }
                } catch (error) {
                    if (field.value !== sentValue) continue;
                    mark(field, "is-save-error", error.message || "Не удалось сохранить значение.");
                    return;
                }
            }
        }()).finally(function () {
            saves.delete(field);
        });

        saves.set(field, task);
        return task;
    }

    function applyUpdates(field, updates) {
        Object.keys(updates || {}).forEach(function (name) {
            const dependent = Array.from(form.querySelectorAll('[data-save-table="technology"]')).find(function (candidate) {
                return candidate.dataset.rowId === field.dataset.rowId && candidate.dataset.field === name;
            });
            if (!dependent) return;
            dependent.value = String(updates[name]);
            dependent.dataset.savedValue = dependent.value;
            mark(dependent, "");
        });
    }

    function savePayload(field, value) {
        const payload = {
            database_version_id: form.dataset.databaseVersionId,
            value: value
        };
        if (field.dataset.parameterKey) {
            payload.parameter_key = field.dataset.parameterKey;
        } else {
            payload.table = field.dataset.saveTable;
            payload.row_id = field.dataset.rowId;
            payload.field = field.dataset.field;
        }
        return payload;
    }

    document.querySelectorAll(selector).forEach(function (field) {
        field.dataset.savedValue = field.value;
    });

    document.addEventListener("input", function (event) {
        const field = event.target;
        if (!field.matches(selector) || field.readOnly || field.disabled) return;
        mark(field, "");
        const oldTimer = timers.get(field);
        if (oldTimer) window.clearTimeout(oldTimer);
        timers.set(field, window.setTimeout(function () { saveField(field); }, 650));
    });

    function saveChangedField(event) {
        const field = event.target;
        if (!field.matches(selector) || field.readOnly || field.disabled) return;
        const timer = timers.get(field);
        if (timer) window.clearTimeout(timer);
        saveField(field);
    }

    document.addEventListener("change", saveChangedField);
    document.addEventListener("focusout", saveChangedField);
    document.addEventListener("keydown", function (event) {
        if (event.key !== "Enter" || !event.target.matches(selector)) return;
        event.preventDefault();
        saveChangedField(event);
    });
})();
