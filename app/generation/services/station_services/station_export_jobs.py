from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import threading
import time
import uuid
from copy import deepcopy
from typing import Any, Callable

from flask import Flask, g

from app.generation.services.station_services.aggregation_cache import get_redis_client


_JOB_KEY_PREFIX = "station_excel_export_job:"
_JOB_TTL_SECONDS = 6 * 60 * 60
_ARTIFACT_MAX_AGE_SECONDS = 24 * 60 * 60
_ARTIFACT_DIRECTORY = Path(tempfile.gettempdir()) / "arm_gs_station_exports"
_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}


def _artifact_path(job_id: str, extension: str = ".xlsx") -> Path:
    return _ARTIFACT_DIRECTORY / f"{uuid.UUID(job_id)}{extension}"


def _job_timestamp(job: dict[str, Any]) -> float:
    return float(job.get("updated_at", job.get("created_at", 0)) or 0)


def _read_job(job_id: str) -> dict[str, Any] | None:
    with _lock:
        local_job = _jobs.get(job_id)
        local_job = deepcopy(local_job) if local_job is not None else None

    redis_job = None
    client = get_redis_client()
    if client is not None:
        try:
            raw = client.get(f"{_JOB_KEY_PREFIX}{job_id}")
            if raw is not None:
                if isinstance(raw, bytes):
                    raw = raw.decode("utf-8")
                redis_job = json.loads(raw)
        except Exception:
            pass

    if local_job is None:
        return redis_job
    if redis_job is None:
        return local_job
    return local_job if _job_timestamp(local_job) > _job_timestamp(redis_job) else redis_job


def _write_job(job_id: str, job: dict[str, Any]) -> None:
    now = time.time()
    job = {**job, "updated_at": now}
    with _lock:
        expired_ids = [
            stored_id
            for stored_id, stored_job in _jobs.items()
            if now - stored_job.get("created_at", now) > _JOB_TTL_SECONDS
        ]
        for expired_id in expired_ids:
            _jobs.pop(expired_id, None)
        _jobs[job_id] = deepcopy(job)
    client = get_redis_client()
    if client is not None:
        try:
            client.setex(
                f"{_JOB_KEY_PREFIX}{job_id}",
                _JOB_TTL_SECONDS,
                json.dumps(job, ensure_ascii=False),
            )
        except Exception:
            pass


def _cleanup_old_artifacts() -> None:
    _ARTIFACT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    cutoff = time.time() - _ARTIFACT_MAX_AGE_SECONDS
    for path in _ARTIFACT_DIRECTORY.iterdir():
        if path.suffix not in {".xlsx", ".zip", ".tmp"}:
            continue
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            continue


def start_station_export_job(
    app: Flask,
    *,
    export_options: dict[str, Any],
    owner: str,
    database_version_id: int | None,
    export_generator: Callable[..., tuple[str, Any]] | None = None,
) -> str:
    if export_generator is None:
        from app.generation.services.station_services.station_export_generation import (
            generate_station_excel_export,
        )

        export_generator = generate_station_excel_export

    job_id = str(uuid.uuid4())
    _cleanup_old_artifacts()
    _write_job(
        job_id,
        {
            "status": "running",
            "owner": owner,
            "filename": None,
            "error": None,
            "created_at": time.time(),
        },
    )

    def run_export() -> None:
        with app.app_context():
            g.current_db_version = database_version_id
            app.logger.info("Фоновая выгрузка станций начата (job_id=%s)", job_id)
            try:
                filename, export_file = export_generator(**export_options)
                app.logger.info("Генерация выгрузки завершена (job_id=%s)", job_id)
                extension = Path(filename).suffix.lower()
                if extension not in {".xlsx", ".zip"}:
                    raise ValueError("Формат файла фонового экспорта не поддерживается.")
                target_path = _artifact_path(job_id, extension)
                temporary_path = target_path.with_suffix(".tmp")
                export_file.seek(0)
                with temporary_path.open("wb") as output_file:
                    output_file.write(export_file.read())
                os.replace(temporary_path, target_path)
                app.logger.info("Файл выгрузки сохранен (job_id=%s, filename=%s)", job_id, filename)
                _write_job(
                    job_id,
                    {
                        "status": "done",
                        "owner": owner,
                        "filename": filename,
                        "extension": extension,
                        "error": None,
                        "created_at": time.time(),
                    },
                )
            except Exception as exc:
                app.logger.exception("Ошибка фонового экспорта станций (job_id=%s)", job_id)
                _write_job(
                    job_id,
                    {
                        "status": "error",
                        "owner": owner,
                        "filename": None,
                        "error": str(exc) or "Не удалось сформировать Excel-файл.",
                        "created_at": time.time(),
                    },
                )

    threading.Thread(
        target=run_export,
        name=f"station-excel-export-{job_id[:8]}",
        daemon=True,
    ).start()
    return job_id


def get_station_export_job(job_id: str) -> dict[str, Any] | None:
    try:
        normalized_id = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        return None
    return _read_job(normalized_id)


def get_station_export_artifact(job_id: str) -> Path | None:
    try:
        normalized_id = str(uuid.UUID(job_id))
    except (ValueError, TypeError, AttributeError):
        return None
    job = _read_job(normalized_id)
    if job is None:
        return None
    extension = job.get("extension", ".xlsx")
    if extension not in {".xlsx", ".zip"}:
        return None
    path = _artifact_path(normalized_id, extension)
    return path if path.is_file() else None
