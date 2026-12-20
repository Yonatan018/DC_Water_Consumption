"""Constants, paths, schemas, and regional benchmark inputs for the water pipeline."""

from __future__ import annotations

import os
import sys as _sys
from pathlib import Path
from typing import Any

_THIS_CONST_DIR = Path(__file__).resolve().parent
_CANDIDATE_PKG_DIR = _THIS_CONST_DIR.parent / "ThirstFlop_EU"
SCRIPT_DIR = _CANDIDATE_PKG_DIR if _CANDIDATE_PKG_DIR.is_dir() else _THIS_CONST_DIR
ROOT = SCRIPT_DIR.parent

for _p in (str(ROOT), str(SCRIPT_DIR), str(_THIS_CONST_DIR)):
    if _p not in _sys.path:
        _sys.path.insert(0, _p)

from ThirstFlop_EU.experiment_config import (  # noqa: E402
    EXPERIMENT_NAME as _CFG_EXPERIMENT_NAME,
    RUN_GROUP as _CFG_RUN_GROUP,
    WORKLOAD_NAME as _CFG_WORKLOAD_NAME,
)

# ============================================================
# 1. ACTIVE RUN OVERRIDES (env vars for reproducible batch runs)
# ============================================================

RUN_GROUP = os.environ.get("THIRSTFLOP_RUN_GROUP", _CFG_RUN_GROUP)
EXPERIMENT_NAME = os.environ.get("THIRSTFLOP_EXPERIMENT_NAME", _CFG_EXPERIMENT_NAME)
WORKLOAD_NAME = os.environ.get("THIRSTFLOP_WORKLOAD_NAME", _CFG_WORKLOAD_NAME)
WORKLOAD_SLUG = os.environ.get("THIRSTFLOP_WORKLOAD_SLUG", WORKLOAD_NAME.lower())
FAILURE_MODEL = os.environ.get("THIRSTFLOP_FAILURE_MODEL", "none")
FAILURE_LABEL = os.environ.get("THIRSTFLOP_FAILURE_LABEL", "None")

# ============================================================
# 2. DIRECTORY AND FILE PATHS
# ============================================================

SEED = 0
YEAR = 2023

_override_run_dir = os.environ.get("THIRSTFLOP_RUN_DIR")
RUN_DIR = (
    Path(_override_run_dir)
    if _override_run_dir
    else (ROOT / "output-generator-test" / RUN_GROUP / EXPERIMENT_NAME)
)
WEATHER_YEAR_DIR = SCRIPT_DIR / "weather_data" / str(YEAR)
WUE_VALUES_DIR = WEATHER_YEAR_DIR / "WUE_Values"

RESULTS_DIR = SCRIPT_DIR / "results" / RUN_GROUP
HOURLY_RESULTS_DIR = RESULTS_DIR / "HourlyCSV" / WORKLOAD_NAME
DAILY_RESULTS_DIR = RESULTS_DIR / "DailyCSV" / WORKLOAD_NAME
ANNUAL_RESULTS_DIR = RESULTS_DIR / "AnnualCSV" / WORKLOAD_NAME

OUTPUT_DIRS = (
    HOURLY_RESULTS_DIR,
    DAILY_RESULTS_DIR,
    ANNUAL_RESULTS_DIR,
)


def ensure_output_dirs() -> None:
    """Create result output directories if they do not already exist."""
    for output_dir in OUTPUT_DIRS:
        output_dir.mkdir(parents=True, exist_ok=True)


# ============================================================
# 3. UNIT CONVERSIONS, SIMULATION BOUNDS, AND MODEL CONSTANTS
# ============================================================

MS_PER_HOUR = 3_600_000
JOULES_PER_KWH = 3_600_000.0
WATTS_PER_KW = 1000.0

HOURS_PER_YEAR = 8760
EXPECTED_HOST_COUNT = 4

# Observed max difference was 4,096 J against ~3.6e10–4.7e10 J float32 cumulative energy.
HOST_DC_ENERGY_REL_TOL = 1e-6

DIRECT_WUE_MODEL = "Sen Gupta et al. (2024) - Fixed Approach"
FIXED_APPROACH_MIN_TW_F = 30.0
COOLING_TOWER_EFFICIENCY_LAMBDA = 1.0

HEAT_LOAD_ASSUMPTION_NOTE = (
    "E_heat_equivalent_kwh = E_IT_kwh; 1 kWh IT electricity "
    "is approximated as 1 kWh heat to dissipate."
)
BENCHMARK_TREATMENT_NOTE = "Fixed across all 2023 hourly intervals"
WEATHER_ALIGNMENT_NOTE = "interval-start UTC"

SCENARIO_LABELS: dict[int, str] = {
    0: "Scenario 0 - Linear power model",
    1: "Scenario 1 - Sqrt power model",
}

# ============================================================
# 4. DATASET SCHEMAS AND EXPORT COLUMN DEFINITIONS
# ============================================================

WEATHER_REQUIRED_COLUMNS = {
    "timestamp_utc",
    "latitude",
    "longitude",
    "air_temperature_c",
    "dewpoint_temperature_c",
    "relative_humidity_pct",
    "wet_bulb_temperature_c",
    "wet_bulb_temperature_f",
    "fixed_approach_wue_l_per_kwh",
    "fixed_approach_domain_valid",
    "cooling_tower_efficiency_lambda",
}

