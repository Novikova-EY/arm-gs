import json
import re
import time
from io import BytesIO
from pathlib import Path
from threading import Event
from zipfile import ZipFile

from flask import Flask, current_app, g

from app.generation.routes.stations import station_bp
from app.generation.routes.stations import export_stations_routes as routes
from app.generation.services.station_services import station_export_generation
from app.generation.services.station_services import station_export_jobs as jobs


def _wait_for_job(job_id):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        job = jobs.get_station_export_job(job_id)
        if job and job["status"] != "running":
            return job
        time.sleep(0.01)
    raise AssertionError("Фоновый экспорт не завершился за 3 секунды")


def test_station_export_job_writes_file_and_preserves_database_version(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "get_redis_client", lambda: None)
    monkeypatch.setattr(jobs, "_ARTIFACT_DIRECTORY", tmp_path)

    def fake_generate(**_options):
        assert current_app.name == "test-station-export"
        assert g.current_db_version == 17
        return "stations.xlsx", BytesIO(b"xlsx-content")

    monkeypatch.setattr(
        station_export_generation, "generate_station_excel_export", fake_generate
    )
    app = Flask("test-station-export")
    job_id = jobs.start_station_export_job(
        app,
        export_options={},
        owner="test-user",
        database_version_id=17,
    )

    job = _wait_for_job(job_id)

    assert job["status"] == "done"
    assert job["owner"] == "test-user"
    assert job["filename"] == "stations.xlsx"
    artifact = jobs.get_station_export_artifact(job_id)
    assert artifact is not None
    assert artifact.read_bytes() == b"xlsx-content"


def test_station_export_job_prefers_newer_local_state_over_stale_redis(monkeypatch):
    job_id = "d6690e47-4960-4f8d-9a22-cf295285c40b"
    now = time.time()
    stale_redis_job = {
        "status": "running",
        "owner": "test-user",
        "created_at": now - 10,
        "updated_at": now - 10,
    }

    class StaleRedis:
        def get(self, _key):
            return json.dumps(stale_redis_job)

    monkeypatch.setattr(jobs, "get_redis_client", lambda: StaleRedis())
    with jobs._lock:
        jobs._jobs[job_id] = {
            "status": "done",
            "owner": "test-user",
            "filename": "stations.xlsx",
            "created_at": now - 10,
            "updated_at": now,
        }

    job = jobs.get_station_export_job(job_id)

    assert job["status"] == "done"
    assert job["filename"] == "stations.xlsx"


def test_export_routes_start_job_poll_and_download(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "get_redis_client", lambda: None)
    monkeypatch.setattr(jobs, "_ARTIFACT_DIRECTORY", tmp_path)
    monkeypatch.setattr(routes, "extract_filters_from_args", lambda _args: {})
    monkeypatch.setattr(routes, "get_filter_start_year", lambda: 2024)
    monkeypatch.setattr(routes, "get_filter_end_year", lambda: 2025)
    generation_started = Event()
    release_generation = Event()

    def delayed_generate(**_options):
        generation_started.set()
        if not release_generation.wait(timeout=3):
            raise TimeoutError("test did not release the export worker")
        return "stations.xlsx", BytesIO(b"xlsx-content")

    monkeypatch.setattr(
        station_export_generation,
        "generate_station_excel_export",
        delayed_generate,
    )

    app = Flask("test-station-export-routes")
    app.secret_key = "test-secret"
    app.register_blueprint(station_bp, url_prefix="/generation/stations")
    client = app.test_client()
    with client.session_transaction() as browser_session:
        browser_session["username"] = "test-user"

    response = client.get("/generation/stations/export_station_full?async_export=1")
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["ok"] is True
    assert generation_started.wait(timeout=1)
    running_response = client.get(payload["status_url"])
    assert running_response.get_json()["status"] == "running"
    release_generation.set()

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status_response = client.get(payload["status_url"])
        if status_response.get_json().get("status") == "done":
            break
        time.sleep(0.01)
    else:
        raise AssertionError("Задание экспорта не стало доступно для загрузки")

    download_response = client.get(status_response.get_json()["download_url"])
    assert download_response.status_code == 200
    assert download_response.data == b"xlsx-content"
    assert download_response.headers["Content-Disposition"].endswith('filename=stations.xlsx')

    with client.session_transaction() as browser_session:
        browser_session["username"] = "another-user"
    forbidden_response = client.get(payload["status_url"])
    assert forbidden_response.status_code == 404


