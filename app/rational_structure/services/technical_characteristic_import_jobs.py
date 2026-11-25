from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from app.extensions import cache, db
from app.rational_structure.services.technical_characteristic_import_services import import_technical_characteristics


_IMPORT_JOBS_TTL = 60 * 60
_import_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="technical-characteristic-import")


def _job_key(job_id: str) -> str:
    return f"technical-characteristic-import:{job_id}"


def start_technical_characteristic_import(
    app, raw: bytes, version_id: int, username: str, filename: str, redirect_url: str,
) -> str:
    job_id = uuid4().hex
    key = _job_key(job_id)
    cache.set(key, {
        "username": username,
        "status": "queued",
        "filename": filename,
        "redirect_url": redirect_url,
    }, timeout=_IMPORT_JOBS_TTL)

    def run_import():
        with app.app_context():
            job = cache.get(key)
            if job is None:
                return
            job["status"] = "running"
            cache.set(key, job, timeout=_IMPORT_JOBS_TTL)
            try:
                job["counts"] = import_technical_characteristics(raw, version_id, username)
                job["status"] = "completed"
            except ValueError as exc:
                db.session.rollback()
                job.update(status="failed", message=str(exc))
            except Exception:
                db.session.rollback()
                app.logger.exception("Ошибка фонового импорта технических характеристик")
                job.update(
                    status="failed",
                    message="Данные не загружены. Ошибка обработки файла или базы данных, подробности в журнале сервера.",
                )
            cache.set(key, job, timeout=_IMPORT_JOBS_TTL)

    _import_executor.submit(run_import)
    return job_id


def get_technical_characteristic_import_job(job_id: str) -> dict | None:
    return cache.get(_job_key(job_id))


def mark_technical_characteristic_import_notified(job_id: str) -> None:
    key = _job_key(job_id)
    job = cache.get(key)
    if job is not None:
        job["notified"] = True
        cache.set(key, job, timeout=_IMPORT_JOBS_TTL)
