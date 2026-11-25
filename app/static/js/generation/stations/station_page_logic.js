// station_combined.js

document.addEventListener("DOMContentLoaded", () => {
    // === 0. Загрузка initialState (для collapse с фильтрами)
    const jsonEl = document.getElementById("initial-state-json");
    if (jsonEl) {
        try {
            window.initialState = JSON.parse(jsonEl.textContent);
        } catch (e) {
            window.initialState = { hasActiveFilters: false };
        }
    } else {
        window.initialState = { hasActiveFilters: false };
    }

    // === 1. Collapse-фильтры и импорт/экспорт с lazy-скриптами
    function setupCollapseToggle(collapseId, buttonId, scriptUrl, flagVar = "scriptLoaded", forceOpen = false) {
        const collapseEl = document.getElementById(collapseId);
        const buttonEl = document.getElementById(buttonId);
        if (!collapseEl || !buttonEl) return;

        function highlight() {
            buttonEl.classList.remove("btn-outline-secondary");
            buttonEl.classList.add("btn-primary", "text-white");
        }

        function reset() {
            buttonEl.classList.remove("btn-primary", "text-white");
            buttonEl.classList.add("btn-outline-secondary");
        }

        function lazyLoadScript() {
            if (window[flagVar]) return;
            window[flagVar] = true;
            const script = document.createElement("script");
            script.src = scriptUrl;
            script.onload = () => {
                // Только для фильтров
                if (collapseId === "filtersCollapse" && typeof initializeStationFilters === "function") {
                    initializeStationFilters();
                }
            };
            document.head.appendChild(script);
        }

        const collapse = new bootstrap.Collapse(collapseEl, { toggle: false });

        if (collapseEl.classList.contains("show") || forceOpen) {
            collapse.show();
            highlight();
            lazyLoadScript();
        }

        collapseEl.addEventListener("show.bs.collapse", () => {
            highlight();
            lazyLoadScript();
        });

        collapseEl.addEventListener("hide.bs.collapse", reset);
    }

    // === 2. Обработка фильтров в dropdown
    function setupDropdownCheckboxFilters() {
        // Только эти чекбоксы в шапке перезагружают страницу сразу при изменении.
        // Годовые фильтры (Ввод/Модерн./…) применяются только по кнопке «Ок» – их имя здесь не указываем.
        const instantApplyCheckboxFilters = [
            'station_type_filter',
            'tes_type_filter',
            'ved_type_filter',
            'tes_machine_type_filter',
            'fuel_type_filter',
            'relabing_outcome_filter',
            'pgu_tes_machine_type_filter',
        ];

        document.querySelectorAll('.dropdown-menu').forEach(menu => {
            menu.addEventListener('change', e => {
                if (e.target.matches('input[type="checkbox"]')) {
                    const filterName = e.target.name;
                    if (!instantApplyCheckboxFilters.includes(filterName)) {
                        return;
                    }
                    const params = new URLSearchParams(window.location.search);
                    params.delete(filterName);
                    document.querySelectorAll(`input[name="${filterName}"]:checked`).forEach(cb => {
                        params.append(filterName, cb.value);
                    });
                    window.location.href = window.location.pathname + "?" + params.toString();
                }
            });
        });
    }
    
    // === 2.1. Обработка фильтров с подтверждением (ОК/Сбросить) для дат
    function setupDateFilterDropdowns() {
        const dateFilters = ['date_commission_filter', 'date_exploitation_filter', 'date_decompressing_expected_filter', 'date_modernization_expected_filter', 'date_modernization_no_power_expected_filter'];
        
        // Сохраняем исходное состояние чекбоксов при открытии dropdown
        document.querySelectorAll('.date-filter-dropdown').forEach(menu => {
            const filterName = menu.getAttribute('data-filter-name');
            if (!dateFilters.includes(filterName)) return;
            
            let originalState = {};
            
            // Находим кнопку, которая открывает dropdown
            const dropdownButton = menu.previousElementSibling;
            if (!dropdownButton) return;
            
            // Сохраняем состояние при показе dropdown (используем событие Bootstrap)
            dropdownButton.addEventListener('shown.bs.dropdown', () => {
                // Сохраняем текущее состояние всех чекбоксов
                menu.querySelectorAll(`input[name="${filterName}"]`).forEach(cb => {
                    originalState[cb.value] = cb.checked;
                });
            });
            
            // Обработчик кнопки ОК
            const okButton = menu.querySelector('.date-filter-ok');
            if (okButton) {
                okButton.addEventListener('click', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    
                    const params = new URLSearchParams(window.location.search);
                    params.delete(filterName);
                    
                    // Добавляем только выбранные чекбоксы
                    menu.querySelectorAll(`input[name="${filterName}"]:checked`).forEach(cb => {
                        params.append(filterName, cb.value);
                    });
                    
                    params.set('page', '1'); // Сбрасываем на первую страницу
                    
                    // Закрываем dropdown
                    const dropdownInstance = bootstrap.Dropdown.getInstance(dropdownButton);
                    if (dropdownInstance) {
                        dropdownInstance.hide();
                    }
                    
                    // Применяем фильтр
                    window.location.href = window.location.pathname + "?" + params.toString();
                });
            }
            
            // Обработчик кнопки Сбросить - восстанавливаем исходное состояние
            const cancelButton = menu.querySelector('.date-filter-cancel');
            if (cancelButton) {
                cancelButton.addEventListener('click', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    
                    // Восстанавливаем исходное состояние чекбоксов
                    menu.querySelectorAll(`input[name="${filterName}"]`).forEach(cb => {
                        cb.checked = originalState[cb.value] || false;
                    });
                    
                    // Закрываем dropdown
                    const dropdownInstance = bootstrap.Dropdown.getInstance(dropdownButton);
                    if (dropdownInstance) {
                        dropdownInstance.hide();
                    }
                });
            }
            
            // Обработчик "Все" - сбрасывает все галочки и применяет фильтр
            const clearItem = menu.querySelector('.clear-filter-item');
            if (clearItem) {
                clearItem.addEventListener('click', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    
                    // Снимаем все галочки
                    menu.querySelectorAll(`input[name="${filterName}"]`).forEach(cb => {
                        cb.checked = false;
                    });
                    
                    const params = new URLSearchParams(window.location.search);
                    params.delete(filterName);
                    params.set('page', '1');
                    
                    // Закрываем dropdown
                    const dropdownInstance = bootstrap.Dropdown.getInstance(dropdownButton);
                    if (dropdownInstance) {
                        dropdownInstance.hide();
                    }
                    
                    // Применяем фильтр (пустой, т.е. сбрасываем)
                    window.location.href = window.location.pathname + "?" + params.toString();
                });
            }
        });
    }
    
    // Скрипт для отображения строк с располагаемой мощность и ограничениями мощности
    (function setupPowerRowsVanilla() {
        if (window.machineRowsSetupDone) return;
        window.machineRowsSetupDone = true;

        // Сохраним исходный rowspan у ячеек агрегатов – только один раз
        document.querySelectorAll('.rowspan-td').forEach(td => {
            if (td.dataset.originalRowspan == null) {
                td.dataset.originalRowspan = td.getAttribute('rowspan') || '';
            }
        });

        // Сохраняем базовое количество агрегатов на станцию – только один раз
        document.querySelectorAll('.station-rowspan-td').forEach(td => {
            const dataTotalMachines = td.getAttribute('data-total-machines');
            const dataTotalPgu = td.getAttribute('data-total-pgu-count');

            if (td.dataset.totalMachines == null) {
                if (dataTotalMachines != null) {
                    td.dataset.totalMachines = String(parseInt(dataTotalMachines, 10) || 0);
                } else {
                    const originalRowspan = parseInt(td.getAttribute('rowspan') || '0', 10);
                    const totalMachines = (originalRowspan - 1) / 3;
                    td.dataset.totalMachines = String(totalMachines || 0);
                }
            }
            if (td.dataset.totalPguCount == null && dataTotalPgu != null) {
                td.dataset.totalPguCount = String(parseInt(dataTotalPgu, 10) || 0);
            }
        });

        function showEl(el) {
            if (!el) return;
            const tag = (el.tagName || '').toUpperCase();
            // Для табличных элементов важно явно выставлять display,
            // иначе некоторые браузеры могут не восстановить корректную геометрию таблицы.
            if (tag === 'TR') el.style.display = 'table-row';
            else if (tag === 'TD' || tag === 'TH') el.style.display = 'table-cell';
            else el.style.display = '';
        }

        function hideEl(el) {
            if (!el) return;
            el.style.display = 'none';
        }

        const showEls = (nodes) => nodes.forEach(showEl);
        const hideEls = (nodes) => nodes.forEach(hideEl);

        // Функция обновления строк
        function updateRows() {
            const showPOgr = !!document.getElementById('toggleP_Ogr')?.checked;
            const showPRasp = !!document.getElementById('toggleP_Rasp')?.checked;
            const hideAggregates = !!document.getElementById('hide_aggregates_switch')?.checked;

            const machineOgrRows = Array.from(document.querySelectorAll('.p-ogr-row.machine-ogr-row'));
            const machineRaspRows = Array.from(document.querySelectorAll('.p-rasp-row.machine-rasp-row'));
            const aggregatedOgrRows = Array.from(document.querySelectorAll('.p-ogr-row:not(.station-ogr-row):not(.machine-ogr-row)'));
            const aggregatedRaspRows = Array.from(document.querySelectorAll('.p-rasp-row:not(.station-rasp-row):not(.machine-rasp-row)'));

            // Машинные строки: зависят от showPOgr/showPRasp и hideAggregates
            if (showPOgr && !hideAggregates) showEls(machineOgrRows); else hideEls(machineOgrRows);
            if (showPRasp && !hideAggregates) showEls(machineRaspRows); else hideEls(machineRaspRows);

            // Агрегированные строки (не машинные): зависят только от переключателей
            if (showPOgr) showEls(aggregatedOgrRows); else hideEls(aggregatedOgrRows);
            if (showPRasp) showEls(aggregatedRaspRows); else hideEls(aggregatedRaspRows);

            // Итоговые строки по электростанции подчиняются соответствующим переключателям
            document.querySelectorAll('.station-ogr-row').forEach(row => { showPOgr ? showEl(row) : hideEl(row); });
            document.querySelectorAll('.station-rasp-row').forEach(row => { showPRasp ? showEl(row) : hideEl(row); });

            // Количество отображаемых строк на агрегат (1..3)
            const aggregatorRows = 1 + (showPOgr ? 1 : 0) + (showPRasp ? 1 : 0);

            // Обновляем rowspan для ячеек "Всего по электростанции"
            document.querySelectorAll('.total-row-cell').forEach(td => td.setAttribute('rowspan', String(aggregatorRows)));

            // Меняем rowspan для ячеек агрегатов: baseRows + extras
            document.querySelectorAll('.rowspan-td').forEach(td => {
                const baseRowsAttr = td.getAttribute('data-machine-base-rowspan');
                const baseRows = parseInt(baseRowsAttr || '', 10);
                if (Number.isFinite(baseRows) && baseRows > 0) {
                    const extras = td.getAttribute('data-rowspan-no-power-extras') === 'true'
                        ? 0
                        : aggregatorRows - 1;
                    td.setAttribute('rowspan', String(baseRows + extras));
                } else {
                    td.setAttribute('rowspan', String(aggregatorRows));
                }
            });

            // Ячейку с субъектом РФ больше не объединяем вниз (rowspan убран в шаблоне)

            // Синхронизация высоты ячеек "гр." и "Топливо (по СО ЕЭС)"
            const rowMultiplier = aggregatorRows; // 1..3
            document.querySelectorAll('.fuel-cell').forEach(cell => {
                const baseRows = parseInt(cell.getAttribute('data-base-rowspan') || '1', 10) || 1;
                const extraRowMachineCount = parseInt(
                    cell.getAttribute('data-extra-row-machine-count') || '',
                    10,
                );
                const groupCount = parseInt(cell.getAttribute('data-group-machine-count') || '', 10);
                const fuelCount = parseInt(cell.getAttribute('data-fuel-machine-count') || '', 10);
                const machinesCount = Number.isFinite(extraRowMachineCount)
                    ? extraRowMachineCount
                    : Number.isFinite(groupCount) ? groupCount
                    : Number.isFinite(fuelCount) ? fuelCount
                    : 1;
                const extras = cell.getAttribute('data-rowspan-no-power-extras') === 'true'
                    ? 0
                    : rowMultiplier - 1;
                const newRowspan = baseRows + machinesCount * extras;
                cell.setAttribute('rowspan', String(newRowspan));
                showEl(cell);
            });
        }

        // Экспортируем функцию для других обработчиков
        window.applyPowerRowsUpdate = updateRows;
        window.updateRows = updateRows; // совместимость

        updateRows();

        const togglePOgr = document.getElementById('toggleP_Ogr');
        const togglePRasp = document.getElementById('toggleP_Rasp');
        togglePOgr?.addEventListener('change', updateRows);
        togglePRasp?.addEventListener('change', updateRows);
    })();

    // === 3. Обработка отображения p_ogr / p_rasp
    function setupMachinePowerRows() {
        const togglePOgr = document.getElementById("toggleP_Ogr");
        const togglePRasp = document.getElementById("toggleP_Rasp");
        const labelPOgr = document.querySelector('label[for="toggleP_Ogr"]');
        const labelPRasp = document.querySelector('label[for="toggleP_Rasp"]');

        function syncToggleStyles() {
            if (labelPRasp && togglePRasp) {
                labelPRasp.classList.toggle('btn-primary', togglePRasp.checked);
                labelPRasp.classList.toggle('btn-outline-primary', !togglePRasp.checked);
            }
            if (labelPOgr && togglePOgr) {
                // Сохраняем существующий стиль: активная = заливка, неактивная = outline
                labelPOgr.classList.toggle('btn-primary', togglePOgr.checked);
                labelPOgr.classList.toggle('btn-outline-primary', !togglePOgr.checked);
            }
        }

        // При изменении – только единая функция обновления, без дублирования логики
        togglePOgr?.addEventListener('change', () => {
            window.applyPowerRowsUpdate?.();
            window.applyHideAggregatesUpdate?.();
            syncToggleStyles();
        });

        togglePRasp?.addEventListener('change', () => {
            window.applyPowerRowsUpdate?.();
            window.applyHideAggregatesUpdate?.();
            syncToggleStyles();
        });

        // Первичная синхронизация
        window.applyPowerRowsUpdate?.();
        syncToggleStyles();
    }

    // === 4. Переключатель отображения сумм и выбор количества станций
    function setupPerPageToggle() {
        const showTotalsCheckbox = document.getElementById("show_totals_switch");
        const fuelCheckCheckbox = document.getElementById("fuel_check_switch");
        const umGt100Checkbox = document.getElementById("um_gt_100_switch");
        const perPageSelect = document.getElementById("per_page_select");

        // Обработчик переключателя отображения сумм
        if (showTotalsCheckbox) {
            showTotalsCheckbox.addEventListener("change", () => {
                const params = new URLSearchParams(window.location.search);
                if (showTotalsCheckbox.checked) {
                    params.set("show_totals", "1");
                } else {
                    params.delete("show_totals");
                }
                params.set("page", 1); // Сбрасываем на первую страницу
                window.location.href = window.location.pathname + "?" + params.toString();
            });
        }

        // Обработчик фильтра «Станции > 100 МВт»
        if (umGt100Checkbox) {
            umGt100Checkbox.addEventListener("change", () => {
                const params = new URLSearchParams(window.location.search);
                if (umGt100Checkbox.checked) {
                    params.set("um_gt_100", "1");
                } else {
                    params.delete("um_gt_100");
                }
                params.set("page", 1); // Сбрасываем на первую страницу
                window.location.href = window.location.pathname + "?" + params.toString();
            });
        }

        // Обработчик проверки топлива (качество заполнения поля "Топливо (по СО ЕЭС)")
        if (fuelCheckCheckbox) {
            fuelCheckCheckbox.addEventListener("change", () => {
                const params = new URLSearchParams(window.location.search);
                if (fuelCheckCheckbox.checked) {
                    params.set("fuel_check", "1");
                } else {
                    params.delete("fuel_check");
                }
                params.set("page", 1); // Сбрасываем на первую страницу
                window.location.href = window.location.pathname + "?" + params.toString();
            });
        }

        // Обработчик для выпадающего списка количества станций
        if (perPageSelect) {
            perPageSelect.addEventListener("change", () => {
                const params = new URLSearchParams(window.location.search);
                params.set("per_page", perPageSelect.value);
                params.set("page", 1); // Сбрасываем на первую страницу
                window.location.href = window.location.pathname + "?" + params.toString();
            });
        }
    }

    // === 5. Переключатель скрытия агрегатов
    function setupHideAggregatesToggle() {
        const hideAggregatesCheckbox = document.getElementById("hide_aggregates_switch");
        const hideAggregatesLabel = document.querySelector('label[for="hide_aggregates_switch"]');

        if (!hideAggregatesCheckbox || !hideAggregatesLabel) return;

        // Функция для переключения видимости агрегатов
        function toggleAggregates() {
            const isHidden = hideAggregatesCheckbox.checked;
            const showPOgr = document.getElementById('toggleP_Ogr')?.checked || false;
            const showPRasp = document.getElementById('toggleP_Rasp')?.checked || false;
            
            // Скрываем/показываем строки с агрегатами
            document.querySelectorAll('.machine-row').forEach(row => {
                if (isHidden) {
                    row.style.display = 'none';
                } else {
                    // TR
                    row.style.display = 'table-row';
                }
            });

            // Также скрываем/показываем строки p-ogr и p-rasp для агрегатов
            // Учитываем состояние соответствующих чекбоксов
            document.querySelectorAll('.machine-ogr-row').forEach(row => {
                if (isHidden) {
                    row.style.display = 'none';
                } else {
                    row.style.display = showPOgr ? 'table-row' : 'none';
                }
            });
            
            document.querySelectorAll('.machine-rasp-row').forEach(row => {
                if (isHidden) {
                    row.style.display = 'none';
                } else {
                    row.style.display = showPRasp ? 'table-row' : 'none';
                }
            });

            // НЕ скрываем первую строку с названием электростанции
            // Она остается всегда видимой

            // Обновляем стиль кнопки и текст
            if (isHidden) {
                hideAggregatesLabel.classList.remove('btn-outline-warning');
                hideAggregatesLabel.classList.add('btn-warning');
                hideAggregatesLabel.textContent = 'Показать агрегаты';
            } else {
                hideAggregatesLabel.classList.remove('btn-warning');
                hideAggregatesLabel.classList.add('btn-outline-warning');
                hideAggregatesLabel.textContent = 'Скрыть агрегаты';
            }
        }

        // Обработчик изменения состояния чекбокса
        hideAggregatesCheckbox.addEventListener('change', toggleAggregates);

        // Инициализация при загрузке страницы
        toggleAggregates();

        // Экспортируем функцию для использования в других обработчиках
        window.applyHideAggregatesUpdate = toggleAggregates;
    }

    // === 6. Изменение округления
    function setupRoundingDigits() {
        const select = document.getElementById("rounding_digits");
        if (!select) return;

        select.addEventListener("change", () => {
            const url = new URL(window.location.href);
            url.searchParams.set("rounding_digits", select.value);
            url.searchParams.set("page", 1);
            window.location.href = url.toString();
        });
    }

    // === 7. Обработка экспорта без блокировки страницы
    function setupExportFormSync() {
        const exportButton = document.getElementById("exportExcelFull");
        const hideAggregatesCheckbox = document.getElementById("hide_aggregates_switch");
        const showPOgrCheckbox = document.getElementById("toggleP_Ogr");
        const showPRaspCheckbox = document.getElementById("toggleP_Rasp");
        const showTotalsCheckbox = document.getElementById("show_totals_switch");

        if (!exportButton || !hideAggregatesCheckbox) return;

        exportButton.addEventListener("click", function(e) {
            e.preventDefault();
            
            // Визуальная индикация
            const originalText = this.innerHTML;
            this.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status"></span>Экспорт...';
            this.disabled = true;
            
            // Формируем URL с текущими параметрами
            const currentUrl = new URL(window.location.href);
            const params = new URLSearchParams(currentUrl.search);
            
            // Добавляем параметр hide_aggregates
            if (hideAggregatesCheckbox.checked) {
                params.set('hide_aggregates', '1');
            } else {
                params.delete('hide_aggregates');
            }
            
            // Добавляем параметры show_p_ogr и show_p_rasp из чекбоксов
            // Важно: явно передаем "0" или "1", а не удаляем параметр,
            // чтобы избежать использования значений по умолчанию на сервере
            if (showPOgrCheckbox) {
                params.set('show_p_ogr', showPOgrCheckbox.checked ? '1' : '0');
            }
            
            if (showPRaspCheckbox) {
                params.set('show_p_rasp', showPRaspCheckbox.checked ? '1' : '0');
            }
            
            // Добавляем параметр show_totals (показывать суммы по регионам)
            if (showTotalsCheckbox) {
                params.set('show_totals', showTotalsCheckbox.checked ? '1' : '0');
            }
            
            // Формируем URL для асинхронного экспорта с текущими параметрами
            const exportUrl = new URL('/generation/stations/export_station_full', window.location.origin);
            params.set('async_export', '1');
            exportUrl.search = params.toString();

            console.log('[EXPORT] Запуск фонового экспорта станций');
            fetch(exportUrl.toString(), {
                method: 'GET',
                credentials: 'same-origin'
            })
            .then(async response => {
                const payload = await response.json();
                if (!response.ok || !payload.ok) {
                    throw new Error(payload.error || `Ошибка сервера (${response.status})`);
                }
                return payload;
            })
            .then(async payload => {
                let pollDelay = 1500;
                while (true) {
                    await new Promise(resolve => window.setTimeout(resolve, pollDelay));
                    const statusResponse = await fetch(payload.status_url, {
                        method: 'GET',
                        credentials: 'same-origin'
                    });
                    const status = await statusResponse.json();
                    if (!statusResponse.ok || !status.ok) {
                        throw new Error(status.error || `Ошибка проверки экспорта (${statusResponse.status})`);
                    }
                    if (status.status === 'done') {
                        window.location.assign(status.download_url);
                        return;
                    }
                    if (status.status !== 'running') {
                        throw new Error('Неизвестный статус экспорта.');
                    }
                    pollDelay = Math.min(Math.round(pollDelay * 1.5), 10000);
                }
            })
            .catch(error => {
                console.error('[EXPORT] Ошибка при экспорте:', error);
                alert('Не удалось выгрузить Excel: ' + error.message);
            })
            .finally(() => {
                this.innerHTML = originalText;
                this.disabled = false;
            });
        });
    }

    // === 8. Обработка экспорта СиПР без блокировки страницы
    function setupExportSiprSync() {
        const exportSiprButton = document.getElementById("exportExcelSipr");
        const exportSiprForm = document.getElementById("exportSiprForm");
        
        if (!exportSiprButton || !exportSiprForm) return;

        exportSiprButton.addEventListener("click", function(e) {
            e.preventDefault();
            
            // Визуальная индикация
            const originalText = this.innerHTML;
            this.innerHTML = '<span class="spinner-border spinner-border-sm me-2" role="status"></span>Экспорт...';
            this.disabled = true;
            
            const exportUrl = new URL(exportSiprForm.action);
            exportUrl.search = window.location.search;
            exportUrl.searchParams.set('async_export', '1');

            fetch(exportUrl.toString(), {
                method: 'GET',
                credentials: 'same-origin'
            })
            .then(async response => {
                const payload = await response.json();
                if (!response.ok || !payload.ok) {
                    throw new Error(payload.error || `Ошибка сервера (${response.status})`);
                }
                return payload;
            })
            .then(async payload => {
                let pollDelay = 1500;
                while (true) {
                    await new Promise(resolve => window.setTimeout(resolve, pollDelay));
                    const statusResponse = await fetch(payload.status_url, {
                        method: 'GET',
                        credentials: 'same-origin'
                    });
                    const status = await statusResponse.json();
                    if (!statusResponse.ok || !status.ok) {
                        throw new Error(status.error || `Ошибка проверки экспорта (${statusResponse.status})`);
                    }
                    if (status.status === 'done') {
                        window.location.assign(status.download_url);
                        return;
                    }
                    if (status.status !== 'running') {
                        throw new Error('Неизвестный статус экспорта.');
                    }
                    pollDelay = Math.min(Math.round(pollDelay * 1.5), 10000);
                }
            })
            .catch(error => {
                console.error('[EXPORT] Ошибка при экспорте Приложения А:', error);
                alert('Не удалось выгрузить Приложение А: ' + error.message);
            })
            .finally(() => {
                this.innerHTML = originalText;
                this.disabled = false;
            });
        });
    }

    // === Инициализация всех блоков ===
    setupCollapseToggle(
        "filtersCollapse",
        "filtersToggleBtn",
        "/static/js/generation/stations/station_filters_first_row.js",
        "filtersScriptLoaded",
        window.initialState.hasActiveFilters // ← только для фильтров
    );

    setupCollapseToggle(
        "importExportCollapse",
        "importExportToggleBtn",
        "/static/js/generation/stations/station_second_row.js",
        "importExportScriptLoaded",
        false // ← никогда не раскрывать импорт/экспорт автоматически
    );
    setupDropdownCheckboxFilters();
    setupDateFilterDropdowns();

    const vedMismatchToggle = document.getElementById('ved-tes-mismatch-toggle');
    if (vedMismatchToggle) {
        vedMismatchToggle.addEventListener('click', () => {
            const url = new URL(window.location.href);
            const isActive = vedMismatchToggle.getAttribute('aria-pressed') === 'true';
            if (isActive) {
                url.searchParams.delete('ved_tes_mismatch');
            } else {
                url.searchParams.set('ved_tes_mismatch', '1');
            }
            url.searchParams.delete('page');
            vedMismatchToggle.setAttribute('aria-pressed', String(!isActive));
            window.location.assign(`${url.pathname}${url.search}${url.hash}`);
        });
    }
    setupMachinePowerRows();
    setupPerPageToggle();
    setupHideAggregatesToggle();
    setupRoundingDigits();
    setupExportFormSync();
    setupExportSiprSync();

    // Пересечение годовых фильтров (ввод/вывод/модерн) при смене Год начала/конца
    window.updateHiddenFields = function updateHiddenFields() {
        const form = document.getElementById('yearForm');
        if (!form) return;
        const startSel = document.getElementById('start_year');
        const endSel = document.getElementById('end_year');
        if (!startSel || !endSel) return;
        let startY = parseInt(startSel.value, 10);
        let endY = parseInt(endSel.value, 10);
        if (Number.isNaN(startY) || Number.isNaN(endY)) return;
        if (startY > endY) {
            const tmp = startY;
            startY = endY;
            endY = tmp;
        }
        form.querySelectorAll('input[data-year-filter="1"]').forEach((input) => {
            const raw = (input.value || '').trim();
            if (raw === '' || raw === 'null' || raw === 'None') return;
            const y = parseInt(raw, 10);
            if (Number.isNaN(y)) return;
            if (y < startY || y > endY) {
                input.remove();
            }
        });
    };
});