def test_application_a_export_runs_in_background_and_downloads_single_file(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "get_redis_client", lambda: None)
    monkeypatch.setattr(jobs, "_ARTIFACT_DIRECTORY", tmp_path)
    generation_started = Event()
    release_generation = Event()

    def delayed_generate(user, filters):
        assert current_app.name == "test-application-a-export"
        assert g.current_db_version == 23
        assert user == "test-user"
        assert filters == {"energy_system_type_filter": [4]}
        generation_started.set()
        if not release_generation.wait(timeout=3):
            raise TimeoutError("test did not release the export worker")
        return "region.xlsx", BytesIO(b"application-a-content")

    monkeypatch.setattr(routes, "export_station_sipr_ees_application_A_service", delayed_generate)
    app = Flask(
        "test-application-a-export",
        template_folder=str(Path(__file__).resolve().parents[2] / "app" / "templates"),
    )
    app.secret_key = "test-secret"
    app.register_blueprint(station_bp, url_prefix="/generation/stations")
    app.before_request(lambda: setattr(g, "current_db_version", 23))
    client = app.test_client()
    with client.session_transaction() as browser_session:
        browser_session["username"] = "test-user"

    response = client.get(
        "/generation/stations/export_station_sipr_ees_application_A"
        "?energy_system_type_filter=4"
    )
    assert response.status_code == 200
    assert "Файл формируется".encode() in response.data
    assert generation_started.wait(timeout=1)
    status_url_json = re.search(rb"const statusUrl = (\".*?\");", response.data).group(1)
    status_url = json.loads(status_url_json)
    assert client.get(status_url).get_json()["status"] == "running"

    release_generation.set()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        status_response = client.get(status_url)
        status = status_response.get_json()
        if status.get("status") == "done":
            break
        time.sleep(0.01)
    else:
        raise AssertionError("Application A export did not finish")

    download_response = client.get(status["download_url"])
    assert download_response.status_code == 200
    assert download_response.mimetype == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert download_response.data == b"application-a-content"
    assert download_response.headers["Content-Disposition"].endswith("filename=region.xlsx")


def test_application_a_export_returns_zip_for_multiple_files(monkeypatch):
    excel_files = [
        ("region-one.xlsx", BytesIO(b"first-file")),
        ("region-two.xlsx", BytesIO(b"second-file")),
    ]
    monkeypatch.setattr(
        routes,
        "export_station_sipr_ees_application_A_service",
        lambda _user, _filters: excel_files,
    )

    filename, export_file = routes._generate_application_a_export(
        user="test-user",
        filters={},
    )

    assert filename.endswith(".zip")
    with ZipFile(export_file) as archive:
        assert archive.namelist() == ["region-one.xlsx", "region-two.xlsx"]
        assert archive.read("region-one.xlsx") == b"first-file"
        assert archive.read("region-two.xlsx") == b"second-file"


def test_station_export_job_records_generation_errors(monkeypatch, tmp_path):
    monkeypatch.setattr(jobs, "get_redis_client", lambda: None)
    monkeypatch.setattr(jobs, "_ARTIFACT_DIRECTORY", tmp_path)

    def fail_export(**_options):
        raise ValueError("generation failed")

    monkeypatch.setattr(
        station_export_generation, "generate_station_excel_export", fail_export
    )
    app = Flask("test-station-export-error")
    job_id = jobs.start_station_export_job(
        app,
        export_options={},
        owner="test-user",
        database_version_id=None,
    )

    job = _wait_for_job(job_id)

    assert job["status"] == "error"
    assert job["error"] == "generation failed"
    assert jobs.get_station_export_artifact(job_id) is None
