from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import pyarrow as pa

# ============================================================
# PATHS & SIMULATION SPAN
# ============================================================

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent

START_DATE = "2023-01-01T00:00:00Z"
DURATION_DAYS = 365
RANDOM_SEED = 42
FRAGMENT_MINUTES = 15

# ============================================================
# TIME UNIT CONVERSIONS
# ============================================================

MINUTES_MS = 60_000
HOUR_MS = 60 * MINUTES_MS
DAY_MS = 24 * HOUR_MS
FRAGMENT_MS = FRAGMENT_MINUTES * MINUTES_MS
SLOT_HOURS = FRAGMENT_MINUTES / 60.0

# ============================================================
# STRESS LEVELS & TASK RESOURCE CAPACITIES (MATCHING dc_linear.json)
# ============================================================

STRESS_LEVELS: dict[str, float] = {
    "low": 0.75,
    "moderate": 2.0,
    "high": 5.0,
    "extreme": 8.0,
}

DC_CLUSTER_COUNT = 8
DC_HOSTS_PER_CLUSTER = 24
DC_TOTAL_HOSTS = DC_CLUSTER_COUNT * DC_HOSTS_PER_CLUSTER  # 192

HOST_CPU_SOCKETS = 2
HOST_CPU_CORES_PER_SOCKET = 96
HOST_CPU_SPEED_MHZ = 2800.0  # 2.8 GHz Intel

HOST_GPU_COUNT = 2
HOST_GPU_CORES_PER_GPU = 5120
HOST_GPU_SPEED_MHZ = 1500.0  # 1.5 GHz

CPU_COUNT = HOST_CPU_SOCKETS * HOST_CPU_CORES_PER_SOCKET  # 192
CPU_CAPACITY_MHZ = CPU_COUNT * HOST_CPU_SPEED_MHZ  # 537600.0
MEM_CAPACITY_MIB = 192 * 1024  # 196608 MiB (192 GiB)

GPU_COUNT = HOST_GPU_COUNT * HOST_GPU_CORES_PER_GPU  # 10240
GPU_CAPACITY_MHZ = GPU_COUNT * HOST_GPU_SPEED_MHZ  # 15360000.0

# Calendar-year boundary marker constants
MARKER_CPU_COUNT = 1
MARKER_CPU_CAPACITY_MHZ = HOST_CPU_SPEED_MHZ  # 2800.0
MARKER_CPU_USAGE_MHZ = 1.0
MARKER_MEMORY_MIB = 1
MARKER_DURATION_MS = 1

# ============================================================
# DEFAULT SPIKE & TEMPORAL CONSTANTS
# ============================================================

WEEKDAY_MULTIPLIER = 1.0
SATURDAY_MULTIPLIER = 0.65
SUNDAY_MULTIPLIER = 0.55

DEFAULT_SPIKE_PROBABILITY_PER_DAY = 0.15
DEFAULT_SPIKE_ARRIVAL_MULTIPLIER = 3.0
DEFAULT_SPIKE_USAGE_MULTIPLIER = 1.20
DEFAULT_SPIKE_MINUTES_MIN = 15
DEFAULT_SPIKE_MINUTES_MAX = 60

BURSTY_OVERRIDES: dict[str, float | int] = {
    "base_arrivals_per_hour": 1.82,
    "spike_probability_per_day": 0.25,
    "spike_arrival_multiplier": 6.0,
    "spike_minutes_min": 60,
    "spike_minutes_max": 180,
}

TRAFFIC_REGIMES: dict[str, dict[str, float | int]] = {
    "low": {
        "base_arrivals_per_hour": STRESS_LEVELS["low"],
        "spike_probability_per_day": DEFAULT_SPIKE_PROBABILITY_PER_DAY,
        "spike_arrival_multiplier": DEFAULT_SPIKE_ARRIVAL_MULTIPLIER,
        "spike_minutes_min": DEFAULT_SPIKE_MINUTES_MIN,
        "spike_minutes_max": DEFAULT_SPIKE_MINUTES_MAX,
    },
    "moderate": {
        "base_arrivals_per_hour": STRESS_LEVELS["moderate"],
        "spike_probability_per_day": DEFAULT_SPIKE_PROBABILITY_PER_DAY,
        "spike_arrival_multiplier": DEFAULT_SPIKE_ARRIVAL_MULTIPLIER,
        "spike_minutes_min": DEFAULT_SPIKE_MINUTES_MIN,
        "spike_minutes_max": DEFAULT_SPIKE_MINUTES_MAX,
    },
    "high": {
        "base_arrivals_per_hour": STRESS_LEVELS["high"],
        "spike_probability_per_day": DEFAULT_SPIKE_PROBABILITY_PER_DAY,
        "spike_arrival_multiplier": DEFAULT_SPIKE_ARRIVAL_MULTIPLIER,
        "spike_minutes_min": DEFAULT_SPIKE_MINUTES_MIN,
        "spike_minutes_max": DEFAULT_SPIKE_MINUTES_MAX,
    },
    "extreme": {
        "base_arrivals_per_hour": STRESS_LEVELS["extreme"],
        "spike_probability_per_day": DEFAULT_SPIKE_PROBABILITY_PER_DAY,
        "spike_arrival_multiplier": DEFAULT_SPIKE_ARRIVAL_MULTIPLIER,
        "spike_minutes_min": DEFAULT_SPIKE_MINUTES_MIN,
        "spike_minutes_max": DEFAULT_SPIKE_MINUTES_MAX,
    },
    "bursty": dict(BURSTY_OVERRIDES),
}

