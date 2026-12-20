"""Multi-city operational water-consumption pipeline entry point."""

from __future__ import annotations

import time
from typing import Any

import pandas as pd
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
_PARENT_DIR = _SCRIPT_DIR.parent
for _path in (str(_PARENT_DIR), str(_SCRIPT_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from helper_files.constants import (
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
from helper_files.data_loader import require_file
from ThirstFlop_EU.experiment_config import SCENARIOS, WORKLOAD_SLUG
from helper_files.water_model import process_location_scenario



def validate_pipeline_inputs() -> None:
    """Ensure OpenDC run output, 9 city benchmarks, and weather files exist."""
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
        require_file(config["weather_file"], f"{city} WUE CSV")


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
    summary_file = (
        ANNUAL_RESULTS_DIR / f"annual_water_summary_{scenario_tag}_{WORKLOAD_SLUG}.csv"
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
