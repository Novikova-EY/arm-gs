def normalize_type_filter_ids(values):
    """Return integer IDs from a station-list type filter."""
    normalized = set()
    for value in values or ():
        try:
            normalized.add(int(value))
        except (TypeError, ValueError):
            continue
    return normalized


def filter_pgu_components(components, pgu_type_filter):
    """Limit displayed components to the selected PGU types, when present."""
    selected_ids = normalize_type_filter_ids(pgu_type_filter)
    components = list(components or ())
    if not selected_ids:
        return components
    return [
        component for component in components
        if getattr(component, "id_pgu_tes_machine_type", None) in selected_ids
    ]


def build_machine_type_filter(machine_cls, pgu_cls, tes_machine_type_filter, pgu_type_filter):
    """Match selected machine types or parents of selected PGU components."""
    from sqlalchemy import or_

    tes_type_ids = normalize_type_filter_ids(tes_machine_type_filter)
    pgu_type_ids = normalize_type_filter_ids(pgu_type_filter)
    conditions = []
    if tes_type_ids:
        conditions.append(machine_cls.id_tes_machine_type.in_(tes_type_ids))
    if pgu_type_ids:
        conditions.append(
            machine_cls.pgu_submachines.any(
                pgu_cls.id_pgu_tes_machine_type.in_(pgu_type_ids)
            )
        )
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else or_(*conditions)


def should_display_pgu_parent(machine_type_id, tes_machine_type_filter, pgu_type_filter):
    """A PGU parent is shown only when its type is selected alongside a part filter."""
    if not pgu_type_filter:
        return True
    try:
        machine_type_id = int(machine_type_id)
    except (TypeError, ValueError):
        return False
    return machine_type_id in normalize_type_filter_ids(tes_machine_type_filter)


def should_aggregate_pgu_parent_power(filters):
    """Use parent-plant power when both the PGU type and a PGU part are selected."""
    filters = filters or {}
    return bool(
        filters.get("tes_machine_type_filter")
        and filters.get("pgu_tes_machine_type_filter")
    )
