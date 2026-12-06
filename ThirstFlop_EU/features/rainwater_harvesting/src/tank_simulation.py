#!/usr/bin/env python3
"""Hourly rainwater tank simulation for nine European cities.

Inputs:
    data/processed/hourly/<city>_rainfall_hourly_2023.csv

Uses the processor's estimated_liquid_precipitation_mm field. This is a
modelled liquid/non-snow precipitation proxy (total precipitation minus
snowfall water equivalent), not a direct rain-only observation.

Baseline assumptions are defined in config.py. The simulation applies the
same hypothetical building and tank configuration to every city so that the
climatic locations can be compared on a like-for-like basis.

Hourly tank balance:
    inflow_l = rainfall_mm * roof_area_m2 * collection_efficiency
    available_l = storage_start_l + inflow_l
    overflow_l = max(available_l - tank_capacity_l, 0)
    storage_after_overflow_l = min(available_l, tank_capacity_l)
    supplied_l = min(storage_after_overflow_l, demand_l)
    unmet_demand_l = demand_l - supplied_l
    storage_end_l = storage_after_overflow_l - supplied_l

The script reads processed weather CSVs and writes simulation outputs. It reports
both tank fullness immediately before demand withdrawal and fullness at the end
of the interval, plus hours/days with overflow. It does not alter raw NetCDF data
or the processed rainfall inputs.
"""

from __future__ import annotations

import calendar
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Import config from the same feature directory as this script.
FEATURE_DIR = Path(__file__).resolve().parents[1]
if str(FEATURE_DIR) not in sys.path:
    sys.path.insert(0, str(FEATURE_DIR))

from config import (  # noqa: E402
    CITY_GRID_POINTS,
    COLLECTION_EFFICIENCY,
    DAILY_NON_POTABLE_DEMAND_L,
    EXPECTED_HOURS,
    HOURLY_DEMAND_PROFILE,
    HOURLY_RAINFALL_DIR,
    HOURLY_SIMULATION_DIR,
    INITIAL_TANK_STORAGE_L,
    LITRES_PER_MM_PER_M2,
    MONTHLY_SIMULATION_DIR,
    NUMERIC_TOLERANCE,
    RAINFALL_INPUT_COLUMN,
    ROOF_AREA_M2,
    TABLES_DIR,
    TANK_CAPACITY_L,
    YEAR,
    DAILY_SIMULATION_DIR,
)


REQUIRED_COLUMNS = {
    "city",
    "interval_start_utc",
    "interval_end_utc",
    "date_utc",
    "latitude",
    "longitude",
    RAINFALL_INPUT_COLUMN,
}


def validate_scenario() -> None:
    """Validate the configurable building and tank assumptions."""
    numeric_values = {
        "ROOF_AREA_M2": ROOF_AREA_M2,
        "TANK_CAPACITY_L": TANK_CAPACITY_L,
        "COLLECTION_EFFICIENCY": COLLECTION_EFFICIENCY,
        "DAILY_NON_POTABLE_DEMAND_L": DAILY_NON_POTABLE_DEMAND_L,
        "INITIAL_TANK_STORAGE_L": INITIAL_TANK_STORAGE_L,
    }

    for name, value in numeric_values.items():
        if not np.isfinite(value):
            raise ValueError(f"{name} must be finite; received {value!r}")

    if ROOF_AREA_M2 <= 0:
        raise ValueError("ROOF_AREA_M2 must be greater than zero")
    if TANK_CAPACITY_L <= 0:
        raise ValueError("TANK_CAPACITY_L must be greater than zero")
    if not 0 < COLLECTION_EFFICIENCY <= 1:
        raise ValueError("COLLECTION_EFFICIENCY must be in the interval (0, 1]")
    if DAILY_NON_POTABLE_DEMAND_L < 0:
        raise ValueError("DAILY_NON_POTABLE_DEMAND_L cannot be negative")
    if not 0 <= INITIAL_TANK_STORAGE_L <= TANK_CAPACITY_L:
        raise ValueError(
            "INITIAL_TANK_STORAGE_L must be between zero and tank capacity"
        )
    if HOURLY_DEMAND_PROFILE != "uniform":
        raise ValueError(
            "This version supports only HOURLY_DEMAND_PROFILE='uniform'"
        )


