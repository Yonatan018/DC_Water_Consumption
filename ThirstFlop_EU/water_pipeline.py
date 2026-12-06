<<<<<<< HEAD
"""Multi-city operational water-consumption pipeline entry point."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import pandas as pd

from constants import (
    ANNUAL_DISPLAY_COLUMNS,
    ANNUAL_RESULTS_DIR,
    DAILY_RESULTS_DIR,
    DIRECT_WUE_MODEL,
    HOURLY_RESULTS_DIR,
    HOURS_PER_YEAR,
    LOCATION_CONFIGS,
    RESULTS_DIR,
    RUN_DIR,
    WEATHER_ALIGNMENT_NOTE,
    WUE_VALUES_DIR,
    YEAR,
    ensure_output_dirs,
)
from data_loader import require_file
from experiment_config import SCENARIOS, WORKLOAD_SLUG
from water_model import process_location_scenario


def validate_pipeline_inputs() -> None:
    """Verify run directories, city count, benchmark bounds, and WUE CSVs."""
    if not RUN_DIR.is_dir():
        raise FileNotFoundError(
            f"Validated OpenDC run directory was not found. Expected: {RUN_DIR}"
        )
    if len(LOCATION_CONFIGS) != 9:
        raise ValueError(
            f"Expected 9 configured cities, found {len(LOCATION_CONFIGS)}."
        )
    for city, config in LOCATION_CONFIGS.items():
        if float(config["pue"]) < 1.0 or float(config["ewif_l_per_kwh"]) < 0.0:
            raise ValueError(f"Invalid PUE/EWIF benchmark for {city}.")
        require_file(Path(config["weather_file"]), f"{city} WUE CSV")


def main() -> None:
    start_clock = time.perf_counter()
    ensure_output_dirs()
    validate_pipeline_inputs()

    print("=" * 75)
    print("OPENDC + WEATHER-DRIVEN OPERATIONAL WATER PIPELINE")
    print("=" * 75)
    print(f"OpenDC run: {RUN_DIR}")
    print(f"Year: {YEAR}")
    print(f"Scenarios: {SCENARIOS}")
    print(f"Cities: {list(LOCATION_CONFIGS)}")
    print(f"WUE input folder: {WUE_VALUES_DIR}")
    print(f"Direct WUE model: {DIRECT_WUE_MODEL}")
    print(f"Weather-energy alignment: {WEATHER_ALIGNMENT_NOTE}")

    annual_results: list[dict[str, Any]] = []
    total_intervals_processed = 0

    for scenario in SCENARIOS:
        print("\n" + "=" * 75)
        print(f"PROCESSING SCENARIO {scenario}")
        print("=" * 75)

        for location_name, config in LOCATION_CONFIGS.items():
            result = process_location_scenario(
                location_name=location_name,
                config=config,
                scenario=scenario,
            )
            annual_results.append(result)
            total_intervals_processed += HOURS_PER_YEAR

    summary = pd.DataFrame(annual_results)
    scenario_tag = "_".join(f"scenario_{scenario}" for scenario in SCENARIOS)
    summary_file = ANNUAL_RESULTS_DIR / (
        f"annual_water_summary_{scenario_tag}_{WORKLOAD_SLUG}.csv"
    )
    summary.to_csv(summary_file, index=False)

    print("\n" + "=" * 75)
    print("ANNUAL WATER SUMMARY")
    print("=" * 75)
    print(summary[ANNUAL_DISPLAY_COLUMNS].to_string(index=False))

    elapsed = time.perf_counter() - start_clock
    throughput = total_intervals_processed / elapsed if elapsed > 0 else float("nan")

    print("\n" + "=" * 75)
    print("NFR2 THROUGHPUT")
    print("=" * 75)
    print(f"Processed scenarios: {len(SCENARIOS)}")
    print(f"Processed intervals: {total_intervals_processed:,}")
    print(f"Execution time: {elapsed:.3f} seconds")
    print(f"Throughput: {throughput:,.0f} intervals/second")
    print(f"Results directory: {RESULTS_DIR}")
    print(f"Hourly CSV directory: {HOURLY_RESULTS_DIR}")
    print(f"Daily CSV directory:  {DAILY_RESULTS_DIR}")
    print(f"Annual CSV directory: {ANNUAL_RESULTS_DIR}")
    print(f"Annual summary: {summary_file}")
    print("\nWATER PIPELINE COMPLETED SUCCESSFULLY!")
    print(
        "Reminder: total_water_supported_hours_l is not a full-year total "
        "because out-of-domain direct WUE hours remain unestimated."
    )


if __name__ == "__main__":
    main()
=======
import time
import pandas as pd
from pathlib import Path

# Resolves to /Users/yonatangetachew/Documents/Projects/opendc
ROOT = Path(__file__).resolve().parent.parent

# Finds either opendc/outputs/... or opendc/output/...
OUT_DIR = ROOT / "outputs" if (ROOT / "outputs").exists() else ROOT / "output"
base = OUT_DIR / "dc-water-365d-hourly" / "raw-output" / "0" / "seed=0"

t0 = time.perf_counter()

# 1. Load 365-day OpenDC 3 outputs
dc_df = pd.read_parquet(f"{base}/dataCenter.parquet").sort_values("timestamp").reset_index(drop=True)
svc_df = pd.read_parquet(f"{base}/service.parquet").sort_values("timestamp").reset_index(drop=True)

# Reconstruct calendar timestamps from meta/simulation.parquet
try:
    start_ms = pd.read_parquet(f"{base}/meta/simulation.parquet")["start_time"].iloc[0]
except Exception:
    start_ms = int(pd.Timestamp("2023-01-01T00:00:00Z").timestamp() * 1000)

dc_df["datetime"] = pd.to_datetime(dc_df["timestamp"] + start_ms, unit="ms", utc=True)
dc_df["date"] = dc_df["datetime"].dt.date

# 2. Convert cumulative Joules -> per-interval IT Energy E_IT(t) in kWh
dc_df["energy_delta_j"] = dc_df["energy_usage"].diff().fillna(dc_df["energy_usage"])
dc_df["E_IT_kwh"] = dc_df["energy_delta_j"] / 3_600_000.0
dc_df["P_IT_kw"] = dc_df["power_draw"] / 1_000.0

# 3. NFR1 Verification checks (unit consistency & non-negativity)
assert (dc_df["E_IT_kwh"] >= 0).all(), "ERROR: Negative energy delta detected!"
assert not dc_df["E_IT_kwh"].isna().any(), "ERROR: NaN values in E_IT_kwh!"

# 4. ThirstyFLOPS dynamic WUE_on (T_wb in Celsius -> Fahrenheit)
def calc_wue_on(t_wb_c: float, cycles_s: float = 3.0) -> float:
    t_f = (t_wb_c * 9.0 / 5.0) + 32.0
    evap = 6e-5 * (t_f ** 3) - 0.01 * (t_f ** 2) + 0.61 * t_f - 10.4
    return max(0.0, (cycles_s / (cycles_s - 1.0)) * evap)

regions = {
    "France (Nuclear-heavy)":  {"t_wb_c": 14.0, "ewf": 2.60, "pue": 1.25, "wsi": 1.2},
    "California (Hot/Scarce)": {"t_wb_c": 22.0, "ewf": 1.10, "pue": 1.25, "wsi": 4.2},
    "Netherlands (Wind/Gas)":  {"t_wb_c": 12.0, "ewf": 0.85, "pue": 1.25, "wsi": 1.0},
}

completed_tasks = int(svc_df["tasks_completed"].iloc[-1])
total_kwh = dc_df["E_IT_kwh"].sum()
num_rows = len(dc_df)
num_days = dc_df["date"].nunique()

print("=== SIMULATION VALIDATION ===")
print(f"Rows (hourly samples): {num_rows:,} | Unique days: {num_days}")
print(f"Date range:            {dc_df['datetime'].iloc[0]} -> {dc_df['datetime'].iloc[-1]}")
print(f"Avg / Peak IT Power:   {dc_df['P_IT_kw'].mean():.2f} kW / {dc_df['P_IT_kw'].max():.2f} kW")
print(f"Total IT Energy:       {total_kwh:,.2f} kWh ({total_kwh / 1000:.2f} MWh)")
print(f"Completed Tasks:       {completed_tasks:,}\n")

print("=== ANNUAL REGIONAL WATER FOOTPRINT ===")
for name, cfg in regions.items():
    wue_on = calc_wue_on(cfg["t_wb_c"])
    dc_df["w_direct_l"] = dc_df["E_IT_kwh"] * wue_on
    dc_df["w_indirect_l"] = dc_df["E_IT_kwh"] * cfg["pue"] * cfg["ewf"]
    dc_df["w_total_l"] = dc_df["w_direct_l"] + dc_df["w_indirect_l"]

    w_direct = dc_df["w_direct_l"].sum()
    w_indirect = dc_df["w_indirect_l"].sum()
    w_total = dc_df["w_total_l"].sum()
    w_scarcity = w_total * cfg["wsi"]
    l_per_task = w_total / completed_tasks if completed_tasks > 0 else float("nan")
    indirect_pct = (w_indirect / w_total) * 100.0 if w_total > 0 else 0.0

    assert w_direct >= 0 and w_indirect >= 0, "ERROR: Negative water value!"

    print(
        f"{name:24s} | Direct={w_direct:,.0f} L | Indirect={w_indirect:,.0f} L ({indirect_pct:.1f}%) | "
        f"Total={w_total:,.0f} L ({l_per_task:.2f} L/task) | Scarcity={w_scarcity:,.0f}"
    )

# 5. Preview daily aggregation (using last region as example)
daily_df = dc_df.groupby("date", as_index=False)[["E_IT_kwh", "w_direct_l", "w_indirect_l", "w_total_l"]].sum()
print("\n=== DAILY AGGREGATION SAMPLE (First 5 Days - Netherlands) ===")
print(daily_df.head(5).to_string(index=False))

elapsed = time.perf_counter() - t0
print(f"\n=== NFR2 THROUGHPUT ===")
print(f"Processed {num_rows:,} records in {elapsed:.3f} s ({num_rows / elapsed:,.0f} records/sec)")

# Saves to .../opendc/ThirstFlop_EU/results/
results_dir = Path(__file__).resolve().parent / "results"
results_dir.mkdir(exist_ok=True)

# 1. Save daily time-series (example for one region, or inside your region loop)
daily_df.to_csv(results_dir / "daily_water_netherlands.csv", index=False)

# 2. Save hourly time-series
dc_df[["datetime", "E_IT_kwh", "P_IT_kw", "w_direct_l", "w_indirect_l", "w_total_l"]].to_csv(
    results_dir / "hourly_water_netherlands.csv", index=False
)

print(f"Saved outputs to: {results_dir}")
>>>>>>> 3720159b3bf6c22d3eb3ac874da50e8793533f78
