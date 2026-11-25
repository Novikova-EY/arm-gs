"""Import an MSK section-to-energy-zone matrix from an Excel workbook.

Example (dry run):
    python scripts/import_rs_msk_matrix.py "Z:/.../МСК.xlsx"

Apply the workbook to every calculation in every database version:
    python scripts/import_rs_msk_matrix.py "Z:/.../МСК.xlsx" --apply
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from openpyxl import load_workbook


SHEET_NAME = "МСК"
FIRST_MATRIX_ROW = 2
LAST_MATRIX_ROW = 14
SECTION_NAME_COLUMN = 16
FIRST_ZONE_COLUMN = 17
LAST_ZONE_COLUMN = 29


def read_msk_matrix(path: Path) -> tuple[list[dict], list[str]]:
    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        if SHEET_NAME not in workbook.sheetnames:
            raise ValueError(f"В книге нет листа {SHEET_NAME!r}.")
        sheet = workbook[SHEET_NAME]

        zone_numbers = [
            str(sheet.cell(1, column).value).strip()
            for column in range(FIRST_ZONE_COLUMN, LAST_ZONE_COLUMN + 1)
        ]
        if not all(zone_numbers) or len(set(zone_numbers)) != len(zone_numbers):
            raise ValueError("В заголовках матрицы отсутствуют или повторяются номера энергозон.")

        sections = []
        for source_row in range(FIRST_MATRIX_ROW, LAST_MATRIX_ROW + 1):
            raw_name = sheet.cell(source_row, SECTION_NAME_COLUMN).value
            if raw_name is None:
                raise ValueError(f"В строке {source_row} не задано название сечения.")
            name = str(raw_name).strip().replace("--", "→")
            if not name:
                raise ValueError(f"В строке {source_row} не задано название сечения.")

            values = {}
            for column, zone_number in zip(
                range(FIRST_ZONE_COLUMN, LAST_ZONE_COLUMN + 1), zone_numbers
            ):
                raw_value = sheet.cell(source_row, column).value
                if raw_value not in (0, 1, 0.0, 1.0):
                    raise ValueError(
                        f"Ожидалось 0 или 1: лист {SHEET_NAME}, ячейка "
                        f"{sheet.cell(source_row, column).coordinate}."
                    )
                values[zone_number] = int(raw_value)
            sections.append({"name": name, "source_row": source_row, "values": values})

        if len({section["name"] for section in sections}) != len(sections):
            raise ValueError("В матрице повторяются названия сечений.")
        return sections, zone_numbers
    finally:
        workbook.close()


def import_matrix(path: Path, *, apply: bool) -> dict:
    sections, source_zone_numbers = read_msk_matrix(path)

    from app import create_app
    from app.common.models.database_version_model import DatabaseVersion
    from app.extensions import db
    from app.rational_structure.models.calculation_model import (
        RationalStructureCalculation,
        RationalStructureCalculationTransferCell,
        RationalStructureCalculationTransferSection,
    )
    from app.rational_structure.services.calculation_parameters_services import (
        _energy_zones,
        ensure_calculation,
    )

    app = create_app()
    report = {"source": path.name, "sections": len(sections), "source_zones": source_zone_numbers,
              "versions": []}
    with app.app_context():
        versions = DatabaseVersion.query.order_by(DatabaseVersion.id).all()
        plan = []
        for version in versions:
            zones = _energy_zones(version.id)
            zone_ids = {str(zone.number).strip(): zone.id for zone in zones}
            missing = sorted(set(source_zone_numbers) - set(zone_ids))
            if missing:
                raise ValueError(
                    f"В версии БД {version.version_number!r} (id={version.id}) "
                    f"не найдены энергозоны: {', '.join(missing)}."
                )
            calculations = sorted(
                RationalStructureCalculation.query.filter_by(database_version_id=version.id).all(),
                key=lambda item: (item.number, item.id),
            )
            plan.append((version, zones, zone_ids, calculations))

        for version, zones, zone_ids, calculations in plan:
            if not calculations and apply:
                calculations = [ensure_calculation(version.id)]
            report["versions"].append({
                "id": version.id,
                "version": version.version_number,
                "calculations": [calculation.id for calculation in calculations],
                "would_create_calculation": not calculations,
                "energy_zones": len(zones),
                "sections_per_calculation": len(sections),
                "cells_per_calculation": len(sections) * len(zones),
            })
            if not apply:
                continue

            for calculation in calculations:
                calculation.transfer_sections.clear()
                db.session.flush()
                for section_data in sections:
                    section = RationalStructureCalculationTransferSection(
                        calculation_id=calculation.id,
                        name=section_data["name"],
                        source_row=section_data["source_row"],
                        created_by="Импорт матрицы МСК из МСК.xlsx",
                    )
                    for zone in zones:
                        section.cells.append(RationalStructureCalculationTransferCell(
                            energy_zone_id=zone.id,
                            membership=section_data["values"].get(str(zone.number).strip(), 0),
                            created_by="Импорт матрицы МСК из МСК.xlsx",
                        ))
                    calculation.transfer_sections.append(section)

        if apply:
            db.session.commit()
        else:
            db.session.rollback()
    report["applied"] = apply
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path, help="Путь к файлу МСК.xlsx")
    parser.add_argument("--apply", action="store_true", help="Записать данные во все версии БД")
    args = parser.parse_args()
    if not args.workbook.is_file():
        parser.error(f"Файл не найден: {args.workbook}")
    print(json.dumps(import_matrix(args.workbook, apply=args.apply), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
