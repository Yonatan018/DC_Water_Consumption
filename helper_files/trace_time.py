from __future__ import annotations

import math
import numpy as np
import pandas as pd

from helper_files.traces_constants import (
    DAY_MS,
    DURATION_DAYS,
    FRAGMENT_MINUTES,
    FRAGMENT_MS,
    SATURDAY_MULTIPLIER,
    SLOT_HOURS,
    START_DATE,
    SUNDAY_MULTIPLIER,
    WEEKDAY_MULTIPLIER,
)

def build_time_bounds(
        start_date: str = START_DATE,
        duration_days: int = DURATION_DAYS,
) -> dict[str, int | pd.Timestamp]:
    """Compute UTC timestamps, millisecond bounds, and total 15-minute slot count."""
    year_start = pd.Timestamp(start_date)
    if year_start.tzinfo is None:
        year_start = year_start.tz_localize("UTC")
    else:
        year_start = year_start.tz_convert("UTC")

    year_end = year_start + pd.Timedelta(days=duration_days)
    start_ms = int(year_start.timestamp() * 1000)
    end_ms = start_ms + duration_days * DAY_MS
    number_of_slots = (duration_days * DAY_MS) // FRAGMENT_MS

    return {
        "year_start": year_start,
        "year_end": year_end,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "number_of_slots": number_of_slots,
    }


def get_weekday_multiplier(weekday: int) -> float:
    if weekday == 5:
        return SATURDAY_MULTIPLIER
    if weekday == 6:
        return SUNDAY_MULTIPLIER
    return WEEKDAY_MULTIPLIER


def get_daily_multiplier(hour: float) -> float:
    """Smooth 24-hour diurnal sine wave peaking around noon (range: 0.70 - 1.30)."""
    cycle = 0.5 * (1.0 + math.sin(2.0 * math.pi * (hour - 6.0) / 24.0))
    return 0.70 + 0.60 * cycle


def get_seasonal_multiplier(day_of_year: int) -> float:
    """Smooth annual workload variation (range: ~0.88 - 1.12)."""
    return 1.0 + 0.12 * math.sin(2.0 * math.pi * (day_of_year - 80) / 365.0)


def compute_slot_expected_arrivals(
        slot_start_ms: int,
        base_arrivals_per_hour: float,
        spike_factor: float,
) -> tuple[float, float]:
    """Return (expected_arrivals_in_slot, daily_multiplier) for a 15-minute slot."""
    current_time = pd.Timestamp(slot_start_ms, unit="ms", tz="UTC")
    hour = current_time.hour + current_time.minute / 60.0

    daily_mult = get_daily_multiplier(hour)
    weekday_mult = get_weekday_multiplier(current_time.weekday())
    seasonal_mult = get_seasonal_multiplier(current_time.day_of_year)

    arrival_rate = (
            base_arrivals_per_hour
            * daily_mult
            * weekday_mult
            * seasonal_mult
            * spike_factor
    )
    return arrival_rate * SLOT_HOURS, daily_mult


def generate_spike_factors(
        rng: np.random.Generator,
        number_of_slots: int,
        number_of_days: int,
        spike_probability_per_day: float,
        spike_arrival_multiplier: float,
        spike_minutes_min: int,
        spike_minutes_max: int,
) -> np.ndarray:
    """Generate per-slot spike multipliers across the simulation period."""
    factors = np.ones(number_of_slots, dtype=float)
    slots_per_day = DAY_MS // FRAGMENT_MS

    for day in range(number_of_days):
        if rng.random() >= spike_probability_per_day:
            continue

        start_slot = int(rng.integers(0, slots_per_day))
        duration_minutes = int(rng.integers(spike_minutes_min, spike_minutes_max + 1))
        duration_slots = max(1, math.ceil(duration_minutes / FRAGMENT_MINUTES))

        absolute_start = day * slots_per_day + start_slot
        absolute_end = min(absolute_start + duration_slots, number_of_slots)
        factors[absolute_start:absolute_end] = spike_arrival_multiplier

    return factors