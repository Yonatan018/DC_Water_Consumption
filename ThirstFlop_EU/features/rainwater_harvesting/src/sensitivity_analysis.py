#!/usr/bin/env python3
"""Full-factorial sensitivity analysis for the rainwater tank model.

Reads the same validated hourly rainfall proxy used by tank_simulation.py.
It evaluates 576 configurable combinations per city, varying:
    - roof area,
    - tank capacity,
    - collection efficiency,
    - daily non-potable water demand,
    - initial tank storage as a fraction of tank capacity.

The initial-storage factor tests sensitivity to the January 1 boundary
condition. It is not a meteorological warm-up; no 2022 weather year is used.

The model is vectorized across scenarios and advances through the 8,760
hourly rainfall intervals. Source rainfall inputs are not modified.
"""

from __future__ import annotations

import itertools
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

FEATURE_DIR = Path(__file__).resolve().parents[1]
if str(FEATURE_DIR) not in sys.path:
    sys.path.insert(0, str(FEATURE_DIR))

from config import (  # noqa: E402
    CITY_GRID_POINTS,
    COLLECTION_EFFICIENCY,
    DAILY_NON_POTABLE_DEMAND_L,
    EXPECTED_HOURS,
    HOURLY_RAINFALL_DIR,
    INITIAL_TANK_STORAGE_L,
    LITRES_PER_MM_PER_M2,
    NUMERIC_TOLERANCE,
    ROOF_AREA_M2,
    TABLES_DIR,
    TANK_CAPACITY_L,
    YEAR,
    SENSITIVITY_COLLECTION_EFFICIENCIES,
    SENSITIVITY_DAILY_DEMANDS_L,
    SENSITIVITY_INITIAL_STORAGE_FRACTIONS,
    SENSITIVITY_ROOF_AREAS_M2,
    SENSITIVITY_TANK_CAPACITIES_L,
)

from tank_simulation import load_and_validate_hourly_input  # noqa: E402


MASS_BALANCE_TOLERANCE_L = 1e-7


def build_scenario_grid() -> pd.DataFrame:
    """Create the full-factorial scenario table shared by all cities."""
    combinations = list(
        itertools.product(
            SENSITIVITY_ROOF_AREAS_M2,
            SENSITIVITY_TANK_CAPACITIES_L,
            SENSITIVITY_COLLECTION_EFFICIENCIES,
            SENSITIVITY_DAILY_DEMANDS_L,
            SENSITIVITY_INITIAL_STORAGE_FRACTIONS,
        )
    )

    records: list[dict[str, Any]] = []
    for number, (roof, capacity, efficiency, demand, initial_fraction) in enumerate(
        combinations, start=1
    ):
        initial_storage = float(capacity) * float(initial_fraction)
        is_reference = (
            np.isclose(roof, ROOF_AREA_M2)
            and np.isclose(capacity, TANK_CAPACITY_L)
            and np.isclose(efficiency, COLLECTION_EFFICIENCY)
            and np.isclose(demand, DAILY_NON_POTABLE_DEMAND_L)
            and np.isclose(initial_storage, INITIAL_TANK_STORAGE_L)
        )
        records.append(
            {
                "scenario_id": f"S{number:04d}",
                "roof_area_m2": float(roof),
                "tank_capacity_l": float(capacity),
                "collection_efficiency": float(efficiency),
                "daily_non_potable_demand_l": float(demand),
                "initial_storage_fraction_of_capacity": float(initial_fraction),
                "initial_tank_storage_l": initial_storage,
                "is_reference_baseline": bool(is_reference),
            }
        )

    scenarios = pd.DataFrame.from_records(records)
    if scenarios.empty:
        raise ValueError("Sensitivity scenario grid is empty")
    if scenarios["scenario_id"].duplicated().any():
        raise ValueError("Duplicate scenario IDs generated")
    return scenarios