def expected_interval_starts() -> pd.DatetimeIndex:
    """Return the expected 8,760 UTC hourly interval-start timestamps."""
    return pd.date_range(
        start=f"{YEAR}-01-01T00:00:00Z",
        periods=EXPECTED_HOURS,
        freq="h",
    )


def load_and_validate_hourly_input(city: str) -> pd.DataFrame:
    """Load one city's processed hourly rainfall and validate its structure."""
    input_path = HOURLY_RAINFALL_DIR / f"{city}_rainfall_hourly_{YEAR}.csv"
    if not input_path.is_file():
        raise FileNotFoundError(f"Processed hourly rainfall file not found: {input_path}")

    frame = pd.read_csv(input_path)
    missing = REQUIRED_COLUMNS.difference(frame.columns)
    if missing:
        raise ValueError(
            f"{city}: input is missing required columns: {sorted(missing)}"
        )

    if len(frame) != EXPECTED_HOURS:
        raise ValueError(
            f"{city}: expected {EXPECTED_HOURS} hourly records, found {len(frame)}"
        )

    if set(frame["city"].astype(str).str.lower().unique()) != {city}:
        raise ValueError(f"{city}: unexpected city labels in the input CSV")

    starts = pd.to_datetime(frame["interval_start_utc"], utc=True, errors="raise")
    ends = pd.to_datetime(frame["interval_end_utc"], utc=True, errors="raise")
    expected_starts = expected_interval_starts()

    if not pd.DatetimeIndex(starts).equals(expected_starts):
        raise ValueError(
            f"{city}: interval starts do not exactly cover the 2023 UTC calendar"
        )

    if not (ends.reset_index(drop=True) == (starts + pd.Timedelta(hours=1)).reset_index(drop=True)).all():
        raise ValueError(f"{city}: each interval must end exactly one hour after it starts")

    rainfall = pd.to_numeric(frame[RAINFALL_INPUT_COLUMN], errors="coerce")
    if not np.isfinite(rainfall.to_numpy(dtype=float)).all():
        raise ValueError(f"{city}: rainfall proxy contains missing/non-finite values")
    if (rainfall < -NUMERIC_TOLERANCE).any():
        raise ValueError(f"{city}: rainfall proxy contains negative values")

    latitude = pd.to_numeric(frame["latitude"], errors="coerce")
    longitude = pd.to_numeric(frame["longitude"], errors="coerce")
    if latitude.isna().any() or longitude.isna().any():
        raise ValueError(f"{city}: latitude/longitude contains invalid values")
    if latitude.nunique() != 1 or longitude.nunique() != 1:
        raise ValueError(f"{city}: expected exactly one grid coordinate pair")

    expected_lat, expected_lon = CITY_GRID_POINTS[city]
    actual_lat = float(latitude.iloc[0])
    actual_lon = float(longitude.iloc[0])
    if not np.isclose(actual_lat, expected_lat, atol=1e-6, rtol=0):
        raise ValueError(
            f"{city}: latitude mismatch; expected {expected_lat}, found {actual_lat}"
        )
    if not np.isclose(actual_lon, expected_lon, atol=1e-6, rtol=0):
        raise ValueError(
            f"{city}: longitude mismatch; expected {expected_lon}, found {actual_lon}"
        )

    result = frame.copy()
    result["interval_start_utc"] = starts
    result["interval_end_utc"] = ends
    result["date_utc"] = starts.dt.strftime("%Y-%m-%d")
    result["rainfall_proxy_mm"] = np.maximum(rainfall.to_numpy(dtype=float), 0.0)
    result["latitude"] = actual_lat
    result["longitude"] = actual_lon
    return result


