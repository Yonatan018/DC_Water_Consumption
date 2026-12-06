#!/usr/bin/env python3
"""Select and compare tested rainwater-tank configurations for each city.

This script does NOT rerun the hourly tank simulations. It reads the existing
full-factorial sensitivity results and filters to a fair, clearly defined
reference operating case:
    - year: configured YEAR (2023)
    - daily non-potable demand: 100 L/day
    - collection efficiency: 80%
    - initial tank storage: 0% (empty at the start of 1 January)

For each city it evaluates 90%, 95%, and 99% annual demand-satisfaction
thresholds. It reports both roof-first and tank-first selections because roof
area and tank volume have different units and cannot be called a single
"smallest" design without a cost or land-use objective.

The Pareto frontier contains feasible roof-area/tank-capacity combinations
that are not dominated on both dimensions. These are engineering trade-offs,
not economic optima.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


# Make feature-level config.py importable when this script is run directly.
FEATURE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FEATURE_DIR))

from config import CITY_GRID_POINTS, TABLES_DIR, YEAR  # noqa: E402


# ---------------------------------------------------------------------------
# User-adjustable design-study settings
# ---------------------------------------------------------------------------
OPTIMIZATION_DAILY_DEMAND_L = 100.0
OPTIMIZATION_COLLECTION_EFFICIENCY = 0.80
OPTIMIZATION_INITIAL_STORAGE_FRACTION = 0.0
TARGET_DEMAND_MET_PCT = (90.0, 95.0, 99.0)

NUMERIC_MATCH_TOL = 1e-8
MASS_BALANCE_TOL_L = 1e-6

REQUIRED_COLUMNS = {
    "city",
    "year",
    "scenario_id",
    "roof_area_m2",
    "tank_capacity_l",
    "collection_efficiency",
    "daily_non_potable_demand_l",
    "initial_storage_fraction_of_capacity",
    "initial_tank_storage_l",
    "is_reference_baseline",
    "annual_harvested_inflow_l",
    "annual_water_demand_l",
    "annual_rainwater_supplied_l",
    "annual_overflow_l",
    "annual_unmet_demand_l",
    "annual_demand_met_pct",
    "days_with_unmet_demand",
    "days_with_overflow",
    "hours_with_overflow",
    "hours_tank_at_capacity_before_demand",
    "hours_tank_empty_at_end",
    "hours_tank_full_at_end",
    "maximum_tank_storage_l",
    "final_tank_storage_l",
    "maximum_absolute_interval_mass_balance_error_l",
    "annual_mass_balance_error_l",
}

DESIGN_COLUMNS = [
    "roof_area_m2",
    "tank_capacity_l",
    "collection_efficiency",
    "daily_non_potable_demand_l",
    "initial_storage_fraction_of_capacity",
    "initial_tank_storage_l",
]

METRIC_COLUMNS = [
    "annual_demand_met_pct",
    "annual_rainwater_supplied_l",
    "annual_unmet_demand_l",
    "annual_overflow_l",
    "annual_harvested_inflow_l",
    "overflow_as_pct_of_harvested_inflow",
    "days_with_unmet_demand",
    "days_with_overflow",
    "hours_with_overflow",
    "hours_tank_at_capacity_before_demand",
    "hours_tank_empty_at_end",
    "hours_tank_full_at_end",
    "maximum_tank_storage_l",
    "final_tank_storage_l",
    "maximum_absolute_interval_mass_balance_error_l",
    "annual_mass_balance_error_l",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find tested tank/roof configurations meeting demand-satisfaction targets."
    )
    parser.add_argument(
        "--input-csv",
        type=Path,
        default=TABLES_DIR / f"tank_sensitivity_all_scenarios_{YEAR}.csv",
        help="Full sensitivity-analysis CSV (default: project results/tables).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=TABLES_DIR,
        help="Directory for optimization CSV outputs (default: project results/tables).",
    )
    return parser.parse_args()


def require_columns(frame: pd.DataFrame) -> None:
    missing = sorted(REQUIRED_COLUMNS.difference(frame.columns))
    if missing:
        raise ValueError(
            "Sensitivity CSV is missing required columns: " + ", ".join(missing)
        )


def select_reference_case(frame: pd.DataFrame) -> pd.DataFrame:
    """Keep the chosen common demand, efficiency and empty-tank condition."""
    mask = (
        np.isclose(
            pd.to_numeric(frame["daily_non_potable_demand_l"], errors="coerce"),
            OPTIMIZATION_DAILY_DEMAND_L,
            rtol=0.0,
            atol=NUMERIC_MATCH_TOL,
        )
        & np.isclose(
            pd.to_numeric(frame["collection_efficiency"], errors="coerce"),
            OPTIMIZATION_COLLECTION_EFFICIENCY,
            rtol=0.0,
            atol=NUMERIC_MATCH_TOL,
        )
        & np.isclose(
            pd.to_numeric(frame["initial_storage_fraction_of_capacity"], errors="coerce"),
            OPTIMIZATION_INITIAL_STORAGE_FRACTION,
            rtol=0.0,
            atol=NUMERIC_MATCH_TOL,
        )
    )
    selected = frame.loc[mask].copy()
    if selected.empty:
        raise ValueError(
            "No sensitivity rows match the optimizer's reference case: "
            f"demand={OPTIMIZATION_DAILY_DEMAND_L} L/day, "
            f"efficiency={OPTIMIZATION_COLLECTION_EFFICIENCY:.0%}, "
            f"initial storage={OPTIMIZATION_INITIAL_STORAGE_FRACTION:.0%}."
        )

    expected_cities = set(CITY_GRID_POINTS)
    actual_cities = set(selected["city"].astype(str).str.lower())
    missing_cities = sorted(expected_cities - actual_cities)
    unexpected_cities = sorted(actual_cities - expected_cities)
    if missing_cities or unexpected_cities:
        raise ValueError(
            f"City mismatch. Missing={missing_cities}; unexpected={unexpected_cities}"
        )

    # Each city should have one row for each of the 4 x 4 tested designs.
    for city in sorted(expected_cities):
        city_rows = selected[selected["city"].str.lower() == city]
        if len(city_rows) != 16:
            raise ValueError(
                f"Expected 16 roof/tank combinations for {city}; found {len(city_rows)}."
            )
        if city_rows.duplicated(["roof_area_m2", "tank_capacity_l"]).any():
            raise ValueError(f"Duplicate roof/tank combinations found for {city}.")

    return selected


def validate_reference_rows(frame: pd.DataFrame) -> None:
    """Check physical metric ranges and the recorded mass-balance diagnostics."""
    numeric_cols = [
        "roof_area_m2",
        "tank_capacity_l",
        "annual_water_demand_l",
        "annual_rainwater_supplied_l",
        "annual_unmet_demand_l",
        "annual_overflow_l",
        "annual_demand_met_pct",
        "maximum_absolute_interval_mass_balance_error_l",
        "annual_mass_balance_error_l",
    ]
    for column in numeric_cols:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
        if not np.isfinite(frame[column].to_numpy(dtype=float)).all():
            raise ValueError(f"Non-finite values found in {column}.")

    if ((frame["annual_demand_met_pct"] < -NUMERIC_MATCH_TOL) | (frame["annual_demand_met_pct"] > 100.0 + NUMERIC_MATCH_TOL)).any():
        raise ValueError("Demand-satisfaction percentages fall outside 0–100%.")

    for column in ("annual_unmet_demand_l", "annual_rainwater_supplied_l", "annual_overflow_l"):
        if (frame[column] < -NUMERIC_MATCH_TOL).any():
            raise ValueError(f"Negative values found in {column}.")

    if (frame["maximum_absolute_interval_mass_balance_error_l"] > MASS_BALANCE_TOL_L).any():
        raise ValueError("At least one scenario exceeds the interval mass-balance tolerance.")
    if (frame["annual_mass_balance_error_l"].abs() > MASS_BALANCE_TOL_L).any():
        raise ValueError("At least one scenario exceeds the annual mass-balance tolerance.")

    expected_demand = OPTIMIZATION_DAILY_DEMAND_L * 365.0
    if not np.allclose(frame["annual_water_demand_l"], expected_demand, rtol=0.0, atol=1e-6):
        raise ValueError(
            f"Expected annual demand {expected_demand} L for every row in the selected case."
        )


def row_to_dict(row: pd.Series, prefix: str = "") -> dict:
    """Extract selected design and performance fields with an optional prefix."""
    fields = DESIGN_COLUMNS + METRIC_COLUMNS
    result = {}
    for column in fields:
        if column in row.index:
            result[f"{prefix}{column}"] = row[column]
    result[f"{prefix}scenario_id"] = row.get("scenario_id", "")
    return result


def pareto_frontier(feasible: pd.DataFrame) -> pd.DataFrame:
    """Return feasible designs not dominated on roof area and tank capacity.

    A design is dominated if another feasible design uses no more roof area
    AND no more tank capacity, with at least one strict improvement.
    """
    if feasible.empty:
        return feasible.copy()

    unique = feasible.drop_duplicates(["roof_area_m2", "tank_capacity_l"]).copy()
    keep_indices: list[int] = []
    for idx, row in unique.iterrows():
        dominates = (
            (unique["roof_area_m2"] <= row["roof_area_m2"] + NUMERIC_MATCH_TOL)
            & (unique["tank_capacity_l"] <= row["tank_capacity_l"] + NUMERIC_MATCH_TOL)
            & (
                (unique["roof_area_m2"] < row["roof_area_m2"] - NUMERIC_MATCH_TOL)
                | (unique["tank_capacity_l"] < row["tank_capacity_l"] - NUMERIC_MATCH_TOL)
            )
        )
        if not dominates.any():
            keep_indices.append(idx)

    return unique.loc[keep_indices].sort_values(
        ["roof_area_m2", "tank_capacity_l"]
    ).copy()


def choose_roof_first(feasible: pd.DataFrame) -> pd.Series:
    """Prioritise the smallest roof area, then the smallest tank."""
    return feasible.sort_values(
        ["roof_area_m2", "tank_capacity_l", "annual_overflow_l", "annual_unmet_demand_l", "annual_demand_met_pct"],
        ascending=[True, True, True, True, False],
        kind="mergesort",
    ).iloc[0]


def choose_tank_first(feasible: pd.DataFrame) -> pd.Series:
    """Prioritise the smallest tank, then the smallest roof area."""
    return feasible.sort_values(
        ["tank_capacity_l", "roof_area_m2", "annual_overflow_l", "annual_unmet_demand_l", "annual_demand_met_pct"],
        ascending=[True, True, True, True, False],
        kind="mergesort",
    ).iloc[0]


def build_outputs(selected: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    summaries: list[dict] = []
    feasible_rows: list[pd.DataFrame] = []
    frontier_rows: list[pd.DataFrame] = []
    city_95_rows: list[dict] = []

    for city in CITY_GRID_POINTS:
        city_frame = selected[selected["city"].str.lower() == city].copy()
        city_frame = city_frame.sort_values(["roof_area_m2", "tank_capacity_l"])

        baseline_rows = city_frame[
            np.isclose(city_frame["roof_area_m2"], 100.0)
            & np.isclose(city_frame["tank_capacity_l"], 5000.0)
            & city_frame["is_reference_baseline"].astype(bool)
        ]
        if len(baseline_rows) != 1:
            raise ValueError(f"Expected exactly one reference baseline row for {city}.")
        baseline = baseline_rows.iloc[0]

        for target in TARGET_DEMAND_MET_PCT:
            feasible = city_frame[
                city_frame["annual_demand_met_pct"] >= target - NUMERIC_MATCH_TOL
            ].copy()
            best = city_frame.sort_values(
                ["annual_demand_met_pct", "roof_area_m2", "tank_capacity_l"],
                ascending=[False, True, True],
                kind="mergesort",
            ).iloc[0]

            summary = {
                "city": city,
                "year": YEAR,
                "target_demand_met_pct": target,
                "reference_case_daily_demand_l": OPTIMIZATION_DAILY_DEMAND_L,
                "reference_case_collection_efficiency": OPTIMIZATION_COLLECTION_EFFICIENCY,
                "reference_case_initial_storage_fraction": OPTIMIZATION_INITIAL_STORAGE_FRACTION,
                "tested_designs": len(city_frame),
                "feasible_design_count": len(feasible),
                "target_status": "TARGET_MET" if not feasible.empty else "TARGET_NOT_MET_WITHIN_TESTED_GRID",
                "best_tested_demand_met_pct": best["annual_demand_met_pct"],
                "best_tested_roof_area_m2": best["roof_area_m2"],
                "best_tested_tank_capacity_l": best["tank_capacity_l"],
                "reference_baseline_demand_met_pct": baseline["annual_demand_met_pct"],
                "reference_baseline_overflow_l": baseline["annual_overflow_l"],
                "reference_baseline_unmet_demand_l": baseline["annual_unmet_demand_l"],
            }

            if not feasible.empty:
                roof_first = choose_roof_first(feasible)
                tank_first = choose_tank_first(feasible)
                summary.update(row_to_dict(roof_first, "roof_first_"))
                summary.update(row_to_dict(tank_first, "tank_first_"))

                options = feasible.copy()
                options.insert(0, "target_demand_met_pct", target)
                feasible_rows.append(options)

                frontier = pareto_frontier(feasible)
                if not frontier.empty:
                    frontier.insert(0, "target_demand_met_pct", target)
                    frontier_rows.append(frontier)

                if target == 95.0:
                    city_95_rows.append({
                        "city": city,
                        "year": YEAR,
                        "target_demand_met_pct": target,
                        "target_status": "TARGET_MET",
                        "selected_roof_area_m2_min_roof_first": roof_first["roof_area_m2"],
                        "selected_tank_capacity_l_min_roof_first": roof_first["tank_capacity_l"],
                        "achieved_demand_met_pct_min_roof_first": roof_first["annual_demand_met_pct"],
                        "annual_overflow_l_min_roof_first": roof_first["annual_overflow_l"],
                        "annual_unmet_demand_l_min_roof_first": roof_first["annual_unmet_demand_l"],
                        "selected_roof_area_m2_min_tank_first": tank_first["roof_area_m2"],
                        "selected_tank_capacity_l_min_tank_first": tank_first["tank_capacity_l"],
                        "achieved_demand_met_pct_min_tank_first": tank_first["annual_demand_met_pct"],
                        "annual_overflow_l_min_tank_first": tank_first["annual_overflow_l"],
                        "annual_unmet_demand_l_min_tank_first": tank_first["annual_unmet_demand_l"],
                        "pareto_design_count": len(frontier),
                    })
            else:
                if target == 95.0:
                    city_95_rows.append({
                        "city": city,
                        "year": YEAR,
                        "target_demand_met_pct": target,
                        "target_status": "TARGET_NOT_MET_WITHIN_TESTED_GRID",
                        "best_tested_demand_met_pct": best["annual_demand_met_pct"],
                        "best_tested_roof_area_m2": best["roof_area_m2"],
                        "best_tested_tank_capacity_l": best["tank_capacity_l"],
                    })

            summaries.append(summary)

    summary_frame = pd.DataFrame(summaries)
    feasible_frame = (
        pd.concat(feasible_rows, ignore_index=True)
        if feasible_rows else pd.DataFrame()
    )
    frontier_frame = (
        pd.concat(frontier_rows, ignore_index=True)
        if frontier_rows else pd.DataFrame()
    )
    city_95_frame = pd.DataFrame(city_95_rows)

    return summary_frame, feasible_frame, frontier_frame, city_95_frame


def write_csv(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary_path, index=False, float_format="%.8f")
    temporary_path.replace(path)


def main() -> int:
    args = parse_args()
    input_path = args.input_csv.resolve()
    output_dir = args.output_dir.resolve()

    if not input_path.is_file():
        raise FileNotFoundError(
            f"Sensitivity results not found: {input_path}\n"
            "Run sensitivity_analysis.py first or pass --input-csv."
        )

    print("\n" + "=" * 84)
    print(f"RAINWATER TANK CONFIGURATION OPTIMIZATION — {YEAR}")
    print("=" * 84)
    print(f"Input: {input_path}")
    print(f"Output: {output_dir}")
    print(f"Demand: {OPTIMIZATION_DAILY_DEMAND_L:.1f} L/day")
    print(f"Collection efficiency: {OPTIMIZATION_COLLECTION_EFFICIENCY:.0%}")
    print(f"Initial storage: {OPTIMIZATION_INITIAL_STORAGE_FRACTION:.0%}")
    print(f"Targets: {TARGET_DEMAND_MET_PCT}%")
    print("Selection criteria: roof-first and tank-first alternatives")

    frame = pd.read_csv(input_path)
    require_columns(frame)
    frame["city"] = frame["city"].astype(str).str.lower().str.strip()
    frame = frame.loc[frame["year"] == YEAR].copy()
    if frame.empty:
        raise ValueError(f"No rows found for configured year {YEAR}.")

    selected = select_reference_case(frame)
    validate_reference_rows(selected)

    summary, feasible, frontier, city_95 = build_outputs(selected)

    summary_path = output_dir / f"tank_configuration_optimization_{YEAR}.csv"
    feasible_path = output_dir / f"tank_configuration_feasible_options_{YEAR}.csv"
    frontier_path = output_dir / f"tank_configuration_pareto_frontier_{YEAR}.csv"
    city_95_path = output_dir / f"tank_configuration_95pct_city_summary_{YEAR}.csv"

    write_csv(summary, summary_path)
    write_csv(feasible, feasible_path)
    write_csv(frontier, frontier_path)
    write_csv(city_95, city_95_path)

    print("\n" + "=" * 84)
    print("95% TARGET — ROOF-FIRST SELECTION")
    print("=" * 84)
    if not city_95.empty:
        cols = [
            "city",
            "target_status",
            "selected_roof_area_m2_min_roof_first",
            "selected_tank_capacity_l_min_roof_first",
            "achieved_demand_met_pct_min_roof_first",
        ]
        available_cols = [c for c in cols if c in city_95.columns]
        print(city_95[available_cols].to_string(index=False))

    print("\n" + "=" * 84)
    print("OPTIMIZATION OUTPUTS")
    print("=" * 84)
    print(f"City/target summary:       {summary_path}")
    print(f"All feasible designs:      {feasible_path}")
    print(f"Pareto design frontiers:   {frontier_path}")
    print(f"95% target city summary:   {city_95_path}")
    print(f"Cities reaching 95%:       {(city_95['target_status'] == 'TARGET_MET').sum()}/{len(city_95)}")
    print("\nNOTE: These are best/least-dimension designs within the tested grid, not economic optima.")
    print("A cost model and broader design ranges are required for an economic optimum.")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)

