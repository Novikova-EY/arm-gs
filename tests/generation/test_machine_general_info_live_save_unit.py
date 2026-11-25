from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "app" / "templates" / "generation" / "stations" / "machine_details.html"
LIVE_SAVE = ROOT / "app" / "static" / "js" / "generation" / "machine_general_info_live_save.js"
SERVICES = ROOT / "app" / "generation" / "services" / "machine_services" / "machine_services.py"


def test_general_information_section_loads_live_save_for_existing_machines() -> None:
    template = TEMPLATE.read_text(encoding="utf-8")
    script = LIVE_SAVE.read_text(encoding="utf-8")

    assert 'id="machine-details-form"' in template
    assert 'id="machine-general-info"' in template
    assert "js/generation/machine_general_info_live_save.js" in template
    assert 'input[name="main_id_machine"]' in script
    assert "Number(machineId.value) <= 0" in script


def test_live_save_limits_requests_to_main_form_and_marks_results() -> None:
    script = LIVE_SAVE.read_text(encoding="utf-8")

    assert 'body.set("save_general_info", "1")' in script
    assert 'name.startsWith("main_")' in script
    assert '"is-save-success"' in script
    assert '"is-save-error"' in script
    assert 'result.version !== undefined' in script


def test_machine_post_returns_json_status_and_saved_years_for_live_save() -> None:
    services = SERVICES.read_text(encoding="utf-8")

    assert 'normalized.get("save_general_info") == "1"' in services
    assert 'key.startswith("main_")' in services
    assert "general_info_response(False" in services
    assert '"date_exploitation_expected"' in services
    assert 'return general_info_response(True, machine=machine)' in services
