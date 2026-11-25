document.addEventListener("DOMContentLoaded", function () {
    "use strict";

    const yearSelect = document.getElementById("rs-year");
    const importForm = document.getElementById("rsImportForm");

    async function readSaveResponse(response) {
        if (response.redirected || response.status === 401) {
            throw new Error("Сессия истекла. Обновите страницу и войдите снова.");
        }
        if (!(response.headers.get("Content-Type") || "").includes("application/json")) {
            throw new Error(`Не удалось сохранить данные: сервер вернул HTTP ${response.status} вместо JSON. Обновите страницу и повторите попытку.`);
        }
        return response.json();
    }

    if (importForm) {
        const importYear = document.getElementById("rs-import-year");
        const importButton = document.getElementById("rs-import-button");
        const fileInput = document.getElementById("rs-file");

        function syncImportYear() {
            if (!importYear || !yearSelect) return;
            importYear.value = yearSelect.value;
        }

        syncImportYear();
        importButton.addEventListener("click", function () {
            fileInput.click();
        });
        fileInput.addEventListener("change", function () {
            if (fileInput.files.length > 0) {
                importForm.requestSubmit();
            }
        });
        if (yearSelect) yearSelect.addEventListener("change", syncImportYear);
        importForm.addEventListener("submit", async function (event) {
            event.preventDefault();
            syncImportYear();
            importButton.disabled = true;
            importButton.innerHTML = '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span> Импорт принят. Обрабатываем файл...';
            try {
                const response = await fetch(importForm.action, {
                    method: "POST",
                    credentials: "same-origin",
                    headers: { "X-Requested-With": "XMLHttpRequest" },
                    body: new FormData(importForm),
                });
                if (response.redirected) {
                    window.location.assign(response.url);
                    return;
                }
                if (!response.ok || !(response.headers.get("Content-Type") || "").includes("application/json")) {
                    throw new Error(`Не удалось запустить импорт: HTTP ${response.status}. Обновите страницу и повторите попытку.`);
                }
                const { job_id: jobId } = await response.json();
                if (!jobId) throw new Error("Сервер не подтвердил запуск импорта.");

                while (true) {
                    await new Promise((resolve) => window.setTimeout(resolve, 1200));
                    let statusResponse;
                    try {
                        statusResponse = await fetch(`${importForm.action}/${encodeURIComponent(jobId)}`, {
                            credentials: "same-origin",
                            headers: { "X-Requested-With": "XMLHttpRequest" },
                        });
                    } catch {
                        importButton.innerHTML = '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span> Импорт выполняется. Проверяем состояние...';
                        continue;
                    }
                    if (statusResponse.redirected) {
                        window.location.assign(statusResponse.url);
                        return;
                    }
                    if (!statusResponse.ok || !(statusResponse.headers.get("Content-Type") || "").includes("application/json")) {
                        throw new Error(`Не удалось получить состояние импорта: HTTP ${statusResponse.status}.`);
                    }
                    const status = await statusResponse.json();
                    if (status.status === "completed") {
                        window.location.assign(status.redirect_url);
                        return;
                    }
                }
            } catch (error) {
                importButton.disabled = false;
                importButton.textContent = "Импорт из Excel";
                window.alert(error.message || "Не удалось загрузить данные.");
            }
        });
    }

    // Инициализация тултипов для кнопок информации о сопоставлении
    const tooltipTriggerList = document.querySelectorAll('[data-bs-toggle="tooltip"]');
    tooltipTriggerList.forEach(function (tooltipTriggerEl) {
        new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // Автосохранение ID агрегата (как на ee_transfers)
    const table = document.querySelector(".rs-technical-table");
    if (table) {
        table.addEventListener("keydown", function (event) {
            const input = event.target.closest("input.machine-id-input");
            if (!input) return;
            if (event.key === "Enter") {
                event.preventDefault();
                input.blur();
            } else if (event.key === "Escape") {
                input.value = input.dataset.original || "";
                input.blur();
            }
        });

        table.addEventListener("change", async function (event) {
            const input = event.target.closest("input.machine-id-input");
            if (!input || input.value === input.dataset.original) return;
            const cell = input.closest("td");
            if (!cell) return;

            input.disabled = true;
            cell.classList.remove("is-save-success", "is-save-error");
            try {
                const response = await fetch(input.dataset.saveUrl, {
                    method: "PATCH",
                    credentials: "same-origin",
                    headers: {
                        "Content-Type": "application/json",
                        "X-Requested-With": "XMLHttpRequest",
                        "X-CSRFToken": document.querySelector('meta[name="csrf-token"]')?.content || "",
                    },
                    body: JSON.stringify({
                        turbine_id: input.dataset.turbineId,
                        machine_id: input.value || null,
                        station_id: input.dataset.stationId || null,
                    }),
                });
                const result = await readSaveResponse(response);
                if (!response.ok || result.ok === false) {
                    throw new Error(result.error || "Ошибка сохранения ID агрегата");
                }
                const displayId = result.machine_id
                    ? (result.pgu_machine_id ? result.machine_id + "/" + result.pgu_machine_id : String(result.machine_id))
                    : "";
                input.value = displayId;
                input.dataset.original = displayId;
                cell.classList.add("is-save-success");
                // Обновляем статус сопоставления если нужно
                if (result.match_status) {
                    const row = input.closest("tr");
                    if (row) {
                        row.dataset.matchStatus = result.match_status;
                        row.className = row.className.replace(/rs-match-\w+/, "rs-match-" + result.match_status);
                        row.className = row.className.replace(/table-(warning|info|danger|success)/, "");
                        if (result.match_status === "partial") row.classList.add("table-warning");
                        else if (result.match_status === "ambiguous") row.classList.add("table-info");
                        else if (result.match_status === "unmatched") row.classList.add("table-danger");
                        else if (result.match_status === "matched") row.classList.add("table-success");
                    }
                }
            } catch (error) {
                input.value = input.dataset.original || "";
                cell.classList.add("is-save-error");
                window.alert(error.message || "Ошибка сохранения ID агрегата");
            } finally {
                input.disabled = false;
            }
        });
    }

    // Автосохранение кода Техинспекции в карточке агрегата
    const tiCodeEditors = document.querySelectorAll(".technical-inspection-codes-editor");

    function getEditorCodes(editor) {
        return [...editor.querySelectorAll("input[name='technical_inspection_code']")]
            .map((input) => input.value.trim())
            .filter((code, index, values) => code && values.indexOf(code) === index);
    }

    function createCodeRow(code = "") {
        const row = document.createElement("div");
        row.className = "input-group technical-inspection-code-row";
        row.style.flex = "1 1 13rem";
        row.style.minWidth = "0";
        const input = document.createElement("input");
        input.type = "text";
        input.name = "technical_inspection_code";
        input.value = code;
        input.maxLength = 100;
        input.autocomplete = "off";
        input.className = "form-control";
        input.dataset.original = code;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "btn btn-outline-danger";
        remove.dataset.removeTiCode = "";
        remove.setAttribute("aria-label", "Удалить код");
        remove.title = "Удалить код";
        remove.textContent = "×";
        row.append(input, remove);
        return row;
    }

    function renderEditorCodes(editor, codes) {
        const list = editor.querySelector(".technical-inspection-code-list");
        list.replaceChildren();
        for (const code of (codes.length ? codes : [""])) {
            list.append(createCodeRow(code));
        }
        editor.dataset.original = JSON.stringify(codes);
    }

    async function saveEditorCodes(editor) {
        if (editor.dataset.saving === "true") return;
        const requestedCodes = getEditorCodes(editor);
        const originalCodes = JSON.parse(editor.dataset.original || "[]");
        if (JSON.stringify(requestedCodes) === JSON.stringify(originalCodes)) return;

        editor.dataset.saving = "true";
        editor.classList.remove("is-save-success", "is-save-error");
        editor.querySelectorAll("input, button").forEach((control) => { control.disabled = true; });
        try {
            const response = await fetch(editor.dataset.saveUrl, {
                method: "PATCH",
                credentials: "same-origin",
                headers: {
                    "Content-Type": "application/json",
                    "X-Requested-With": "XMLHttpRequest",
                    "X-CSRFToken": document.querySelector('meta[name="csrf-token"]')?.content || "",
                },
                body: JSON.stringify({
                    machine_id: editor.dataset.machineId || null,
                    pgu_machine_id: editor.dataset.pguMachineId || null,
                    equipment_codes: requestedCodes,
                }),
            });
            const result = await readSaveResponse(response);
            if (!response.ok || result.ok === false) {
                throw new Error(result.error || "\u041e\u0448\u0438\u0431\u043a\u0430 \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u0438\u044f \u043a\u043e\u0434\u043e\u0432 \u0422\u0435\u0445\u0438\u043d\u0441\u043f\u0435\u043a\u0446\u0438\u0438");
            }
            renderEditorCodes(editor, result.equipment_codes || requestedCodes);
            editor.classList.add("is-save-success");
        } catch (error) {
            renderEditorCodes(editor, originalCodes);
            editor.classList.add("is-save-error");
            window.alert(error.message || "\u041e\u0448\u0438\u0431\u043a\u0430 \u0441\u043e\u0445\u0440\u0430\u043d\u0435\u043d\u0438\u044f \u043a\u043e\u0434\u043e\u0432 \u0422\u0435\u0445\u0438\u043d\u0441\u043f\u0435\u043a\u0446\u0438\u0438");
        } finally {
            editor.dataset.saving = "false";
            editor.querySelectorAll("input, button").forEach((control) => { control.disabled = false; });
        }
    }

    tiCodeEditors.forEach((editor) => {
        editor.querySelectorAll("input[name='technical_inspection_code']").forEach((input) => {
            input.dataset.original = input.value;
        });
        editor.dataset.original = JSON.stringify(getEditorCodes(editor));

        editor.addEventListener("keydown", (event) => {
            const input = event.target.closest("input[name='technical_inspection_code']");
            if (!input) return;
            if (event.key === "Enter") {
                event.preventDefault();
                input.blur();
            } else if (event.key === "Escape") {
                input.value = input.dataset.original || "";
                input.blur();
            }
        });

        editor.addEventListener("change", (event) => {
            if (event.target.matches("input[name='technical_inspection_code']")) {
                saveEditorCodes(editor);
            }
        });

        editor.addEventListener("click", (event) => {
            if (event.target.closest("[data-add-ti-code]")) {
                const list = editor.querySelector(".technical-inspection-code-list");
                const row = createCodeRow();
                const input = row.querySelector("input");
                list.append(row);
                input.focus();
                return;
            }
            if (event.target.closest("[data-remove-ti-code]")) {
                if (editor.dataset.saving === "true") return;
                event.target.closest(".technical-inspection-code-row").remove();
                if (!editor.querySelector(".technical-inspection-code-row")) {
                    editor.querySelector(".technical-inspection-code-list").append(createCodeRow());
                }
                saveEditorCodes(editor);
            }
        });
    });
});
