from datetime import datetime
from io import BytesIO
import time

from app.generation.services.station_services.export_cache import (
    build_export_key,
    get_export_payload,
)
from app.generation.services.station_services.export_station_services import (
    generate_excel_export_with_all_totals,
)
from app.generation.services.station_services.station_services import (
    get_filtered_station_count,
    get_station_list_data,
)


class StationExportRejected(ValueError):
    """An export request that cannot be completed with the selected data."""


def generate_station_excel_export(
    *,
    filters,
    username,
    start_year,
    end_year,
    rounding_digits,
    show_p_ogr,
    show_p_rasp,
    hide_aggregates,
    show_totals,
):
    print("[EXPORT] Начало экспорта. Параметры:")
    print(f"  - Фильтры: {filters}")
    print(f"  - show_p_ogr: {show_p_ogr}")
    print(f"  - show_p_rasp: {show_p_rasp}")
    print(f"  - hide_aggregates: {hide_aggregates}")
    print(f"  - show_totals: {show_totals}")
    print(f"  - start_year: {start_year}, end_year: {end_year}")
    print(f"  - rounding_digits: {rounding_digits}")

    try:
        stations_count = get_filtered_station_count(filters)
        print(f"[EXPORT] Найдено станций: {stations_count}")
        if stations_count > 1500:
            raise StationExportRejected(
                f"Экспорт слишком большого количества данных ({stations_count} станций). "
                "Примените фильтры для уменьшения объема данных. "
                "Максимально допустимое количество: 1500 станций."
            )
    except StationExportRejected:
        raise
    except Exception as count_error:
        print(f"[EXPORT] Ошибка при подсчете станций: {count_error}")

    cache_key = build_export_key(
        filters, rounding_digits, start_year, end_year, show_p_ogr, show_p_rasp
    )
    cached = get_export_payload(username, cache_key)
    if cached:
        print("[EXPORT] Используются кэшированные данные")
        data = cached.get("data") or {}
    else:
        print("[EXPORT] Получение данных из БД...")
        data = get_station_list_data(
            filters=filters,
            per_page="all",
            page=1,
            rounding_digits=rounding_digits,
            start_year=start_year,
            end_year=end_year,
            show_p_ogr=show_p_ogr,
            show_p_rasp=show_p_rasp,
            show_all=True,
            show_totals=show_totals,
        )

    rows = data.get("rows", [])
    stations_count = len(data.get("stations", []))
    print(f"[EXPORT] Получено строк данных: {len(rows)}")
    print(f"[EXPORT] Количество станций в data: {stations_count}")

    if not rows and not data.get("stations"):
        raise StationExportRejected("Нет данных для экспорта.")
    if stations_count > 1500:
        raise StationExportRejected(
            f"Экспорт слишком большого количества данных ({stations_count} станций). "
            "Примените фильтры для уменьшения объема данных. "
            "Максимально допустимое количество: 1500 станций."
        )

    print("[EXPORT] Начинаем генерацию Excel файла...")
    started_at = time.time()
    excel_file = generate_excel_export_with_all_totals(
        data=data,
        rows=rows,
        start_year=start_year,
        end_year=end_year,
        rounding_digits=rounding_digits,
        show_p_ogr=show_p_ogr,
        show_p_rasp=show_p_rasp,
        hide_aggregates=hide_aggregates,
        show_totals=show_totals,
    )
    print(f"[EXPORT] Excel файл сгенерирован за {time.time() - started_at:.2f} секунд")

    excel_file.seek(0, 2)
    file_size = excel_file.tell()
    excel_file.seek(0)
    print(f"[EXPORT] Размер файла: {file_size} байт")
    if file_size == 0:
        raise RuntimeError("Сгенерированный Excel-файл пустой.")

    filename = f"stations_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return filename, excel_file if isinstance(excel_file, BytesIO) else BytesIO(excel_file.read())