def simulate_hourly_tank(hourly_input: pd.DataFrame) -> pd.DataFrame:
    """Simulate one tank hour-by-hour, preserving storage across intervals."""
    hourly_demand_l = DAILY_NON_POTABLE_DEMAND_L / 24.0
    storage_start_l = float(INITIAL_TANK_STORAGE_L)
    records: list[dict[str, Any]] = []

    for row in hourly_input.itertuples(index=False):
        rainfall_mm = float(getattr(row, "rainfall_proxy_mm"))
        inflow_l = (
            rainfall_mm
            * ROOF_AREA_M2
            * COLLECTION_EFFICIENCY
            * LITRES_PER_MM_PER_M2
        )

        available_l = storage_start_l + inflow_l
        overflow_l = max(available_l - TANK_CAPACITY_L, 0.0)
        storage_after_overflow_l = min(available_l, TANK_CAPACITY_L)

        supplied_l = min(storage_after_overflow_l, hourly_demand_l)
        unmet_l = hourly_demand_l - supplied_l
        storage_end_l = storage_after_overflow_l - supplied_l

        # Guard against floating-point noise and enforce physical bounds.
        if storage_end_l < 0 and abs(storage_end_l) <= NUMERIC_TOLERANCE:
            storage_end_l = 0.0
        if storage_end_l > TANK_CAPACITY_L and storage_end_l - TANK_CAPACITY_L <= NUMERIC_TOLERANCE:
            storage_end_l = TANK_CAPACITY_L
        if storage_end_l < -NUMERIC_TOLERANCE or storage_end_l > TANK_CAPACITY_L + NUMERIC_TOLERANCE:
            raise ArithmeticError("Tank storage escaped its physical bounds")

        mass_balance_error_l = (
            storage_start_l + inflow_l - overflow_l - supplied_l - storage_end_l
        )
        if abs(mass_balance_error_l) > 1e-7:
            raise ArithmeticError(
                f"Tank mass balance failed at {row.interval_start_utc}: "
                f"error={mass_balance_error_l} L"
            )

        records.append(
            {
                "city": row.city,
                "interval_start_utc": row.interval_start_utc,
                "interval_end_utc": row.interval_end_utc,
                "date_utc": row.date_utc,
                "latitude": row.latitude,
                "longitude": row.longitude,
                "rainfall_proxy_mm": rainfall_mm,
                "roof_area_m2": ROOF_AREA_M2,
                "collection_efficiency": COLLECTION_EFFICIENCY,
                "harvested_inflow_l": inflow_l,
                "tank_storage_start_l": storage_start_l,
                "water_demand_l": hourly_demand_l,
                "available_before_overflow_l": available_l,
                "overflow_l": overflow_l,
                "storage_after_overflow_l": storage_after_overflow_l,
                # Capacity is evaluated immediately after inflow/overflow,
                # before the hourly demand is withdrawn.
                "tank_at_capacity_before_demand": (
                    storage_after_overflow_l >= TANK_CAPACITY_L - NUMERIC_TOLERANCE
                ),
                "hour_with_overflow": overflow_l > NUMERIC_TOLERANCE,
                "rainwater_supplied_l": supplied_l,
                "unmet_demand_l": unmet_l,
                "tank_storage_end_l": storage_end_l,
                "tank_empty_at_end": storage_end_l <= NUMERIC_TOLERANCE,
                "tank_full_at_end": storage_end_l >= TANK_CAPACITY_L - NUMERIC_TOLERANCE,
                "mass_balance_error_l": mass_balance_error_l,
            }
        )

        storage_start_l = storage_end_l

    result = pd.DataFrame.from_records(records)
    if len(result) != EXPECTED_HOURS:
        raise ValueError(f"Simulation produced {len(result)} records, expected {EXPECTED_HOURS}")
    return result