WEATHER_NUMERIC_COLUMNS = [
    "air_temperature_c",
    "dewpoint_temperature_c",
    "relative_humidity_pct",
    "latitude",
    "longitude",
    "wet_bulb_temperature_c",
    "wet_bulb_temperature_f",
]

WEATHER_SELECTED_COLUMNS = [
    "timestamp_utc",
    "latitude",
    "longitude",
    "air_temperature_c",
    "dewpoint_temperature_c",
    "relative_humidity_pct",
    "wet_bulb_temperature_c",
    "wet_bulb_temperature_f",
    "fixed_approach_wue_l_per_kwh",
    "fixed_approach_domain_valid",
]

HOURLY_OUTPUT_COLUMNS = [
    "city",
    "country",
    "datetime",
    "interval_start_utc",
    "interval_end_utc",
    "interval_duration_hours",
    "date_utc",
    "latitude",
    "longitude",
    "E_IT_kwh",
    "E_heat_equivalent_kwh",
    "P_IT_kw",
    "average_interval_power_kw",
    "air_temperature_c",
    "dewpoint_temperature_c",
    "relative_humidity_pct",
    "wet_bulb_temperature_c",
    "wet_bulb_temperature_f",
    "fixed_approach_wue_l_per_kwh",
    "fixed_approach_domain_valid",
    "direct_wue_domain_status",
    "w_direct_l",
    "PUE",
    "EWIF_l_per_kwh",
    "facility_energy_kwh_estimated",
    "w_indirect_l",
    "w_total_supported_domain_l",
]

ANNUAL_DISPLAY_COLUMNS = [
    "scenario_name",
    "location",
    "country",
    "IT_energy_full_year_kwh",
    "direct_wue_hour_coverage_pct",
    "direct_water_supported_hours_l",
    "indirect_water_full_year_l",
    "total_water_supported_hours_l",
]

# ============================================================
# 5. BENCHMARK SOURCE NOTES AND CITY CONFIGURATIONS
# ============================================================

PUE_SOURCE_NOTE = (
    "European Commission (2026), COM(2026) 500 final, "
    "Section 2.2.1, Figure 2, p. 7; first reporting period "
    "(May–September 2024). National average PUE values are "
    "weighted by each facility's total energy consumption. "
    "681 data centres reported PUE values deemed reliable overall. "
    "Benchmark, not facility-specific."
)

EWIF_SOURCE_NOTE = (
    "Generation-weighted country-specific EWIF calculated using "
    "source-specific EWF coefficients based on ThirstyFLOPS (Figure 5) "
    "and 2023 electricity-generation data from Ember Yearly Electricity Data."
)

# Bulgaria (Sofia) uses its reported national PUE benchmark (1.46), marked by
# the European Commission as having fewer than three reporting data centres.
LOCATION_CONFIGS: dict[str, dict[str, Any]] = {
    "Amsterdam": {
        "country": "Netherlands",
        "weather_file": WUE_VALUES_DIR / f"amsterdam_{YEAR}_fixed_approach_wue.csv",
        "latitude": 52.4,
        "longitude": 4.9,
        "pue": 1.39,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 0.744955,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Brussels": {
        "country": "Belgium",
        "weather_file": WUE_VALUES_DIR / f"brussels_{YEAR}_fixed_approach_wue.csv",
        "latitude": 50.9,
        "longitude": 4.4,
        "pue": 1.15,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 1.485840,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Dublin": {
        "country": "Ireland",
        "weather_file": WUE_VALUES_DIR / f"dublin_{YEAR}_fixed_approach_wue.csv",
        "latitude": 53.3,
        "longitude": -6.3,
        "pue": 1.18,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 1.131969,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Frankfurt": {
        "country": "Germany",
        "weather_file": WUE_VALUES_DIR / f"frankfurt_{YEAR}_fixed_approach_wue.csv",
        "latitude": 50.1,
        "longitude": 8.7,
        "pue": 1.39,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 1.474882,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Helsinki": {
        "country": "Finland",
        "weather_file": WUE_VALUES_DIR / f"helsinki_{YEAR}_fixed_approach_wue.csv",
        "latitude": 60.2,
        "longitude": 24.9,
        "pue": 1.17,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 4.519390,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Milan": {
        "country": "Italy",
        "weather_file": WUE_VALUES_DIR / f"milan_{YEAR}_fixed_approach_wue.csv",
        "latitude": 45.5,
        "longitude": 9.2,
        "pue": 1.46,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 3.464702,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Paris": {
        "country": "France",
        "weather_file": WUE_VALUES_DIR / f"paris_{YEAR}_fixed_approach_wue.csv",
        "latitude": 48.9,
        "longitude": 2.4,
        "pue": 1.55,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 3.654173,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Sofia": {
        "country": "Bulgaria",
        "weather_file": WUE_VALUES_DIR / f"sofia_{YEAR}_fixed_approach_wue.csv",
        "latitude": 42.7,
        "longitude": 23.3,
        "pue": 1.46,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 2.913376,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
    "Vienna": {
        "country": "Austria",
        "weather_file": WUE_VALUES_DIR / f"vienna_{YEAR}_fixed_approach_wue.csv",
        "latitude": 48.2,
        "longitude": 16.4,
        "pue": 1.50,
        "pue_source": PUE_SOURCE_NOTE,
        "ewif_l_per_kwh": 10.011195,
        "ewif_source": EWIF_SOURCE_NOTE,
    },
}