(function () {
    'use strict';

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('[data-excel-export-url]').forEach(function (button) {
            button.addEventListener('click', function () {
                if (typeof window.armGsExportExcel === 'function') {
                    window.armGsExportExcel(button, button.dataset.excelExportUrl);
                }
            });
        });
    });
})();