def simulate_scenario_batch(
    city: str,
    rainfall_mm: np.ndarray,
    scenarios: pd.DataFrame,
) -> pd.DataFrame:
    """Advance all scenarios through the city's 8,760 rainfall intervals."""
    rainfall = np.asarray(rainfall_mm, dtype=np.float64)
    if rainfall.shape != (EXPECTED_HOURS,):
        raise ValueError(
            f"{city}: expected rainfall array shape ({EXPECTED_HOURS},), "
            f"received {rainfall.shape}"
        )
    if not np.isfinite(rainfall).all() or (rainfall < -NUMERIC_TOLERANCE).any():
        raise ValueError(f"{city}: rainfall input contains invalid values")
    rainfall = np.maximum(rainfall, 0.0)

    roofs = scenarios["roof_area_m2"].to_numpy(dtype=np.float64)
    capacities = scenarios["tank_capacity_l"].to_numpy(dtype=np.float64)
    efficiencies = scenarios["collection_efficiency"].to_numpy(dtype=np.float64)
    daily_demands = scenarios["daily_non_potable_demand_l"].to_numpy(dtype=np.float64)
    initial_storage = scenarios["initial_tank_storage_l"].to_numpy(dtype=np.float64)

    count = len(scenarios)
    storage = initial_storage.copy()
    maximum_storage = storage.copy()

    harvested_total = np.zeros(count, dtype=np.float64)
    demand_total = daily_demands * (EXPECTED_HOURS / 24.0)
    supplied_total = np.zeros(count, dtype=np.float64)
    overflow_total = np.zeros(count, dtype=np.float64)
    unmet_total = np.zeros(count, dtype=np.float64)

    hours_with_overflow = np.zeros(count, dtype=np.int32)
    hours_at_capacity_before_demand = np.zeros(count, dtype=np.int32)
    hours_empty_at_end = np.zeros(count, dtype=np.int32)
    hours_full_at_end = np.zeros(count, dtype=np.int32)
    days_with_overflow = np.zeros(count, dtype=np.int32)
    days_with_unmet_demand = np.zeros(count, dtype=np.int32)

    daily_unmet = np.zeros(count, dtype=np.float64)
    daily_overflow_hours = np.zeros(count, dtype=np.int32)
    maximum_interval_balance_error = np.zeros(count, dtype=np.float64)

    demand_per_hour = daily_demands / 24.0

    for hour_index, rain_value_mm in enumerate(rainfall):
        inflow = (
            rain_value_mm
            * roofs
            * efficiencies
            * LITRES_PER_MM_PER_M2
        )
        available_before_overflow = storage + inflow
        overflow = np.maximum(available_before_overflow - capacities, 0.0)
        storage_before_demand = np.minimum(available_before_overflow, capacities)

        full_before_demand = storage_before_demand >= capacities - NUMERIC_TOLERANCE
        supplied = np.minimum(storage_before_demand, demand_per_hour)
        unmet = demand_per_hour - supplied
        storage_end = storage_before_demand - supplied

        empty_at_end = storage_end <= NUMERIC_TOLERANCE
        full_at_end = storage_end >= capacities - NUMERIC_TOLERANCE
        overflow_occurred = overflow > NUMERIC_TOLERANCE

        balance_error = (
            storage + inflow - overflow - supplied - storage_end
        )
        maximum_interval_balance_error = np.maximum(
            maximum_interval_balance_error, np.abs(balance_error)
        )
        if np.any(np.abs(balance_error) > MASS_BALANCE_TOLERANCE_L):
            bad_index = int(np.argmax(np.abs(balance_error)))
            raise ArithmeticError(
                f"{city}: mass balance failed for scenario "
                f"{scenarios.iloc[bad_index]['scenario_id']} at hourly index "
                f"{hour_index}; error={balance_error[bad_index]:.12g} L"
            )

        harvested_total += inflow
        supplied_total += supplied
        overflow_total += overflow
        unmet_total += unmet

        hours_with_overflow += overflow_occurred
        hours_at_capacity_before_demand += full_before_demand
        hours_empty_at_end += empty_at_end
        hours_full_at_end += full_at_end

        daily_unmet += unmet
        daily_overflow_hours += overflow_occurred
        if (hour_index + 1) % 24 == 0:
            days_with_unmet_demand += daily_unmet > NUMERIC_TOLERANCE
            days_with_overflow += daily_overflow_hours > 0
            daily_unmet.fill(0.0)
            daily_overflow_hours.fill(0)

        storage = storage_end
        maximum_storage = np.maximum(maximum_storage, storage)

    annual_balance_error = (
        initial_storage
        + harvested_total
        - overflow_total
        - supplied_total
        - storage
    )
    if np.any(np.abs(annual_balance_error) > MASS_BALANCE_TOLERANCE_L):
        bad_index = int(np.argmax(np.abs(annual_balance_error)))
        raise ArithmeticError(
            f"{city}: annual mass balance failed for scenario "
            f"{scenarios.iloc[bad_index]['scenario_id']}; "
            f"error={annual_balance_error[bad_index]:.12g} L"
        )

    results = scenarios.copy()
    results.insert(0, "city", city)
    results.insert(1, "year", YEAR)
    results["annual_liquid_rainfall_proxy_mm"] = float(rainfall.sum())
    results["annual_harvested_inflow_l"] = harvested_total
    results["annual_water_demand_l"] = demand_total
    results["annual_rainwater_supplied_l"] = supplied_total
    results["annual_overflow_l"] = overflow_total
    results["annual_unmet_demand_l"] = unmet_total
    results["annual_demand_met_pct"] = np.where(
        demand_total > 0,
        100.0 * supplied_total / demand_total,
        np.nan,
    )
    results["overflow_as_pct_of_harvested_inflow"] = np.where(
        harvested_total > 0,
        100.0 * overflow_total / harvested_total,
        np.nan,
    )
    results["days_with_unmet_demand"] = days_with_unmet_demand
    results["days_with_overflow"] = days_with_overflow
    results["hours_with_overflow"] = hours_with_overflow
    results["hours_tank_at_capacity_before_demand"] = hours_at_capacity_before_demand
    results["hours_tank_empty_at_end"] = hours_empty_at_end
    results["hours_tank_full_at_end"] = hours_full_at_end
    results["maximum_tank_storage_l"] = maximum_storage
    results["final_tank_storage_l"] = storage
    results["maximum_absolute_interval_mass_balance_error_l"] = maximum_interval_balance_error
    results["annual_mass_balance_error_l"] = annual_balance_error
    results["initial_condition_note"] = (
        "Prescribed January 1 initial storage; no pre-2023 meteorological warm-up"
    )

    return results