# ============================================================
# APPLICATION & WORKLOAD PROFILES
# ============================================================

BASE_APPLICATIONS: dict[str, dict] = {
    "web": {
        "weight": 0.35,
        "duration_min": 15,
        "duration_max": 60,
        "cpu_min": 0.20,
        "cpu_max": 0.45,
        "gpu_min": 0.00,
        "gpu_max": 0.02,
        "uses_gpu": False,
    },
    "batch": {
        "weight": 0.20,
        "duration_min": 30,
        "duration_max": 180,
        "cpu_min": 0.55,
        "cpu_max": 0.85,
        "gpu_min": 0.00,
        "gpu_max": 0.00,
        "uses_gpu": False,
    },
    "ai_training": {
        "weight": 0.15,
        "duration_min": 60,
        "duration_max": 360,
        "cpu_min": 0.35,
        "cpu_max": 0.60,
        "gpu_min": 0.65,
        "gpu_max": 0.95,
        "uses_gpu": True,
    },
    "ai_inference": {
        "weight": 0.20,
        "duration_min": 15,
        "duration_max": 60,
        "cpu_min": 0.25,
        "cpu_max": 0.50,
        "gpu_min": 0.35,
        "gpu_max": 0.70,
        "uses_gpu": True,
    },
    "hpc": {
        "weight": 0.10,
        "duration_min": 60,
        "duration_max": 240,
        "cpu_min": 0.70,
        "cpu_max": 0.95,
        "gpu_min": 0.25,
        "gpu_max": 0.60,
        "uses_gpu": True,
    },
}

CPU_INTENSIVE_PROFILES: dict[str, dict] = {
    "web": {"cpu_min": 0.65, "cpu_max": 0.80},
    "batch": {"cpu_min": 0.75, "cpu_max": 0.90},
    "ai_training": {"cpu_min": 0.70, "cpu_max": 0.85},
    "ai_inference": {"cpu_min": 0.65, "cpu_max": 0.80},
    "hpc": {"cpu_min": 0.80, "cpu_max": 0.95},
}

GPU_INTENSIVE_PROFILES: dict[str, dict] = {
    "web": {
        "weight": 0.10,
        "cpu_min": 0.20,
        "cpu_max": 0.40,
        "gpu_min": 0.00,
        "gpu_max": 0.00,
        "uses_gpu": False,
    },
    "batch": {
        "weight": 0.10,
        "cpu_min": 0.40,
        "cpu_max": 0.60,
        "gpu_min": 0.00,
        "gpu_max": 0.00,
        "uses_gpu": False,
    },
    "ai_training": {
        "weight": 0.35,
        "cpu_min": 0.25,
        "cpu_max": 0.45,
        "gpu_min": 0.80,
        "gpu_max": 0.95,
        "uses_gpu": True,
    },
    "ai_inference": {
        "weight": 0.30,
        "cpu_min": 0.20,
        "cpu_max": 0.40,
        "gpu_min": 0.70,
        "gpu_max": 0.90,
        "uses_gpu": True,
    },
    "hpc": {
        "weight": 0.15,
        "cpu_min": 0.40,
        "cpu_max": 0.60,
        "gpu_min": 0.65,
        "gpu_max": 0.85,
        "uses_gpu": True,
    },
}


def resolve_workload_settings(workload_name: str, stress_level: str) -> dict:
    """Return resolved arrival rate, spike settings, and application profiles."""
    if workload_name == "Bursty":
        workload_name = "Baseline"
        stress_level = "bursty"

    if stress_level not in TRAFFIC_REGIMES:
        raise ValueError(f"Unknown stress level / regime: {stress_level}")

    apps = deepcopy(BASE_APPLICATIONS)

    if workload_name == "CPU_Intensive":
        for app_name, overrides in CPU_INTENSIVE_PROFILES.items():
            apps[app_name].update(overrides)
            apps[app_name]["gpu_min"] = 0.0
            apps[app_name]["gpu_max"] = 0.0
            apps[app_name]["uses_gpu"] = False
    elif workload_name == "GPU_Intensive":
        for app_name, overrides in GPU_INTENSIVE_PROFILES.items():
            apps[app_name].update(overrides)
    elif workload_name != "Baseline":
        raise ValueError(f"Unknown workload profile: {workload_name}")

    regime = TRAFFIC_REGIMES[stress_level]
    return {
        "base_arrivals_per_hour": float(regime["base_arrivals_per_hour"]),
        "spike_probability_per_day": float(regime["spike_probability_per_day"]),
        "spike_arrival_multiplier": float(regime["spike_arrival_multiplier"]),
        "spike_usage_multiplier": float(DEFAULT_SPIKE_USAGE_MULTIPLIER),
        "spike_minutes_min": int(regime["spike_minutes_min"]),
        "spike_minutes_max": int(regime["spike_minutes_max"]),
        "applications": apps,
    }


# ============================================================
# OPEN DC PARQUET SCHEMAS
# ============================================================

TASKS_SCHEMA = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("submission_time", pa.timestamp("ms"), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_count", pa.int32(), nullable=False),
    pa.field("cpu_capacity", pa.float64(), nullable=False),
    pa.field("mem_capacity", pa.int64(), nullable=False),
    pa.field("gpu_count", pa.int32(), nullable=True),
    pa.field("gpu_capacity", pa.float64(), nullable=True),
])

FRAG_SCHEMA = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_usage", pa.float64(), nullable=False),
    pa.field("gpu_usage", pa.float64(), nullable=True),
])