def aggregate_daily(hourly: pd.DataFrame) -> pd.DataFrame:
    """Aggregate hourly simulation outputs into 365 daily rows."""
    daily = (
        hourly.groupby("date_utc", sort=True)
        .agg(
            city=("city", "first"),
            rainfall_proxy_mm=("rainfall_proxy_mm", "sum"),
            harvested_inflow_l=("harvested_inflow_l", "sum"),
            water_demand_l=("water_demand_l", "sum"),
            rainwater_supplied_l=("rainwater_supplied_l", "sum"),
            overflow_l=("overflow_l", "sum"),
            unmet_demand_l=("unmet_demand_l", "sum"),
            storage_start_l=("tank_storage_start_l", "first"),
            storage_end_l=("tank_storage_end_l", "last"),
            minimum_storage_l=("tank_storage_end_l", "min"),
            maximum_storage_l=("tank_storage_end_l", "max"),
            hours_tank_empty=("tank_empty_at_end", "sum"),
            hours_tank_full_at_end=("tank_full_at_end", "sum"),
            hours_tank_at_capacity_before_demand=("tank_at_capacity_before_demand", "sum"),
            hours_with_overflow=("hour_with_overflow", "sum"),
            maximum_mass_balance_error_l=("mass_balance_error_l", lambda s: float(np.max(np.abs(s)))),
        )
        .reset_index()
    )
    daily["water_demand_met_pct"] = np.where(
        daily["water_demand_l"] > 0,
        100.0 * daily["rainwater_supplied_l"] / daily["water_demand_l"],
        np.nan,
    )
    return daily


def aggregate_monthly(daily: pd.DataFrame) -> pd.DataFrame:
    """Aggregate daily results into twelve calendar months."""
    dates = pd.to_datetime(daily["date_utc"], utc=True)
    source = daily.copy()
    source["year"] = dates.dt.year
    source["month"] = dates.dt.month

    monthly = (
        source.groupby(["year", "month"], sort=True)
        .agg(
            city=("city", "first"),
            rainfall_proxy_mm=("rainfall_proxy_mm", "sum"),
            harvested_inflow_l=("harvested_inflow_l", "sum"),
            water_demand_l=("water_demand_l", "sum"),
            rainwater_supplied_l=("rainwater_supplied_l", "sum"),
            overflow_l=("overflow_l", "sum"),
            unmet_demand_l=("unmet_demand_l", "sum"),
            storage_start_l=("storage_start_l", "first"),
            storage_end_l=("storage_end_l", "last"),
            minimum_storage_l=("minimum_storage_l", "min"),
            maximum_storage_l=("maximum_storage_l", "max"),
            days_with_unmet_demand=("unmet_demand_l", lambda s: int((s > NUMERIC_TOLERANCE).sum())),
            hours_tank_empty=("hours_tank_empty", "sum"),
            hours_tank_full_at_end=("hours_tank_full_at_end", "sum"),
            hours_tank_at_capacity_before_demand=(
                "hours_tank_at_capacity_before_demand", "sum"
            ),
            hours_with_overflow=("hours_with_overflow", "sum"),
            days_with_overflow=("hours_with_overflow", lambda s: int((s > 0).sum())),
        )
        .reset_index()
    )
    monthly.insert(2, "month_name", monthly["month"].map(lambda value: calendar.month_name[int(value)]))
    monthly["water_demand_met_pct"] = np.where(
        monthly["water_demand_l"] > 0,
        100.0 * monthly["rainwater_supplied_l"] / monthly["water_demand_l"],
        np.nan,
    )
    return monthly


