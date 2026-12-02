"""The row-picker modal must cover sticky summary controls and headers."""
import base64

from test_pd_coeff_numeric_cells_browser import ROOT, numeric_browser


def test_rows_modal_backdrop_covers_sticky_summary_blocks(numeric_browser):
    driver = numeric_browser
    css = "\n".join((ROOT / path).read_text(encoding="utf-8") for path in (
        "app/static/css/bootstrap.min.css",
        "app/static/css/style.css",
        "app/static/css/power_demand_summary_page.css",
    ))
    bootstrap = (ROOT / "app/static/js/bootstrap.bundle.min.js").read_text(encoding="utf-8")
    html = f'''<!doctype html><meta charset="utf-8"><style>{css}</style>
        <div class="page-table-scroll">
            <div class="pd-ec-summary-sticky-stack" id="sticky-toolbar">Toolbar</div>
            <div class="pd-coeff-summary-scroll-wrap">
                <table class="pd-coeff-year-seg-table">
                    <thead><tr><th>Period</th></tr>
                    <tr><th class="summary-parameter-col" id="sticky-parameter-header">Parameter</th></tr></thead>
                </table>
            </div>
        </div>
        <div class="modal fade pd-summary-rows-modal" id="rows-modal" tabindex="-1">
            <div class="modal-dialog"><div class="modal-content">Rows for display</div></div>
        </div>
        <script>{bootstrap}</script>
        <script>bootstrap.Modal.getOrCreateInstance(document.getElementById('rows-modal')).show();</script>'''
    driver.set_window_size(1280, 1200)
    driver.get("data:text/html;base64," + base64.b64encode(html.encode("utf-8")).decode("ascii"))

    result = driver.execute_script('''
        const modal=document.getElementById('rows-modal');
        const backdrop=document.querySelector('.modal-backdrop');
        const stack=document.getElementById('sticky-toolbar');
        const header=document.getElementById('sticky-parameter-header');
        return {modal:parseInt(getComputedStyle(modal).zIndex,10),
            backdrop:parseInt(getComputedStyle(backdrop).zIndex,10),
            stack:parseInt(getComputedStyle(stack).zIndex,10),
            header:parseInt(getComputedStyle(header).zIndex,10)};
    ''')
    assert result["modal"] > result["backdrop"] > max(result["stack"], result["header"])
