(function () {
    "use strict";

    const form = document.getElementById("machine-details-form");
    const section = document.getElementById("machine-general-info");
    const machineId = form && form.querySelector('input[name="main_id_machine"]');
    if (!form || !section || !machineId || Number(machineId.value) <= 0) return;

    const selector = [
        'input[name^="main_"]:not([type="hidden"])',
        'select[name^="main_"]',
        'textarea[name^="main_"]'
    ].join(", ");
    const fields = Array.from(section.querySelectorAll(selector)).filter(function (field) {
        return !field.disabled && !field.readOnly;
    });
    const documentEditor = section.querySelector("#change_document_editor");
    const documentField = section.querySelector('input[name="main_change_document"]');
    if (documentEditor && documentField) fields.push(documentEditor);

    const pending = new Set();
    const timers = new WeakMap();
    let saving = false;

    function valueOf(field) {
        if (field === documentEditor) return documentField.value;
        return field.type === "checkbox" ? String(field.checked) : field.value;
    }

    function mark(field, state, message) {
        const selection = field.matches("select.machine-details-searchable-select")
            ? field.nextElementSibling && field.nextElementSibling.querySelector(".select2-selection")
            : null;
        [field, selection].filter(Boolean).forEach(function (element) {
            element.classList.remove("is-saving", "is-save-success", "is-save-error");
            if (state) element.classList.add(state);
            if (message) {
                element.title = message;
                element.setAttribute("aria-invalid", "true");
            } else {
                element.removeAttribute("title");
                element.removeAttribute("aria-invalid");
            }
        });
    }

    fields.forEach(function (field) {
        field.dataset.savedValue = valueOf(field);
    });

    function formDataForSection() {
        const body = new FormData(form);
        Array.from(new Set(body.keys())).forEach(function (name) {
            if (!name.startsWith("main_") && name !== "csrf_token" && name !== "version") {
                body.delete(name);
            }
        });
        body.set("save_general_info", "1");
        return body;
    }

    async function drainQueue() {
        if (saving) return;
        saving = true;
        try {
            while (pending.size) {
                const batch = Array.from(pending);
                pending.clear();
                const submittedValues = new Map(fields.map(function (field) {
                    return [field, valueOf(field)];
                }));
                const fieldsInRequest = new Set(batch);
                fields.forEach(function (field) {
                    if (submittedValues.get(field) !== field.dataset.savedValue) {
                        fieldsInRequest.add(field);
                    }
                });
                fieldsInRequest.forEach(function (field) { mark(field, "is-saving"); });

                try {
                    const csrfToken = document.querySelector('meta[name="csrf-token"]');
                    const response = await fetch(form.action, {
                        method: "POST",
                        credentials: "same-origin",
                        headers: {
                            "X-Requested-With": "XMLHttpRequest",
                            "X-CSRFToken": csrfToken ? csrfToken.content : ""
                        },
                        body: formDataForSection()
                    });
                    const result = await response.json().catch(function () { return null; });
                    if (!response.ok || !result || !result.ok) {
                        throw new Error(result && result.error || "Не удалось сохранить данные.");
                    }

                    const version = form.querySelector('input[name="version"]');
                    if (version && result.version !== undefined) version.value = result.version;

                    const serverValues = result.values || {};
                    const rejected = new Set();
                    fields.forEach(function (field) {
                        const sentValue = submittedValues.get(field);
                        const unchangedSinceRequest = valueOf(field) === sentValue;
                        const hasServerValue = field.name && Object.prototype.hasOwnProperty.call(
                            serverValues,
                            field.name
                        );
                        const serverValue = hasServerValue ? serverValues[field.name] : undefined;
                        if (hasServerValue && unchangedSinceRequest) {
                            const actualValue = field.type === "checkbox"
                                ? String(Boolean(serverValue))
                                : serverValue === null ? "" : String(serverValue);
                            if (actualValue !== sentValue) rejected.add(field);
                            if (field.type === "checkbox") {
                                field.checked = Boolean(serverValue);
                            } else {
                                field.value = actualValue;
                            }
                        }
                        field.dataset.savedValue = unchangedSinceRequest ? valueOf(field) : sentValue;
                        if (valueOf(field) !== field.dataset.savedValue) pending.add(field);
                    });

                    fieldsInRequest.forEach(function (field) {
                        if (rejected.has(field)) {
                            mark(field, "is-save-error", "Значение не сохранено в указанном виде.");
                        } else if (valueOf(field) === field.dataset.savedValue) {
                            mark(field, "is-save-success");
                        } else {
                            pending.add(field);
                            mark(field, "is-saving");
                        }
                    });
                } catch (error) {
                    fieldsInRequest.forEach(function (field) {
                        mark(field, "is-save-error", error.message || "Не удалось сохранить данные.");
                    });
                }
            }
        } finally {
            saving = false;
            if (pending.size) drainQueue();
        }
    }

    function saveField(field, immediate) {
        const oldTimer = timers.get(field);
        if (oldTimer) window.clearTimeout(oldTimer);
        if (valueOf(field) === field.dataset.savedValue) {
            if (!immediate) mark(field, "");
            return;
        }
        mark(field, "");

        function enqueue() {
            pending.add(field);
            mark(field, "is-saving");
            drainQueue();
        }

        if (immediate) {
            enqueue();
        } else {
            timers.set(field, window.setTimeout(enqueue, 600));
        }
    }

    section.addEventListener("input", function (event) {
        if (fields.includes(event.target)) saveField(event.target, false);
    });
    section.addEventListener("change", function (event) {
        if (fields.includes(event.target)) saveField(event.target, true);
    });
    section.addEventListener("focusout", function (event) {
        if (fields.includes(event.target)) saveField(event.target, true);
    });
})();
