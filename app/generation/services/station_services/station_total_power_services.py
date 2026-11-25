"""Helpers for station totals that are distributed across active machines."""

from decimal import Decimal, ROUND_HALF_UP


STATION_TOTAL_SOURCE_FIELDS = {
    "p_ust": "station_total_p_ust",
    "p_ogr": "station_total_p_ogr",
    "p_rasp": "station_total_p_rasp",
}

_POWER_QUANTUM = Decimal("0.0000000000000001")


def distribute_station_power_total(total: Decimal, machine_count: int) -> list[Decimal]:
    """Return equal machine shares whose sum is exactly the requested total."""
    if machine_count <= 0:
        raise ValueError("Для распределения суммарной мощности нужны активные агрегаты")

    share = (total / machine_count).quantize(_POWER_QUANTUM, rounding=ROUND_HALF_UP)
    shares = [share] * (machine_count - 1)
    shares.append(total - sum(shares, Decimal("0")))
    return shares
