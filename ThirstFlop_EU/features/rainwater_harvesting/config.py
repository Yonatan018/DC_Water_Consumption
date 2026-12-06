"""Configuration for the European rainwater-harvesting feature.

All values in this file are explicit modelling assumptions or project
configuration. They are not measured characteristics of real buildings.
"""

from pathlib import Path


# ---------------------------------------------------------------------------
# Project paths
# ---------------------------------------------------------------------------
FEATURE_DIR = Path(__file__).resolve().parent
DATA_DIR = FEATURE_DIR / "data"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
HOURLY_RAINFALL_DIR = PROCESSED_DATA_DIR / "hourly"

RESULTS_DIR = FEATURE_DIR / "results"
SIMULATIONS_DIR = RESULTS_DIR / "simulations"
HOURLY_SIMULATION_DIR = SIMULATIONS_DIR / "hourly"
DAILY_SIMULATION_DIR = SIMULATIONS_DIR / "daily"
MONTHLY_SIMULATION_DIR = SIMULATIONS_DIR / "monthly"
TABLES_DIR = RESULTS_DIR / "tables"


# ---------------------------------------------------------------------------
# Weather data configuration
# ---------------------------------------------------------------------------
YEAR = 2023
EXPECTED_HOURS = 8760  # 2023 is not a leap year
RAINFALL_INPUT_COLUMN = "estimated_liquid_precipitation_mm"

# Previously validated ERA5-Land extraction points, (latitude, longitude).
CITY_GRID_POINTS = {
    "amsterdam": (52.4, 4.9),
    "brussels": (50.9, 4.4),
    "dublin": (53.3, -6.3),
    "frankfurt": (50.1, 8.7),
    "helsinki": (60.2, 24.9),
    "milan": (45.5, 9.2),
    "paris": (48.9, 2.4),
    "sofia": (42.7, 23.3),
    "vienna": (48.2, 16.4),
}


# ---------------------------------------------------------------------------
# Baseline building / rainwater-tank scenario
# ---------------------------------------------------------------------------
# These are illustrative, configurable assumptions for comparing cities.
# They are NOT measured building-specific parameters.
ROOF_AREA_M2 = 100.0
TANK_CAPACITY_L = 5000.0
COLLECTION_EFFICIENCY = 0.80
DAILY_NON_POTABLE_DEMAND_L = 100.0
INITIAL_TANK_STORAGE_L = 0.0

# Demand is spread uniformly across the 24 hourly intervals of each day.
# Later, this can be replaced with a time-of-day demand profile.
HOURLY_DEMAND_PROFILE = "uniform"

# One millimetre of precipitation over one square metre equals one litre.
LITRES_PER_MM_PER_M2 = 1.0

# Fail rather than silently accepting invalid scenario values.
NUMERIC_TOLERANCE = 1e-9


# ---------------------------------------------------------------------------
# Sensitivity-analysis design
# ---------------------------------------------------------------------------
# Full-factorial grid: 4 x 4 x 3 x 4 x 3 = 576 scenarios per city.
# Initial storage is varied as a fraction of tank capacity to test the impact
# of the January 1 boundary condition. This is NOT a meteorological warm-up.
SENSITIVITY_ROOF_AREAS_M2 = (50.0, 100.0, 150.0, 200.0)
SENSITIVITY_TANK_CAPACITIES_L = (1000.0, 2500.0, 5000.0, 10000.0)
SENSITIVITY_COLLECTION_EFFICIENCIES = (0.70, 0.80, 0.90)
SENSITIVITY_DAILY_DEMANDS_L = (50.0, 100.0, 150.0, 200.0)
SENSITIVITY_INITIAL_STORAGE_FRACTIONS = (0.0, 0.50, 1.0)

