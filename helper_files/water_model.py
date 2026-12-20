"""Operational water calculations, daily rollups, and CSV output helpers."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from helper_files.constants import (
    BENCHMARK_TREATMENT_NOTE,
    COOLING_TOWER_EFFICIENCY_LAMBDA,
    DAILY_RESULTS_DIR,
    DIRECT_WUE_MODEL,
    FIXED_APPROACH_MIN_TW_F,
    HEAT_LOAD_ASSUMPTION_NOTE,
    HOURLY_OUTPUT_COLUMNS,
    HOURLY_RESULTS_DIR,
    RUN_DIR,
    SEED,
    WEATHER_ALIGNMENT_NOTE,
    YEAR,
)
from helper_files.data_loader import (
    build_opendc_energy_intervals,
    load_completed_tasks,
    load_weather_wue,
    read_scenario_name,
)
from ThirstFlop_EU.experiment_config import (
    EXPERIMENT_NAME,
    FAILURE_LABEL,
    FAILURE_MODEL,
    WORKLOAD_SLUG,
)


def compute_hourly_water_frame(
    intervals: pd.DataFrame,
    weather: pd.DataFrame,
    location_name: str,
    config: dict[str, Any],
) -> pd.DataFrame:
    """Join weather WUE onto OpenDC intervals and compute direct/indirect water."""
    weather_aligned = weather.rename(
        columns={"timestamp_utc": "interval_start_utc"}
    )
    merged = intervals.merge(
        weather_aligned,
        on="interval_start_utc",
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    if not merged["_merge"].eq("both").all():
        missing_count = int((merged["_merge"] != "both").sum())
        raise ValueError(
            f"{missing_count} OpenDC intervals did not match weather for {location_name}."
        )
    merged = merged.drop(columns="_merge")

    valid_wue = (
        merged["fixed_approach_domain_valid"].astype(bool)
        & merged["fixed_approach_wue_l_per_kwh"].notna()
    )

    merged["E_heat_equivalent_kwh"] = merged["E_IT_kwh"]
    merged["w_direct_l"] = np.nan
    merged.loc[valid_wue, "w_direct_l"] = (
        merged.loc[valid_wue, "E_heat_equivalent_kwh"]
        * merged.loc[valid_wue, "fixed_approach_wue_l_per_kwh"]
    )

    pue = float(config["pue"])
    ewif = float(config["ewif_l_per_kwh"])
    if pue < 1.0:
        raise ValueError(f"PUE must be >= 1.0; got {pue} for {location_name}.")
    if ewif < 0:
        raise ValueError(f"EWIF cannot be negative; got {ewif} for {location_name}.")

    merged["city"] = location_name
    merged["country"] = config["country"]
    merged["PUE"] = pue
    merged["EWIF_l_per_kwh"] = ewif
    merged["facility_energy_kwh_estimated"] = merged["E_IT_kwh"] * pue
    merged["w_indirect_l"] = merged["facility_energy_kwh_estimated"] * ewif

    merged["w_total_supported_domain_l"] = np.nan
    merged.loc[valid_wue, "w_total_supported_domain_l"] = (
        merged.loc[valid_wue, "w_direct_l"]
        + merged.loc[valid_wue, "w_indirect_l"]
    )
    merged["direct_wue_domain_status"] = np.where(
        valid_wue,
        "within_fixed_approach_domain",
        "below_30F_or_wue_unavailable",
    )

    return merged


def build_daily_water_frame(
    merged: pd.DataFrame,
    location_name: str,
    country_name: str,
) -> pd.DataFrame:
    """Aggregate hourly water metrics to UTC calendar days."""
    valid_wue = (
        merged["fixed_approach_domain_valid"].astype(bool)
        & merged["fixed_approach_wue_l_per_kwh"].notna()
    )
    invalid_wue = ~valid_wue

    working = merged.copy()
    working["_supported_energy_kwh"] = working["E_IT_kwh"].where(valid_wue, 0.0)
    working["_out_of_domain_energy_kwh"] = working["E_IT_kwh"].where(invalid_wue, 0.0)
    working["_indirect_water_supported_hours_l"] = working["w_indirect_l"].where(
        valid_wue, np.nan
    )
    working["_indirect_water_out_of_domain_hours_l"] = working["w_indirect_l"].where(
        invalid_wue, 0.0
    )

    grouped = working.groupby("date_utc", sort=True)
    daily = grouped.agg(
        interval_count=("E_IT_kwh", "size"),
        E_IT_kwh=("E_IT_kwh", "sum"),
        average_interval_power_kw=("average_interval_power_kw", "mean"),
        direct_wue_valid_hours=("fixed_approach_domain_valid", "sum"),
        indirect_water_full_day_l=("w_indirect_l", "sum"),
        supported_energy_kwh=("_supported_energy_kwh", "sum"),
        out_of_domain_energy_kwh=("_out_of_domain_energy_kwh", "sum"),
    )

    daily["direct_wue_out_of_domain_hours"] = (
        daily["interval_count"] - daily["direct_wue_valid_hours"]
    )
    daily["direct_water_supported_hours_l"] = grouped["w_direct_l"].sum(min_count=1)
    daily["indirect_water_supported_hours_l"] = grouped[
        "_indirect_water_supported_hours_l"
    ].sum(min_count=1)
    daily["indirect_water_out_of_domain_hours_l"] = grouped[
        "_indirect_water_out_of_domain_hours_l"
    ].sum()
    daily["total_water_supported_hours_l"] = grouped[
        "w_total_supported_domain_l"
    ].sum(min_count=1)

    daily = daily.reset_index()
    daily.insert(0, "city", location_name)
    daily.insert(1, "country", country_name)
    return daily


def process_location_scenario(
    location_name: str,
    config: dict[str, Any],
    scenario: int,
) -> dict[str, Any]:
    """Integrate one location's weather/WUE with one OpenDC scenario and save CSVs."""
    base_dir = RUN_DIR / "raw-output" / str(scenario) / f"seed={SEED}"
    if not base_dir.is_dir():
        raise FileNotFoundError(f"Missing OpenDC scenario directory: {base_dir}")

    scenario_name = read_scenario_name(base_dir, scenario)
    intervals, simulation_start, max_energy_diff_j = build_opendc_energy_intervals(
        base_dir,
        scenario,
        expected_hosts=None,
        strict_host_count=False,
        seed=SEED,
    )
    completed_tasks = load_completed_tasks(base_dir)
    weather = load_weather_wue(location_name, config)

    merged = compute_hourly_water_frame(intervals, weather, location_name, config)
    daily = build_daily_water_frame(merged, location_name, config["country"])

    valid_wue = (
        merged["fixed_approach_domain_valid"].astype(bool)
        & merged["fixed_approach_wue_l_per_kwh"].notna()
    )
    invalid_wue = ~valid_wue

    total_energy_kwh = float(merged["E_IT_kwh"].sum())
    supported_energy_kwh = float(merged.loc[valid_wue, "E_IT_kwh"].sum())
    unsupported_energy_kwh = float(merged.loc[invalid_wue, "E_IT_kwh"].sum())
    supported_hours = int(valid_wue.sum())
    unsupported_hours = int(invalid_wue.sum())

    direct_supported_l = float(merged.loc[valid_wue, "w_direct_l"].sum())
    indirect_full_year_l = float(merged["w_indirect_l"].sum())
    indirect_supported_l = float(merged.loc[valid_wue, "w_indirect_l"].sum())
    indirect_unsupported_l = float(merged.loc[invalid_wue, "w_indirect_l"].sum())
    total_supported_l = float(
        merged.loc[valid_wue, "w_total_supported_domain_l"].sum()
    )

    energy_coverage_pct = (
        supported_energy_kwh / total_energy_kwh * 100.0
        if total_energy_kwh > 0
        else float("nan")
    )
    hour_coverage_pct = supported_hours / len(merged) * 100.0

    scenario_slug = f"scenario_{scenario}"
    location_slug = location_name.lower().replace(" ", "_")

    hourly_output = HOURLY_RESULTS_DIR / (
        f"hourly_water_{scenario_slug}_{WORKLOAD_SLUG}_{location_slug}.csv"
    )
    daily_output = DAILY_RESULTS_DIR / (
        f"daily_water_{scenario_slug}_{WORKLOAD_SLUG}_{location_slug}.csv"
    )

    merged[HOURLY_OUTPUT_COLUMNS].to_csv(hourly_output, index=False)
    daily.to_csv(daily_output, index=False)

    pue = float(config["pue"])
    ewif = float(config["ewif_l_per_kwh"])

    annual = {
        "experiment_name": EXPERIMENT_NAME,
        "failure_model": FAILURE_MODEL,
        "failure_label": FAILURE_LABEL,
        "year": YEAR,
        "scenario": scenario,
        "scenario_name": scenario_name,
        "location": location_name,
        "country": config["country"],
        "weather_reference_location": location_name,
        "weather_latitude": config["latitude"],
        "weather_longitude": config["longitude"],
        "simulation_start_utc": simulation_start,
        "completed_tasks": completed_tasks,
        "IT_energy_full_year_kwh": total_energy_kwh,
        "direct_wue_model": DIRECT_WUE_MODEL,
        "fixed_approach_minimum_wet_bulb_f": FIXED_APPROACH_MIN_TW_F,
        "cooling_tower_efficiency_lambda": COOLING_TOWER_EFFICIENCY_LAMBDA,
        "direct_wue_valid_hours": supported_hours,
        "direct_wue_out_of_domain_hours": unsupported_hours,
        "direct_wue_hour_coverage_pct": hour_coverage_pct,
        "direct_wue_supported_energy_kwh": supported_energy_kwh,
        "direct_wue_out_of_domain_energy_kwh": unsupported_energy_kwh,
        "direct_wue_energy_coverage_pct": energy_coverage_pct,
        "direct_water_supported_hours_l": direct_supported_l,
        "indirect_water_full_year_l": indirect_full_year_l,
        "indirect_water_supported_hours_l": indirect_supported_l,
        "indirect_water_out_of_domain_hours_l": indirect_unsupported_l,
        "total_water_supported_hours_l": total_supported_l,
        "PUE": pue,
        "PUE_source_note": config["pue_source"],
        "EWIF_l_per_kwh": ewif,
        "EWIF_source_note": config["ewif_source"],
        "benchmark_parameter_treatment": BENCHMARK_TREATMENT_NOTE,
        "heat_load_assumption": HEAT_LOAD_ASSUMPTION_NOTE,
        "weather_energy_alignment": WEATHER_ALIGNMENT_NOTE,
        "host_datacenter_max_abs_energy_difference_j": max_energy_diff_j,
    }

    print("\nINTEGRATED WATER RESULTS")
    print("-" * 65)
    print(f"City: {location_name} | Country: {config['country']}")
    print(f"Scenario: {scenario_name}")
    print(f"IT energy, full year: {total_energy_kwh:,.4f} kWh")
    print(
        f"Direct WUE coverage: {supported_hours:,}/{len(merged):,} hours "
        f"({hour_coverage_pct:.2f}%)"
    )
    print(f"IT energy in WUE-supported hours: {supported_energy_kwh:,.4f} kWh")
    print(f"IT energy outside WUE domain: {unsupported_energy_kwh:,.4f} kWh")
    print(f"Direct water, supported hours only: {direct_supported_l:,.2f} L")
    print(f"Indirect water, full year: {indirect_full_year_l:,.2f} L")
    print(f"Indirect water, supported hours: {indirect_supported_l:,.2f} L")
    print(f"Total water, supported hours only: {total_supported_l:,.2f} L")
    print(f"PUE benchmark proxy: {pue:.2f}")
    print(f"EWIF benchmark: {ewif:.2f} L/kWh")
    print(f"Hourly CSV: {hourly_output}")
    print(f"Daily CSV:  {daily_output}")

    return annual
