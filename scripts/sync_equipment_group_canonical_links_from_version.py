#!/usr/bin/env python
"""Align canonical equipment-group identities with one version after profile normalization.

The normalized schema keeps historical equipment-group IDs as rows and stores
visible properties in gs_sys_equipment_group_technologies. This script preserves
all row IDs and profiles, changing only canonical_equipment_group_id links. It
refuses to write unless every canonical-source UUID and profile already exists
unchanged in each target version.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL

load_dotenv(".env")
sys.path.insert(0, os.getcwd())

from config import SCHEMA_REFDATA  # noqa: E402

SOURCE_VERSION_ID = 46
MODIFIED_BY = "sync_equipment_group_canonical_links_from_version_46"


class SyncError(RuntimeError):
    pass


def _quote(engine: Engine, identifier: str) -> str:
    return engine.dialect.identifier_preparer.quote(identifier)


def _table(engine: Engine, name: str) -> str:
    return f"{_quote(engine, SCHEMA_REFDATA)}.{_quote(engine, name)}"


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


def _load_rows(connection, engine: Engine, version_id: int) -> list[dict[str, Any]]:
    groups = _table(engine, "gs_sys_equipment_groups")
    profiles = _table(engine, "gs_sys_equipment_group_technologies")
    stations = _table(engine, "gs_sys_station_types")
    availabilities = _table(engine, "gs_sys_technology_availabilities")
    rows = connection.execute(
        text(
            f"""
            SELECT g.id, g.ref_uuid, g.name, g.id_station_type,
                   st.name AS station_type_name, g.database_version_id,
                   g.canonical_equipment_group_id,
                   p.id AS profile_id, p.database_version_id AS profile_version_id,
                   p.display_order, p.main_fuel_type, p.tes_type,
                   p.tes_technology_subtype AS technology_block_type,
                   p.id_technology_availability,
                   av.name AS availability_name
            FROM {groups} AS g
            LEFT JOIN {stations} AS st ON st.id = g.id_station_type
            LEFT JOIN {profiles} AS p ON p.source_equipment_group_type_id = g.id
            LEFT JOIN {availabilities} AS av ON av.id = p.id_technology_availability
            WHERE g.database_version_id = :version_id
            ORDER BY g.id
            """
        ),
        {"version_id": version_id},
    ).mappings().all()
    result = [dict(row) for row in rows]
    if not result:
        raise SyncError(f"Database version id={version_id} has no equipment-group rows")
    missing_profiles = [row["id"] for row in result if row["profile_id"] is None]
    if missing_profiles:
        raise SyncError(
            f"Version {version_id} has equipment groups without profiles: {missing_profiles[:10]}"
        )
    return result


def _profile_values(row: dict[str, Any]) -> tuple[Any, ...]:
    return (
        row["name"],
        row["station_type_name"],
        row["display_order"],
        row["main_fuel_type"],
        row["tes_type"],
        row["technology_block_type"],
        row["availability_name"],
    )


def _load_source(connection, engine: Engine, source_version: int) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[tuple[Any, ...], dict[str, Any]]]:
    rows = _load_rows(connection, engine, source_version)
    by_uuid: dict[str, dict[str, Any]] = {}
    by_id = {row["id"]: row for row in rows}
    for row in rows:
        ref_uuid = row["ref_uuid"]
        if not ref_uuid or ref_uuid in by_uuid:
            raise SyncError(f"Source version {source_version} has a missing or duplicate ref_uuid {ref_uuid!r}")
        by_uuid[ref_uuid] = row
    roots_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        if row["canonical_equipment_group_id"] is None:
            key = (row["name"], row["station_type_name"])
            if key in roots_by_key:
                raise SyncError(f"Source version {source_version} has duplicate canonical key {key!r}")
            roots_by_key[key] = row
    for row in rows:
        canonical_id = row["canonical_equipment_group_id"]
        if canonical_id is not None:
            parent = by_id.get(canonical_id)
            if parent is None or parent["canonical_equipment_group_id"] is not None:
                raise SyncError(
                    f"Source version {source_version} has a broken canonical link on id={row['id']}"
                )
            if (parent["name"], parent["station_type_name"]) != (
                row["name"], row["station_type_name"]
            ):
                raise SyncError(
                    f"Source version {source_version} alias id={row['id']} has a different "
                    "name or station type from its canonical row"
                )
    return rows, by_uuid, roots_by_key


def _build_plan(
    connection,
    engine: Engine,
    source_rows: list[dict[str, Any]],
    source_rows_by_id: dict[int, dict[str, Any]],
    source_by_uuid: dict[str, dict[str, Any]],
    source_roots_by_key: dict[tuple[Any, ...], dict[str, Any]],
    target_version: int,
) -> dict[str, Any]:
    target_rows = _load_rows(connection, engine, target_version)
    by_uuid: dict[str, dict[str, Any]] = {}
    by_id = {row["id"]: row for row in target_rows}
    for row in target_rows:
        ref_uuid = row["ref_uuid"]
        if not ref_uuid or ref_uuid in by_uuid:
            raise SyncError(f"Version {target_version} has a missing or duplicate ref_uuid {ref_uuid!r}")
        by_uuid[ref_uuid] = row

    missing = sorted(set(source_by_uuid) - set(by_uuid))
    if missing:
        raise SyncError(
            f"Version {target_version} lacks source rows by ref_uuid: {missing[:10]}"
        )

    desired_root_uuid: dict[int, str] = {}
    for ref_uuid, source_row in source_by_uuid.items():
        target_row = by_uuid[ref_uuid]
        if _profile_values(target_row) != _profile_values(source_row):
            raise SyncError(
                f"Version {target_version} profile differs from source for ref_uuid={ref_uuid}; "
                "canonical-link-only synchronization will not overwrite profile data"
            )
        source_canonical_id = source_row["canonical_equipment_group_id"]
        if source_canonical_id is None:
            desired_root_uuid[target_row["id"]] = ref_uuid
        else:
            desired_root_uuid[target_row["id"]] = source_rows_by_id[source_canonical_id]["ref_uuid"]

    extras = [row for row in target_rows if row["ref_uuid"] not in source_by_uuid]
    extra_keys: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in extras:
        key = (row["name"], row["station_type_name"])
        if key not in source_roots_by_key:
            raise SyncError(
                f"Version {target_version} has an extra row without a source canonical group: "
                f"id={row['id']} ref_uuid={row['ref_uuid']} key={key!r}"
            )
        extra_keys[key].append(row)
        desired_root_uuid[row["id"]] = source_roots_by_key[key]["ref_uuid"]

    desired_pointer: dict[int, int | None] = {}
    for row in target_rows:
        root_uuid = desired_root_uuid[row["id"]]
        root_row = by_uuid.get(root_uuid)
        if root_row is None:
            raise SyncError(
                f"Version {target_version} lacks canonical root ref_uuid={root_uuid}"
            )
        if root_row["id"] == row["id"]:
            desired_pointer[row["id"]] = None
        else:
            if root_row["canonical_equipment_group_id"] is None and row["canonical_equipment_group_id"] is None:
                raise SyncError(
                    f"Version {target_version} has two visible roots for one canonical key: "
                    f"id={row['id']} and id={root_row['id']}"
                )
            desired_pointer[row["id"]] = root_row["id"]

    changes = [
        {"row": row, "desired_pointer": desired_pointer[row["id"]]}
        for row in target_rows
        if row["canonical_equipment_group_id"] != desired_pointer[row["id"]]
    ]
    return {
        "version_id": target_version,
        "rows": target_rows,
        "source_rows": source_rows,
        "desired_pointer": desired_pointer,
        "changes": changes,
        "extras": extras,
    }


def _apply_plan(connection, engine: Engine, plan: dict[str, Any]) -> None:
    groups = _table(engine, "gs_sys_equipment_groups")
    version_id = plan["version_id"]
    changes = plan["changes"]

    # Demote old roots first. This avoids violating the partial unique index
    # before the source-version roots are promoted in the same transaction.
    for change in changes:
        row = change["row"]
        new_pointer = change["desired_pointer"]
        if row["canonical_equipment_group_id"] is None and new_pointer is not None:
            connection.execute(
                text(
                    f"""
                    UPDATE {groups}
                    SET canonical_equipment_group_id = :canonical_id,
                        version = version + 1, updated_at = now(), modified_by = :modified_by
                    WHERE id = :id AND database_version_id = :version_id
                    """
                ),
                {
                    "canonical_id": new_pointer,
                    "id": row["id"],
                    "version_id": version_id,
                    "modified_by": MODIFIED_BY,
                },
            )

    for change in changes:
        row = change["row"]
        new_pointer = change["desired_pointer"]
        if row["canonical_equipment_group_id"] is None and new_pointer is not None:
            continue
        connection.execute(
            text(
                f"""
                UPDATE {groups}
                SET canonical_equipment_group_id = :canonical_id,
                    version = version + 1, updated_at = now(), modified_by = :modified_by
                WHERE id = :id AND database_version_id = :version_id
                """
            ),
            {
                "canonical_id": new_pointer,
                "id": row["id"],
                "version_id": version_id,
                "modified_by": MODIFIED_BY,
            },
        )


def _verify(connection, engine: Engine, source_by_uuid: dict[str, dict[str, Any]], source_roots_by_key: dict[tuple[Any, ...], dict[str, Any]], version_id: int) -> None:
    rows = _load_rows(connection, engine, version_id)
    by_uuid = {row["ref_uuid"]: row for row in rows}
    if len(by_uuid) != len(rows) or not set(source_by_uuid).issubset(by_uuid):
        raise SyncError(f"Post-sync identity verification failed for version {version_id}")

    visible = [row for row in rows if row["canonical_equipment_group_id"] is None]
    visible_by_uuid = {row["ref_uuid"]: row for row in visible}
    expected_root_uuids = {row["ref_uuid"] for row in source_roots_by_key.values()}
    if set(visible_by_uuid) != expected_root_uuids:
        raise SyncError(
            f"Post-sync visible roots differ in version {version_id}: "
            f"missing={sorted(expected_root_uuids - set(visible_by_uuid))}, "
            f"extra={sorted(set(visible_by_uuid) - expected_root_uuids)}"
        )
    for ref_uuid in source_by_uuid:
        if _profile_values(by_uuid[ref_uuid]) != _profile_values(source_by_uuid[ref_uuid]):
            raise SyncError(f"Post-sync profile mismatch for version {version_id}, ref_uuid={ref_uuid}")
    root_id_by_key = {}
    for key, source_root in source_roots_by_key.items():
        target_root = visible_by_uuid[source_root["ref_uuid"]]
        if (target_root["name"], target_root["station_type_name"]) != key:
            raise SyncError(f"Post-sync canonical identity mismatch for version {version_id}, key={key!r}")
        root_id_by_key[key] = target_root["id"]

    for row in rows:
        key = (row["name"], row["station_type_name"])
        if key not in root_id_by_key:
            raise SyncError(f"Post-sync row has no canonical key in version {version_id}, id={row['id']}")
        expected_pointer = None if row["id"] == root_id_by_key[key] else root_id_by_key[key]
        if row["canonical_equipment_group_id"] != expected_pointer:
            raise SyncError(
                f"Post-sync alias target mismatch in version {version_id}, id={row['id']}: "
                f"expected {expected_pointer}, found {row['canonical_equipment_group_id']}"
            )


def _parse_target_ids(raw: str | None, versions: dict[int, str], source_version: int) -> list[int]:
    if raw:
        try:
            targets = sorted({int(item.strip()) for item in raw.split(",") if item.strip()})
        except ValueError as error:
            raise SyncError("--target-version-ids must be comma-separated integers") from error
    else:
        targets = sorted(version_id for version_id in versions if version_id != source_version)
    if not targets:
        raise SyncError("No target versions were selected")
    missing = sorted(set(targets) - set(versions))
    if missing:
        raise SyncError(f"Target version(s) do not exist: {missing}")
    if source_version in targets:
        raise SyncError("The canonical source version cannot also be a target")
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-version-id", type=int, default=SOURCE_VERSION_ID)
    parser.add_argument("--target-version-ids", help="Comma-separated DB version IDs; default is all except source")
    parser.add_argument("--apply", action="store_true", help="Commit canonical-link changes")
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
                    text(f"SELECT id, version_number FROM {_table(engine, 'gs_database_versions')}")
                ).mappings()
            }
            if args.source_version_id not in versions:
                raise SyncError(f"Source version id={args.source_version_id} does not exist")
            target_ids = _parse_target_ids(args.target_version_ids, versions, args.source_version_id)
            if args.apply:
                connection.execute(
                    text(f"LOCK TABLE {_table(engine, 'gs_sys_equipment_groups')} IN SHARE ROW EXCLUSIVE MODE")
                )
            source_rows, source_by_uuid, source_roots_by_key = _load_source(
                connection, engine, args.source_version_id
            )
            source_rows_by_id = {row["id"]: row for row in source_rows}
            plans = [
                _build_plan(
                    connection,
                    engine,
                    source_rows,
                    source_rows_by_id,
                    source_by_uuid,
                    source_roots_by_key,
                    target_id,
                )
                for target_id in target_ids
            ]
            print(
                f"Source version={args.source_version_id} ({versions[args.source_version_id]}), "
                f"rows={len(source_rows)}, visible_roots={len(source_roots_by_key)}"
            )
            print(f"Targets: {[(version_id, versions[version_id]) for version_id in target_ids]}")
            for plan in plans:
                print(
                    f"version={plan['version_id']} rows={len(plan['rows'])} "
                    f"canonical_link_updates={len(plan['changes'])} "
                    f"preserved_extra_rows={len(plan['extras'])}"
                )
                for change in plan["changes"]:
                    row = change["row"]
                    print(
                        f"  id={row['id']} name={row['name']!r} ref_uuid={row['ref_uuid']} "
                        f"canonical {row['canonical_equipment_group_id']} -> {change['desired_pointer']}"
                    )

            if args.apply:
                if any(plan["changes"] for plan in plans):
                    for plan in plans:
                        _apply_plan(connection, engine, plan)
                for target_id in target_ids:
                    _verify(connection, engine, source_by_uuid, source_roots_by_key, target_id)
                connection.commit()
                print("Changes committed and verified.")
            else:
                connection.rollback()
                print("DRY RUN only; no database changes made.")
        if args.apply:
            with engine.connect() as connection:
                for target_id in target_ids:
                    _verify(connection, engine, source_by_uuid, source_roots_by_key, target_id)
            print("Committed data verified.")
        return 0
    except Exception as error:
        print(f"Sync failed: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