def summarize_city_sensitivity(all_results: pd.DataFrame) -> pd.DataFrame:
    """Create a concise per-city range summary and reference-baseline row."""
    summary = (
        all_results.groupby("city", sort=True)
        .agg(
            scenarios_evaluated=("scenario_id", "count"),
            minimum_demand_met_pct=("annual_demand_met_pct", "min"),
            median_demand_met_pct=("annual_demand_met_pct", "median"),
            maximum_demand_met_pct=("annual_demand_met_pct", "max"),
            minimum_unmet_demand_l=("annual_unmet_demand_l", "min"),
            maximum_unmet_demand_l=("annual_unmet_demand_l", "max"),
            minimum_overflow_l=("annual_overflow_l", "min"),
            maximum_overflow_l=("annual_overflow_l", "max"),
            maximum_mass_balance_error_l=(
                "maximum_absolute_interval_mass_balance_error_l", "max"
            ),
        )
        .reset_index()
    )

    baseline = all_results.loc[all_results["is_reference_baseline"]].copy()
    if not baseline.empty:
        baseline_columns = [
            "city",
            "annual_demand_met_pct",
            "annual_rainwater_supplied_l",
            "annual_overflow_l",
            "annual_unmet_demand_l",
            "hours_with_overflow",
            "hours_tank_at_capacity_before_demand",
            "days_with_overflow",
        ]
        baseline = baseline[baseline_columns].rename(
            columns={
                "annual_demand_met_pct": "reference_baseline_demand_met_pct",
                "annual_rainwater_supplied_l": "reference_baseline_supplied_l",
                "annual_overflow_l": "reference_baseline_overflow_l",
                "annual_unmet_demand_l": "reference_baseline_unmet_l",
                "hours_with_overflow": "reference_baseline_hours_with_overflow",
                "hours_tank_at_capacity_before_demand": (
                    "reference_baseline_hours_at_capacity_before_demand"
                ),
                "days_with_overflow": "reference_baseline_days_with_overflow",
            }
        )
        summary = summary.merge(baseline, on="city", how="left", validate="one_to_one")

    return summary