def build_annual_summary(city: str, hourly: pd.DataFrame, daily: pd.DataFrame) -> dict[str, Any]:
    """Summarize annual collection, use, overflow, reliability and water balance."""
    total_demand = float(hourly["water_demand_l"].sum())
    supplied = float(hourly["rainwater_supplied_l"].sum())
    unmet = float(hourly["unmet_demand_l"].sum())
    return {
        "city": city,
        "year": YEAR,
        "roof_area_m2": ROOF_AREA_M2,
        "tank_capacity_l": TANK_CAPACITY_L,
        "collection_efficiency": COLLECTION_EFFICIENCY,
        "daily_non_potable_demand_l": DAILY_NON_POTABLE_DEMAND_L,
        "initial_tank_storage_l": INITIAL_TANK_STORAGE_L,
        "initial_condition_note": (
            "Prescribed January 1 initial storage; no pre-2023 meteorological warm-up"
        ),
        "annual_rainfall_proxy_mm": float(hourly["rainfall_proxy_mm"].sum()),
        "annual_harvested_inflow_l": float(hourly["harvested_inflow_l"].sum()),
        "annual_water_demand_l": total_demand,
        "annual_rainwater_supplied_l": supplied,
        "annual_overflow_l": float(hourly["overflow_l"].sum()),
        "annual_unmet_demand_l": unmet,
        "annual_demand_met_pct": 100.0 * supplied / total_demand if total_demand else np.nan,
        "days_with_unmet_demand": int((daily["unmet_demand_l"] > NUMERIC_TOLERANCE).sum()),
        "days_with_overflow": int((daily["overflow_l"] > NUMERIC_TOLERANCE).sum()),
        "hours_with_overflow": int(hourly["hour_with_overflow"].sum()),
        "hours_tank_at_capacity_before_demand": int(
            hourly["tank_at_capacity_before_demand"].sum()
        ),
        "hours_tank_empty_at_end": int(hourly["tank_empty_at_end"].sum()),
        "hours_tank_full_at_end": int(hourly["tank_full_at_end"].sum()),
        "maximum_tank_storage_l": float(hourly["tank_storage_end_l"].max()),
        "final_tank_storage_l": float(hourly["tank_storage_end_l"].iloc[-1]),
        "maximum_absolute_mass_balance_error_l": float(hourly["mass_balance_error_l"].abs().max()),
        "rainfall_input_definition": RAINFALL_INPUT_COLUMN,
        "rainfall_input_note": "Derived liquid/non-snow precipitation proxy; not a direct rain-only observation.",
        "demand_profile": HOURLY_DEMAND_PROFILE,
        "status": "PASS",
    }


def write_csv_safely(frame: pd.DataFrame, path: Path) -> None:
    """Write CSV atomically so an interrupted run does not leave a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, float_format="%.8f")
    temporary.replace(path)


def run_city(city: str) -> tuple[dict[str, Any], pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load inputs, run tank model, aggregate, save one city's outputs."""
    source = load_and_validate_hourly_input(city)
    hourly = simulate_hourly_tank(source)
    daily = aggregate_daily(hourly)
    monthly = aggregate_monthly(daily)

    if len(daily) != 365 or len(monthly) != 12:
        raise ValueError(
            f"{city}: expected 365 daily and 12 monthly results; "
            f"got {len(daily)} and {len(monthly)}"
        )

    summary = build_annual_summary(city, hourly, daily)

    write_csv_safely(
        hourly,
        HOURLY_SIMULATION_DIR / f"{city}_tank_simulation_hourly_{YEAR}.csv",
    )
    write_csv_safely(
        daily,
        DAILY_SIMULATION_DIR / f"{city}_tank_simulation_daily_{YEAR}.csv",
    )
    write_csv_safely(
        monthly,
        MONTHLY_SIMULATION_DIR / f"{city}_tank_simulation_monthly_{YEAR}.csv",
    )
    return summary, hourly, daily, monthly


