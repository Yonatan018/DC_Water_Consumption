from pathlib import Path

# Feature and project directories
FEATURE_DIR = Path(__file__).resolve().parent
EU_ROOT = FEATURE_DIR.parents[1]
PROJECT_ROOT = EU_ROOT.parent

# Input directories
INPUT_DIR = FEATURE_DIR / "data" / "input"
PROCESSED_DIR = FEATURE_DIR / "data" / "processed"

# Existing simulation results (read-only inputs)
SIMULATION_RESULTS_DIR = EU_ROOT / "results" / "No_Failure"

ANNUAL_INPUT = (
    SIMULATION_RESULTS_DIR
    / "AnnualCSV"
    / "Baseline"
    / "annual_water_summary_scenario_0_baseline.csv"
)

MONTHLY_INPUT = (
    SIMULATION_RESULTS_DIR
    / "MonthlyCSV"
    / "Baseline"
    / "monthly_water_summary_scenario_0_baseline.csv"
)

WEI_INPUT = INPUT_DIR / "wei_2023_country_stress.csv"

# EWSCA output directories
RESULTS_DIR = FEATURE_DIR / "results"
TABLES_DIR = RESULTS_DIR / "tables"
CHARTS_DIR = RESULTS_DIR / "charts"
COUNTRY_CHARTS_DIR = CHARTS_DIR / "countries"
COMPARATIVE_CHARTS_DIR = CHARTS_DIR / "comparative"

# Analysis settings
TARGET_YEAR = 2023
EXPECTED_CITIES = [
    "Amsterdam",
    "Brussels",
    "Dublin",
    "Frankfurt",
    "Helsinki",
    "Milan",
    "Paris",
    "Sofia",
    "Vienna",
]

WATER_UNIT = "L"