def write_csv_safely(frame: pd.DataFrame, path: Path) -> None:
    """Write output atomically to avoid partial CSV files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, float_format="%.8f")
    temporary.replace(path)


def main() -> int:
    scenarios = build_scenario_grid()
    expected_scenarios = (
        len(SENSITIVITY_ROOF_AREAS_M2)
        * len(SENSITIVITY_TANK_CAPACITIES_L)
        * len(SENSITIVITY_COLLECTION_EFFICIENCIES)
        * len(SENSITIVITY_DAILY_DEMANDS_L)
        * len(SENSITIVITY_INITIAL_STORAGE_FRACTIONS)
    )
    if len(scenarios) != expected_scenarios:
        raise RuntimeError("Generated sensitivity grid has an unexpected size")

    print("\n" + "=" * 82)
    print(f"RAINWATER TANK SENSITIVITY ANALYSIS — {YEAR}")
    print("=" * 82)
    print(f"Cities:                         {len(CITY_GRID_POINTS)}")
    print(f"Scenarios per city:             {len(scenarios)}")
    print(f"Total city-scenario runs:       {len(CITY_GRID_POINTS) * len(scenarios)}")
    print(f"Roof areas (m²):                {SENSITIVITY_ROOF_AREAS_M2}")
    print(f"Tank capacities (L):            {SENSITIVITY_TANK_CAPACITIES_L}")
    print(f"Collection efficiencies:        {SENSITIVITY_COLLECTION_EFFICIENCIES}")
    print(f"Daily demands (L/day):           {SENSITIVITY_DAILY_DEMANDS_L}")
    print(f"Initial storage fractions:      {SENSITIVITY_INITIAL_STORAGE_FRACTIONS}")
    print("\nInitial storage is a boundary-condition sensitivity, not a warm-up.")
    print("All simulations use the same validated 2023 hourly rainfall per city.\n")

    all_city_results: list[pd.DataFrame] = []
    failures: list[dict[str, str]] = []

    for index, city in enumerate(CITY_GRID_POINTS, start=1):
        print(f"[{index}/{len(CITY_GRID_POINTS)}] {city.upper()}")
        try:
            hourly_input = load_and_validate_hourly_input(city)
            rainfall = hourly_input["rainfall_proxy_mm"].to_numpy(dtype=np.float64)
            results = simulate_scenario_batch(city, rainfall, scenarios)
            all_city_results.append(results)
            baseline_count = int(results["is_reference_baseline"].sum())
            print(
                f"  PASS | {len(results)} scenarios | "
                f"demand met range={results['annual_demand_met_pct'].min():.2f}%–"
                f"{results['annual_demand_met_pct'].max():.2f}% | "
                f"reference baseline rows={baseline_count}"
            )
        except Exception as exc:
            failures.append(
                {"city": city, "error": f"{type(exc).__name__}: {exc}"}
            )
            print(f"  FAIL | {type(exc).__name__}: {exc}")

    if not all_city_results:
        print("\nNo cities completed. No sensitivity outputs were written.")
        return 1

    combined = pd.concat(all_city_results, ignore_index=True)
    city_summary = summarize_city_sensitivity(combined)
    baseline_rows = combined.loc[combined["is_reference_baseline"]].copy()

    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    all_path = TABLES_DIR / f"tank_sensitivity_all_scenarios_{YEAR}.csv"
    summary_path = TABLES_DIR / f"tank_sensitivity_city_summary_{YEAR}.csv"
    baseline_path = TABLES_DIR / f"tank_sensitivity_reference_baseline_{YEAR}.csv"
    failures_path = TABLES_DIR / f"tank_sensitivity_failures_{YEAR}.csv"

    write_csv_safely(combined, all_path)
    write_csv_safely(city_summary, summary_path)
    write_csv_safely(baseline_rows, baseline_path)
    write_csv_safely(pd.DataFrame(failures, columns=["city", "error"]), failures_path)

    print("\n" + "=" * 82)
    print("SENSITIVITY ANALYSIS SUMMARY")
    print("=" * 82)
    print(f"Cities completed:              {len(all_city_results)}/{len(CITY_GRID_POINTS)}")
    print(f"Scenario rows written:         {len(combined)}")
    print(f"Reference baseline rows:       {len(baseline_rows)}")
    print(f"All scenarios:                 {all_path}")
    print(f"City summary:                  {summary_path}")
    print(f"Reference baseline:            {baseline_path}")
    print(f"Failure report:                {failures_path}")

    if failures:
        print("\nSome cities failed. Review the failure report.")
        return 1

    expected_rows = len(CITY_GRID_POINTS) * len(scenarios)
    if len(combined) != expected_rows:
        print(
            f"\nExpected {expected_rows} scenario rows but wrote {len(combined)}."
        )
        return 1

    if len(baseline_rows) != len(CITY_GRID_POINTS):
        print(
            "\nWARNING: The reference baseline was not represented exactly once "
            "for every city. Check the sensitivity grid and config.py values."
        )
        return 1

    print("\nALL SENSITIVITY SCENARIOS COMPLETED SUCCESSFULLY.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