def main() -> int:
    validate_scenario()

    print("\n" + "=" * 82)
    print(f"RAINWATER TANK SIMULATION — {YEAR}")
    print("=" * 82)
    print(f"Roof area:                  {ROOF_AREA_M2:.2f} m²")
    print(f"Tank capacity:              {TANK_CAPACITY_L:.2f} L")
    print(f"Collection efficiency:      {COLLECTION_EFFICIENCY:.2%}")
    print(f"Daily non-potable demand:   {DAILY_NON_POTABLE_DEMAND_L:.2f} L/day")
    print(f"Initial tank storage:       {INITIAL_TANK_STORAGE_L:.2f} L")
    print("Hourly demand profile:      uniform across 24 hours")
    print(f"Cities:                     {len(CITY_GRID_POINTS)}")
    print("\nNote: all building/tank values are illustrative baseline assumptions.")
    print("Rain input is an estimated liquid/non-snow precipitation proxy.\n")

    for directory in (
        HOURLY_SIMULATION_DIR,
        DAILY_SIMULATION_DIR,
        MONTHLY_SIMULATION_DIR,
        TABLES_DIR,
    ):
        directory.mkdir(parents=True, exist_ok=True)

    successful: list[dict[str, Any]] = []
    run_records: list[dict[str, Any]] = []

    for index, city in enumerate(CITY_GRID_POINTS, start=1):
        print(f"[{index}/{len(CITY_GRID_POINTS)}] {city.upper()}")
        try:
            summary, hourly, daily, monthly = run_city(city)
            successful.append(summary)
            run_records.append(
                {
                    "city": city,
                    "status": "PASS",
                    "hourly_records": len(hourly),
                    "daily_records": len(daily),
                    "monthly_records": len(monthly),
                    "annual_rainwater_supplied_l": summary["annual_rainwater_supplied_l"],
                    "annual_overflow_l": summary["annual_overflow_l"],
                    "annual_unmet_demand_l": summary["annual_unmet_demand_l"],
                    "hours_with_overflow": summary["hours_with_overflow"],
                    "hours_tank_at_capacity_before_demand": summary[
                        "hours_tank_at_capacity_before_demand"
                    ],
                    "days_with_overflow": summary["days_with_overflow"],
                    "error": "",
                }
            )
            print(
                f"  PASS | supplied={summary['annual_rainwater_supplied_l']:.2f} L | "
                f"overflow={summary['annual_overflow_l']:.2f} L | "
                f"unmet={summary['annual_unmet_demand_l']:.2f} L | "
                f"demand met={summary['annual_demand_met_pct']:.2f}%"
            )
        except Exception as exc:
            run_records.append(
                {
                    "city": city,
                    "status": "FAIL",
                    "hourly_records": 0,
                    "daily_records": 0,
                    "monthly_records": 0,
                    "annual_rainwater_supplied_l": np.nan,
                    "annual_overflow_l": np.nan,
                    "annual_unmet_demand_l": np.nan,
                    "hours_with_overflow": np.nan,
                    "hours_tank_at_capacity_before_demand": np.nan,
                    "days_with_overflow": np.nan,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            print(f"  FAIL | {type(exc).__name__}: {exc}")

    if successful:
        write_csv_safely(
            pd.DataFrame(successful),
            TABLES_DIR / f"tank_simulation_annual_summary_{YEAR}.csv",
        )

    write_csv_safely(
        pd.DataFrame(run_records),
        TABLES_DIR / f"tank_simulation_run_report_{YEAR}.csv",
    )

    print("\n" + "=" * 82)
    print("SIMULATION SUMMARY")
    print("=" * 82)
    print(f"Cities processed successfully: {len(successful)}/{len(CITY_GRID_POINTS)}")
    print(f"Cities failed:                 {len(CITY_GRID_POINTS) - len(successful)}")
    print(f"Hourly outputs:                {HOURLY_SIMULATION_DIR}")
    print(f"Daily outputs:                 {DAILY_SIMULATION_DIR}")
    print(f"Monthly outputs:               {MONTHLY_SIMULATION_DIR}")
    print(f"Annual summary:                {TABLES_DIR / f'tank_simulation_annual_summary_{YEAR}.csv'}")
    print(f"Run report:                    {TABLES_DIR / f'tank_simulation_run_report_{YEAR}.csv'}")

    if len(successful) == len(CITY_GRID_POINTS):
        print("\nALL NINE CITY SIMULATIONS COMPLETED SUCCESSFULLY.")
        return 0

    print("\nSome city simulations failed. Review the run report before proceeding.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

