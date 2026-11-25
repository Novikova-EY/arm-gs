#!/usr/bin/env python
"""Synchronize versioned equipment-group reference rows from a canonical dataset.

The default mode is read-only. Use --apply --yes only after reviewing the dry-run
and taking a database backup. Related station-type and availability IDs are
resolved within each target database version. Unreferenced obsolete rows are
removed; the known legacy "ТЭЦ-90 ата (Р)" row is reused for its gas equivalent so
existing machine and station links keep their IDs.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL

load_dotenv(".env")
sys.path.insert(0, os.getcwd())

from config import SCHEMA_GENERATION, SCHEMA_REFDATA  # noqa: E402

SOURCE_VERSION_ID = 46
ALIAS_OLD_NAME = "ТЭЦ-90 ата (Р)"
ALIAS_NEW_NAME = "ТЭЦ<90 ата (Р)"
ALIAS_MAIN_FUEL = "Газ"
MODIFIED_BY = "sync_equipment_group_types_from_canonical_source"

EQUIPMENT_GROUP_TABLE = f"{SCHEMA_REFDATA}.gs_sys_equipment_groups"


class SyncError(RuntimeError):
    pass


def _quote(engine: Engine, identifier: str) -> str:
    return engine.dialect.identifier_preparer.quote(identifier)


def _qualified(engine: Engine, schema: str, table: str) -> str:
    return f"{_quote(engine, schema)}.{_quote(engine, table)}"


def _create_engine() -> Engine:
    user = os.getenv("DB_USER")
    password = os.getenv("DB_PASSWORD") or os.getenv("DB_PASS")
    database = os.getenv("DB_NAME")
    if not user or not password or not database:
        raise SyncError("DB_USER, DB_PASSWORD (or DB_PASS), and DB_NAME must be configured")
    return create_engine(
        URL.create(
            "postgresql+psycopg2",
            username=user,
            password=password,
            host=os.getenv("DB_HOST", "localhost"),
            port=int(os.getenv("DB_PORT", "5432")),
            database=database,
        ),
        pool_pre_ping=True,
    )


def _clean_record(record: dict[str, Any]) -> dict[str, Any]:
    required = (
        "ref_uuid",
        "name",
        "display_order",
        "station_type_name",
        "station_type_ref_uuid",
        "main_fuel_type",
        "technology_block_type",
        "tes_type",
        "availability_name",
        "availability_ref_uuid",
    )
    missing = [key for key in required if key not in record]
    if missing:
        raise SyncError(f"Canonical row lacks required fields: {missing}")
    if not record["ref_uuid"] or not str(record["ref_uuid"]).strip():
        raise SyncError(f"Canonical row {record.get('name')!r} has no ref_uuid")
    if not record["name"]:
        raise SyncError(f"Canonical row {record.get('ref_uuid')} has no name")
    return {key: record[key] for key in required}


def _load_json_source(path: Path) -> list[dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SyncError(f"Cannot read canonical JSON file {path}: {error}") from error
    if not isinstance(value, list) or not value:
        raise SyncError("Canonical JSON must contain a non-empty list of records")
    return [_clean_record(record) for record in value]


def _load_db_source(connection, version_id: int, engine: Engine) -> list[dict[str, Any]]:
    table = _qualified(engine, SCHEMA_REFDATA, "gs_sys_equipment_groups")
    station = _qualified(engine, SCHEMA_REFDATA, "gs_sys_station_types")
    availability = _qualified(engine, SCHEMA_REFDATA, "gs_sys_technology_availabilities")
    rows = connection.execute(
        text(
            f"""
            SELECT e.ref_uuid, e.name, e.display_order,
                   st.name AS station_type_name, st.ref_uuid AS station_type_ref_uuid,
                   e.main_fuel_type, e.tes_technology_subtype AS technology_block_type,
                   e.tes_type, av.name AS availability_name,
                   av.ref_uuid AS availability_ref_uuid
            FROM {table} AS e
            LEFT JOIN {station} AS st ON st.id = e.id_station_type
            LEFT JOIN {availability} AS av ON av.id = e.id_technology_availability
            WHERE e.database_version_id = :version_id
            ORDER BY e.ref_uuid
            """
        ),
        {"version_id": version_id},
    ).mappings().all()
    if not rows:
        raise SyncError(f"Source version id={version_id} has no equipment-group rows")
    return [_clean_record(dict(row)) for row in rows]


def _validate_source(records: list[dict[str, Any]]) -> None:
    by_uuid: dict[str, dict[str, Any]] = {}
    seen_values: set[tuple[Any, ...]] = set()
    for record in records:
        ref_uuid = str(record["ref_uuid"]).strip()
        if ref_uuid in by_uuid:
            raise SyncError(f"Canonical source has duplicate ref_uuid {ref_uuid}")
        by_uuid[ref_uuid] = record
        key = (
            record["name"],
            record["station_type_name"],
            record["main_fuel_type"] or "",
        )
        if key in seen_values:
            raise SyncError(f"Canonical source has duplicate unique key {key!r}")
        seen_values.add(key)


def _parse_targets(raw: str | None, versions: dict[int, str], source_json: bool) -> list[int]:
    if raw:
        try:
            result = sorted({int(part.strip()) for part in raw.split(",") if part.strip()})
        except ValueError as error:
            raise SyncError("--target-version-ids must be comma-separated integers") from error
    elif source_json:
        raise SyncError("Specify --target-version-ids when loading a canonical JSON source")
    else:
        result = sorted(version_id for version_id in versions if version_id != SOURCE_VERSION_ID)
    if not result:
        raise SyncError("No target database versions were selected")
    missing = [version_id for version_id in result if version_id not in versions]
    if missing:
        raise SyncError(f"Target database version(s) do not exist: {missing}")
    return result


def _load_target_rows(connection, version_id: int, engine: Engine) -> list[dict[str, Any]]:
    table = _qualified(engine, SCHEMA_REFDATA, "gs_sys_equipment_groups")
    station = _qualified(engine, SCHEMA_REFDATA, "gs_sys_station_types")
    availability = _qualified(engine, SCHEMA_REFDATA, "gs_sys_technology_availabilities")
    rows = connection.execute(
        text(
            f"""
            SELECT e.id, e.ref_uuid, e.name, e.display_order,
                   e.id_station_type, st.name AS station_type_name,
                   st.ref_uuid AS station_type_ref_uuid,
                   e.main_fuel_type,
                   e.tes_technology_subtype AS technology_block_type,
                   e.tes_type, e.id_technology_availability,
                   av.name AS availability_name, av.ref_uuid AS availability_ref_uuid,
                   e.version
            FROM {table} AS e
            LEFT JOIN {station} AS st ON st.id = e.id_station_type
            LEFT JOIN {availability} AS av ON av.id = e.id_technology_availability
            WHERE e.database_version_id = :version_id
            ORDER BY e.id
            """
        ),
        {"version_id": version_id},
    ).mappings().all()
    return [dict(row) for row in rows]


def _relation_ids(connection, engine: Engine, table_name: str, version_id: int) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    table = _qualified(engine, SCHEMA_REFDATA, table_name)
    rows = connection.execute(
        text(
            f"SELECT id, name, ref_uuid FROM {table} WHERE database_version_id = :version_id"
        ),
        {"version_id": version_id},
    ).mappings().all()
    by_uuid: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_name: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        item = dict(row)
        if item["ref_uuid"]:
            by_uuid[item["ref_uuid"]].append(item)
        if item["name"] is not None:
            by_name[item["name"]].append(item)
    return by_uuid, by_name


def _resolve_relation_id(
    *,
    record: dict[str, Any],
    version_id: int,
    ref_uuid_key: str,
    name_key: str,
    relation_name: str,
    by_uuid: dict[str, list[dict[str, Any]]],
    by_name: dict[str, list[dict[str, Any]]],
) -> int | None:
    expected_name = record[name_key]
    expected_uuid = record[ref_uuid_key]
    if expected_uuid:
        uuid_matches = by_uuid.get(expected_uuid, [])
        if len(uuid_matches) == 1 and uuid_matches[0]["name"] == expected_name:
            return uuid_matches[0]["id"]
        if len(uuid_matches) > 1:
            raise SyncError(
                f"Version {version_id}: ambiguous {relation_name} ref_uuid {expected_uuid}"
            )
    if expected_name is None:
        if expected_uuid:
            raise SyncError(
                f"Version {version_id}: {relation_name} ref_uuid {expected_uuid} has no matching row"
            )
        return None
    name_matches = by_name.get(expected_name, [])
    if len(name_matches) != 1:
        raise SyncError(
            f"Version {version_id}: expected one {relation_name} named {expected_name!r}, "
            f"found {len(name_matches)}"
        )
    return name_matches[0]["id"]


def _foreign_key_references(connection, engine: Engine) -> list[tuple[str, str, str]]:
    target = f"{SCHEMA_REFDATA}.gs_sys_equipment_groups"
    rows = connection.execute(
        text(
            """
            SELECT child_ns.nspname AS schema_name, child.relname AS table_name,
                   child_col.attname AS column_name
            FROM pg_constraint AS fk
            JOIN pg_class AS parent ON parent.oid = fk.confrelid
            JOIN pg_namespace AS parent_ns ON parent_ns.oid = parent.relnamespace
            JOIN pg_class AS child ON child.oid = fk.conrelid
            JOIN pg_namespace AS child_ns ON child_ns.oid = child.relnamespace
            JOIN pg_attribute AS child_col
              ON child_col.attrelid = child.oid AND child_col.attnum = fk.conkey[1]
            WHERE fk.contype = 'f'
              AND parent_ns.nspname || '.' || parent.relname = :target
              AND array_length(fk.conkey, 1) = 1
              AND array_length(fk.confkey, 1) = 1
            ORDER BY child_ns.nspname, child.relname, child_col.attname
            """
        ),
        {"target": target},
    ).all()
    return sorted({(row.schema_name, row.table_name, row.column_name) for row in rows})


def _usage_counts(
    connection,
    engine: Engine,
    references: list[tuple[str, str, str]],
    equipment_group_id: int,
) -> list[tuple[str, int]]:
    counts: list[tuple[str, int]] = []
    for schema, table, column in references:
        qualified_table = _qualified(engine, schema, table)
        quoted_column = _quote(engine, column)
        count = connection.execute(
            text(f"SELECT count(*) FROM {qualified_table} WHERE {quoted_column} = :row_id"),
            {"row_id": equipment_group_id},
        ).scalar_one()
        if count:
            counts.append((f"{schema}.{table}.{column}", int(count)))
    return counts


def _validate_legacy_alias_fuel(connection, engine: Engine, row: dict[str, Any], version_id: int) -> list[str | None]:
    machines = _qualified(engine, SCHEMA_GENERATION, "gs_gen_machines")
    machine_fuels = _qualified(engine, SCHEMA_GENERATION, "gs_gen_machine_fuels")
    fuels = _qualified(engine, SCHEMA_REFDATA, "gs_sys_fuels")
    values = connection.execute(
        text(
            f"""
            SELECT DISTINCT lower(f.name)
            FROM {machines} AS m
            JOIN {machine_fuels} AS mf ON mf.id_machine = m.id
            LEFT JOIN {fuels} AS f ON f.id = mf.id_fuel
            WHERE m.id_equipment_group = :group_id
            """
        ),
        {"group_id": row["id"]},
    ).scalars().all()
    normalized = [value.strip() if value else None for value in values]
    if not any(value and "газ" in value for value in normalized):
        raise SyncError(
            f"Version {version_id}: cannot verify gas-only machine fuels for legacy row id={row['id']}"
        )
    unexpected = [
        value
        for value in normalized
        if value and "газ" not in value and value != "не указано"
    ]
    if unexpected:
        raise SyncError(
            f"Version {version_id}: legacy row id={row['id']} has non-gas machine fuels {unexpected!r}"
        )
    return normalized


def _build_plan(connection, engine: Engine, records: list[dict[str, Any]], target_version_id: int) -> dict[str, Any]:
    station_by_uuid, station_by_name = _relation_ids(
        connection, engine, "gs_sys_station_types", target_version_id
    )
    availability_by_uuid, availability_by_name = _relation_ids(
        connection, engine, "gs_sys_technology_availabilities", target_version_id
    )
    target_rows = _load_target_rows(connection, target_version_id, engine)
    target_by_uuid: dict[str, dict[str, Any]] = {}
    for row in target_rows:
        target_by_uuid.setdefault(row["ref_uuid"], row)
    if len(target_by_uuid) != len(target_rows):
        raise SyncError(f"Version {target_version_id} contains duplicate ref_uuid rows")

    refs = _foreign_key_references(connection, engine)
    matches: dict[str, dict[str, Any]] = {}
    create_records: list[dict[str, Any]] = []
    used_row_ids: set[int] = set()
    alias_rows = [
        row
        for row in target_rows
        if row["name"] == ALIAS_OLD_NAME and row["main_fuel_type"] is None
    ]
    alias_record_candidates = [
        record
        for record in records
        if record["name"] == ALIAS_NEW_NAME
        and record["main_fuel_type"] == ALIAS_MAIN_FUEL
        and record["station_type_name"] == "ТЭС"
    ]
    if len(alias_rows) > 1:
        raise SyncError(f"Version {target_version_id}: multiple legacy rows named {ALIAS_OLD_NAME!r}")
    if alias_rows and len(alias_record_candidates) != 1:
        raise SyncError(
            f"Version {target_version_id}: legacy row {ALIAS_OLD_NAME!r} has no unique "
            f"canonical gas equivalent"
        )
    alias_row = alias_rows[0] if alias_rows else None
    alias_record = alias_record_candidates[0] if alias_row else None
    alias_fuels = (
        _validate_legacy_alias_fuel(connection, engine, alias_row, target_version_id)
        if alias_row is not None
        else []
    )

    for record in records:
        ref_uuid = record["ref_uuid"]
        row = target_by_uuid.get(ref_uuid)
        if row is None and alias_row is not None and record is alias_record:
            row = alias_row
        if row is None:
            create_records.append(record)
        else:
            if row["id"] in used_row_ids:
                raise SyncError(f"Version {target_version_id}: row id={row['id']} assigned twice")
            used_row_ids.add(row["id"])
            station_id = _resolve_relation_id(
                record=record,
                version_id=target_version_id,
                ref_uuid_key="station_type_ref_uuid",
                name_key="station_type_name",
                relation_name="station type",
                by_uuid=station_by_uuid,
                by_name=station_by_name,
            )
            availability_id = _resolve_relation_id(
                record=record,
                version_id=target_version_id,
                ref_uuid_key="availability_ref_uuid",
                name_key="availability_name",
                relation_name="technology availability",
                by_uuid=availability_by_uuid,
                by_name=availability_by_name,
            )
            expected = {
                "ref_uuid": ref_uuid,
                "name": record["name"],
                "display_order": record["display_order"],
                "id_station_type": station_id,
                "main_fuel_type": record["main_fuel_type"],
                "technology_block_type": record["technology_block_type"],
                "tes_type": record["tes_type"],
                "id_technology_availability": availability_id,
            }
            current = {
                "ref_uuid": row["ref_uuid"],
                "name": row["name"],
                "display_order": row["display_order"],
                "id_station_type": row["id_station_type"],
                "main_fuel_type": row["main_fuel_type"],
                "technology_block_type": row["technology_block_type"],
                "tes_type": row["tes_type"],
                "id_technology_availability": row["id_technology_availability"],
            }
            matches[ref_uuid] = {
                "row": row,
                "record": record,
                "expected": expected,
                "changed": current != expected,
                "reused_alias": row is alias_row,
            }

    extras = [row for row in target_rows if row["id"] not in used_row_ids]
    deletions = []
    blocked = []
    for row in extras:
        usage = _usage_counts(connection, engine, refs, row["id"])
        if usage:
            blocked.append((row, usage))
        else:
            deletions.append(row)

    if blocked:
        details = "; ".join(
            f"id={row['id']} name={row['name']!r} refs={usage!r}"
            for row, usage in blocked
        )
        raise SyncError(f"Version {target_version_id}: obsolete rows still referenced: {details}")

    # Validate the final rows' database unique key before any writes.
    final_keys: set[tuple[Any, ...]] = set()
    for record in records:
        match = matches.get(record["ref_uuid"])
        expected = match["expected"] if match else None
        if expected is None:
            station_id = _resolve_relation_id(
                record=record,
                version_id=target_version_id,
                ref_uuid_key="station_type_ref_uuid",
                name_key="station_type_name",
                relation_name="station type",
                by_uuid=station_by_uuid,
                by_name=station_by_name,
            )
            _resolve_relation_id(
                record=record,
                version_id=target_version_id,
                ref_uuid_key="availability_ref_uuid",
                name_key="availability_name",
                relation_name="technology availability",
                by_uuid=availability_by_uuid,
                by_name=availability_by_name,
            )
        else:
            station_id = expected["id_station_type"]
        key = (record["name"], station_id or 0, record["main_fuel_type"] or "")
        if key in final_keys:
            raise SyncError(f"Version {target_version_id}: duplicate final unique key {key!r}")
        final_keys.add(key)

    return {
        "version_id": target_version_id,
        "rows_before": len(target_rows),
        "matches": matches,
        "creates": create_records,
        "deletes": deletions,
        "alias": (alias_row, alias_record, alias_fuels) if alias_row is not None else None,
    }


def _resolve_new_record_ids(connection, engine: Engine, records: list[dict[str, Any]], version_id: int) -> list[dict[str, Any]]:
    station_by_uuid, station_by_name = _relation_ids(connection, engine, "gs_sys_station_types", version_id)
    availability_by_uuid, availability_by_name = _relation_ids(
        connection, engine, "gs_sys_technology_availabilities", version_id
    )
    result = []
    for record in records:
        result.append(
            {
                "ref_uuid": record["ref_uuid"],
                "name": record["name"],
                "display_order": record["display_order"],
                "id_station_type": _resolve_relation_id(
                    record=record,
                    version_id=version_id,
                    ref_uuid_key="station_type_ref_uuid",
                    name_key="station_type_name",
                    relation_name="station type",
                    by_uuid=station_by_uuid,
                    by_name=station_by_name,
                ),
                "main_fuel_type": record["main_fuel_type"],
                "technology_block_type": record["technology_block_type"],
                "tes_type": record["tes_type"],
                "id_technology_availability": _resolve_relation_id(
                    record=record,
                    version_id=version_id,
                    ref_uuid_key="availability_ref_uuid",
                    name_key="availability_name",
                    relation_name="technology availability",
                    by_uuid=availability_by_uuid,
                    by_name=availability_by_name,
                ),
            }
        )
    return result


def _print_plan(plan: dict[str, Any]) -> None:
    changed = sum(1 for match in plan["matches"].values() if match["changed"])
    created = len(plan["creates"])
    deleted = len(plan["deletes"])
    print(
        f"version={plan['version_id']} rows={plan['rows_before']} "
        f"update={changed} insert={created} delete_unused={deleted} "
        f"final={plan['rows_before'] + created - deleted}"
    )
    if plan["alias"]:
        old_row, source_record, fuels = plan["alias"]
        print(
            f"  preserve linked legacy id={old_row['id']} {old_row['name']!r} "
            f"as canonical id/ref_uuid for {source_record['name']!r} "
            f"({source_record['main_fuel_type']}); machine fuel evidence={fuels!r}"
        )
    for row in plan["deletes"]:
        print(f"  remove unreferenced id={row['id']} {row['name']!r} ref_uuid={row['ref_uuid']}")


def _apply_plan(connection, engine: Engine, plan: dict[str, Any], version_id: int) -> None:
    table = _qualified(engine, SCHEMA_REFDATA, "gs_sys_equipment_groups")
    for row in plan["deletes"]:
        connection.execute(
            text(f"DELETE FROM {table} WHERE id = :id AND database_version_id = :version_id"),
            {"id": row["id"], "version_id": version_id},
        )

    changed_matches = [match for match in plan["matches"].values() if match["changed"]]
    for match in changed_matches:
        row_id = match["row"]["id"]
        temporary_name = f"__SYNC_EGT_{row_id}_{uuid.uuid4().hex[:8]}"
        connection.execute(
            text(f"UPDATE {table} SET name = :name WHERE id = :id AND database_version_id = :version_id"),
            {"name": temporary_name, "id": row_id, "version_id": version_id},
        )

    for match in changed_matches:
        row_id = match["row"]["id"]
        values = dict(match["expected"])
        values.update(id=row_id, version_id=version_id)
        assignments = [
            "ref_uuid = :ref_uuid",
            "name = :name",
            "display_order = :display_order",
            "id_station_type = :id_station_type",
            "main_fuel_type = :main_fuel_type",
            "tes_technology_subtype = :technology_block_type",
            "tes_type = :tes_type",
            "id_technology_availability = :id_technology_availability",
            "updated_at = now()",
            "modified_by = :modified_by",
            "version = version + 1",
        ]
        values["modified_by"] = MODIFIED_BY
        connection.execute(
            text(
                f"UPDATE {table} SET {', '.join(assignments)} "
                "WHERE id = :id AND database_version_id = :version_id"
            ),
            values,
        )

    inserts = _resolve_new_record_ids(connection, engine, plan["creates"], version_id)
    if inserts:
        connection.execute(
            text(
                f"""
                INSERT INTO {table} (
                    database_version_id, ref_uuid, name, display_order, id_station_type,
                    main_fuel_type, tes_technology_subtype, tes_type,
                    id_technology_availability, created_by, modified_by
                ) VALUES (
                    :version_id, :ref_uuid, :name, :display_order, :id_station_type,
                    :main_fuel_type, :technology_block_type, :tes_type,
                    :id_technology_availability, :created_by, :modified_by
                )
                """
            ),
            [
                {
                    **record,
                    "version_id": version_id,
                    "created_by": MODIFIED_BY,
                    "modified_by": MODIFIED_BY,
                }
                for record in inserts
            ],
        )


def _verify_version(connection, engine: Engine, records: list[dict[str, Any]], version_id: int) -> None:
    rows = _load_target_rows(connection, version_id, engine)
    actual_by_uuid = {row["ref_uuid"]: row for row in rows}
    expected_by_uuid = {record["ref_uuid"]: record for record in records}
    if len(rows) != len(records) or actual_by_uuid.keys() != expected_by_uuid.keys():
        raise SyncError(
            f"Post-sync verification failed for version {version_id}: "
            f"actual rows={len(rows)}, expected rows={len(records)}"
        )
    station_by_uuid, station_by_name = _relation_ids(connection, engine, "gs_sys_station_types", version_id)
    availability_by_uuid, availability_by_name = _relation_ids(
        connection, engine, "gs_sys_technology_availabilities", version_id
    )
    for ref_uuid, record in expected_by_uuid.items():
        row = actual_by_uuid[ref_uuid]
        station_id = _resolve_relation_id(
            record=record,
            version_id=version_id,
            ref_uuid_key="station_type_ref_uuid",
            name_key="station_type_name",
            relation_name="station type",
            by_uuid=station_by_uuid,
            by_name=station_by_name,
        )
        availability_id = _resolve_relation_id(
            record=record,
            version_id=version_id,
            ref_uuid_key="availability_ref_uuid",
            name_key="availability_name",
            relation_name="technology availability",
            by_uuid=availability_by_uuid,
            by_name=availability_by_name,
        )
        expected = (
            record["name"],
            record["display_order"],
            station_id,
            record["main_fuel_type"],
            record["technology_block_type"],
            record["tes_type"],
            availability_id,
        )
        actual = (
            row["name"],
            row["display_order"],
            row["id_station_type"],
            row["main_fuel_type"],
            row["technology_block_type"],
            row["tes_type"],
            row["id_technology_availability"],
        )
        if actual != expected:
            raise SyncError(
                f"Post-sync verification failed for version {version_id}, "
                f"ref_uuid={ref_uuid}: expected {expected!r}, found {actual!r}"
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-version-id", type=int, default=SOURCE_VERSION_ID)
    parser.add_argument("--source-json", type=Path)
    parser.add_argument("--target-version-ids", help="Comma-separated DB version IDs")
    parser.add_argument("--apply", action="store_true", help="Commit synchronized data")
    parser.add_argument("--yes", action="store_true", help="Required confirmation with --apply")
    args = parser.parse_args()
    if args.apply and not args.yes:
        parser.error("--yes is required with --apply")

    engine = _create_engine()
    try:
        with engine.connect() as connection:
            versions = {
                int(row.id): row.version_number
                for row in connection.execute(
                    text(f"SELECT id, version_number FROM {_qualified(engine, SCHEMA_REFDATA, 'gs_database_versions')}")
                ).mappings()
            }
            target_ids = _parse_targets(args.target_version_ids, versions, bool(args.source_json))
            if args.source_json:
                records = _load_json_source(args.source_json)
                source_label = f"JSON {args.source_json}"
            else:
                if args.source_version_id not in versions:
                    raise SyncError(f"Source database version id={args.source_version_id} does not exist")
                records = _load_db_source(connection, args.source_version_id, engine)
                source_label = f"database_version_id={args.source_version_id} ({versions[args.source_version_id]})"
            _validate_source(records)
            print(f"Canonical source: {source_label}; rows={len(records)}")
            print(f"Targets: {[(version_id, versions[version_id]) for version_id in target_ids]}")

            if args.apply:
                connection.execute(
                    text(f"LOCK TABLE {_qualified(engine, SCHEMA_REFDATA, 'gs_sys_equipment_groups')} IN SHARE ROW EXCLUSIVE MODE")
                )
            plans = [
                _build_plan(connection, engine, records, version_id)
                for version_id in target_ids
            ]
            for plan in plans:
                _print_plan(plan)

            if args.apply:
                for plan in plans:
                    _apply_plan(connection, engine, plan, plan["version_id"])
                for version_id in target_ids:
                    _verify_version(connection, engine, records, version_id)
                connection.commit()
                print("Changes committed; verifying committed state.")
            else:
                connection.rollback()
                print("DRY RUN only; no database changes made.")

        if args.apply:
            with engine.connect() as connection:
                for version_id in target_ids:
                    _verify_version(connection, engine, records, version_id)
            print("Committed data verified.")
        return 0
    except Exception as error:
        try:
            engine.dispose()
        except Exception:
            pass
        print(f"Sync failed: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
