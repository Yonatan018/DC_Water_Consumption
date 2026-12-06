
import math
from pathlib import Path
from collections import Counter

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ThirstFlop_EU.experiment_config import (
    STRESS_LEVEL,
    WORKLOAD_NAME,
    WORKLOAD_SLUG,
)


# ============================================================
# 1. GENERAL CONFIGURATION
# ============================================================

ROOT = Path(__file__).resolve().parent
TRACE_DIR = ROOT / "traces" / f"{WORKLOAD_SLUG}-workload"
TRACE_DIR.mkdir(parents=True, exist_ok=True)

START_DATE = "2023-01-01T00:00:00Z"
DURATION_DAYS = 365
RANDOM_SEED = 42

# Fragment resolution.
# Each task's resource usage is represented in 15-minute intervals.
FRAGMENT_MINUTES = 15

MINUTES_MS = 60_000
HOUR_MS = 60 * MINUTES_MS
DAY_MS = 24 * HOUR_MS
FRAGMENT_MS = FRAGMENT_MINUTES * MINUTES_MS

SLOT_HOURS = FRAGMENT_MINUTES / 60.0

rng = np.random.default_rng(RANDOM_SEED)


# ============================================================
# 2. STRESS LEVEL CONFIGURATION
# ============================================================

# Average task arrivals per hour before daily, weekly,
# seasonal and spike multipliers are applied.

STRESS_LEVELS = {
    "low": 0.75,
    "moderate": 2.0,
    "high": 5.0,
    "extreme": 8.0,
}

if STRESS_LEVEL not in STRESS_LEVELS:
    raise ValueError(f"Unknown stress level: {STRESS_LEVEL}")

BASE_ARRIVALS_PER_HOUR = STRESS_LEVELS[STRESS_LEVEL]

if WORKLOAD_NAME == "Bursty":
    BASE_ARRIVALS_PER_HOUR = 1.82


# ============================================================
# 3. DATA-CENTER TASK RESOURCE CONFIGURATION
# ============================================================

# Retain the resource capacities from the original generator
# initially, to minimise changes to the existing OpenDC setup.

CPU_COUNT = 32
CPU_CAPACITY_MHZ = CPU_COUNT * 2500.0

MEM_CAPACITY_MIB = 65536

GPU_COUNT = 2560
GPU_CAPACITY_MHZ = GPU_COUNT * 1500.0


# ============================================================
# 4. APPLICATION PROFILES
# ============================================================

# Each application has:
# - Probability of being selected
# - Minimum and maximum duration
# - CPU utilisation range
# - GPU utilisation range
# - Whether it requests GPU resources

APPLICATIONS = {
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

# ============================================================
# CPU-INTENSIVE WORKLOAD PROFILE
# ============================================================

CPU_INTENSIVE_PROFILES = {
    "web": {
        "cpu_min": 0.65,
        "cpu_max": 0.80,
    },
    "batch": {
        "cpu_min": 0.75,
        "cpu_max": 0.90,
    },
    "ai_training": {
        "cpu_min": 0.70,
        "cpu_max": 0.85,
    },
    "ai_inference": {
        "cpu_min": 0.65,
        "cpu_max": 0.80,
    },
    "hpc": {
        "cpu_min": 0.80,
        "cpu_max": 0.95,
    },
}


# ============================================================
# GPU-INTENSIVE WORKLOAD PROFILE
# ============================================================

GPU_INTENSIVE_PROFILES = {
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


# ============================================================
# APPLY WORKLOAD-SPECIFIC PROFILES
# ============================================================

if WORKLOAD_NAME == "CPU_Intensive":

    for app_name, overrides in CPU_INTENSIVE_PROFILES.items():
        APPLICATIONS[app_name].update(overrides)

        APPLICATIONS[app_name]["gpu_min"] = 0.0
        APPLICATIONS[app_name]["gpu_max"] = 0.0
        APPLICATIONS[app_name]["uses_gpu"] = False


elif WORKLOAD_NAME == "GPU_Intensive":

    for app_name, overrides in GPU_INTENSIVE_PROFILES.items():
        APPLICATIONS[app_name].update(overrides)


# ============================================================
# APPLICATION SAMPLING CONFIGURATION
# ============================================================

APP_NAMES = list(APPLICATIONS.keys())

APP_WEIGHTS = np.array(
    [APPLICATIONS[name]["weight"] for name in APP_NAMES],
    dtype=float,
)

if not np.isclose(APP_WEIGHTS.sum(), 1.0):
    raise ValueError("Application weights must sum to 1.0")


# ============================================================
# 5. WEEKDAY / WEEKEND CONFIGURATION
# ============================================================

# Monday = 0, Sunday = 6.

WEEKDAY_MULTIPLIER = 1.0
SATURDAY_MULTIPLIER = 0.65
SUNDAY_MULTIPLIER = 0.55


def get_weekday_multiplier(weekday):
    if weekday == 5:
        return SATURDAY_MULTIPLIER

    if weekday == 6:
        return SUNDAY_MULTIPLIER

    return WEEKDAY_MULTIPLIER


# ============================================================
# 6. DAILY AND SEASONAL WORKLOAD PATTERNS
# ============================================================

def get_daily_multiplier(hour):
    """
    Daily workload cycle.

    Lower demand at night.
    Higher demand around noon.

    Range: 0.70 - 1.30
    """

    cycle = 0.5 * (
        1.0 + math.sin(2.0 * math.pi * (hour - 6.0) / 24.0)
    )

    return 0.70 + 0.60 * cycle


def get_seasonal_multiplier(day_of_year):
    """
    Smooth annual workload variation.

    This represents synthetic seasonal workload demand,
    NOT outdoor temperature or cooling behaviour.

    Range: approximately 0.88 - 1.12
    """

    return 1.0 + 0.12 * math.sin(
        2.0 * math.pi * (day_of_year - 80) / 365.0
    )


# ============================================================
# 7. UNEXPECTED WORKLOAD SPIKES
# ============================================================

SPIKE_PROBABILITY_PER_DAY = 0.15

SPIKE_ARRIVAL_MULTIPLIER = 3.0
SPIKE_USAGE_MULTIPLIER = 1.20

SPIKE_MINUTES_MIN = 15
SPIKE_MINUTES_MAX = 60


# Bursty workload configuration
if WORKLOAD_NAME == "Bursty":
    SPIKE_PROBABILITY_PER_DAY = 0.25
    SPIKE_ARRIVAL_MULTIPLIER = 6.0
    SPIKE_MINUTES_MIN = 60
    SPIKE_MINUTES_MAX = 180


def generate_spike_factors(number_of_slots, number_of_days):
    """
    Generate occasional random demand spikes.

    A spike increases both:
    - Task arrival frequency
    - Resource utilisation of tasks arriving during the spike
    """

    factors = np.ones(number_of_slots, dtype=float)

    slots_per_day = DAY_MS // FRAGMENT_MS

    for day in range(number_of_days):

        if rng.random() >= SPIKE_PROBABILITY_PER_DAY:
            continue

        start_slot = int(
            rng.integers(0, slots_per_day)
        )

        duration_minutes = int(
            rng.integers(
                SPIKE_MINUTES_MIN,
                SPIKE_MINUTES_MAX + 1,
            )
        )

        duration_slots = max(
            1,
            math.ceil(duration_minutes / FRAGMENT_MINUTES),
        )

        absolute_start = day * slots_per_day + start_slot

        absolute_end = min(
            absolute_start + duration_slots,
            number_of_slots,
        )

        factors[absolute_start:absolute_end] = SPIKE_ARRIVAL_MULTIPLIER

    return factors


# ============================================================
# 8. GENERATE TASK ARRIVALS
# ============================================================

start_timestamp = pd.Timestamp(START_DATE)

start_ms = int(start_timestamp.timestamp() * 1000)

simulation_end_ms = (
    start_ms + DURATION_DAYS * DAY_MS
)

number_of_slots = (
    DURATION_DAYS * DAY_MS // FRAGMENT_MS
)

spike_factors = generate_spike_factors(
    number_of_slots,
    DURATION_DAYS,
)

tasks = []
fragments = []
metadata = []

task_id = 0

application_counts = Counter()

print("Generating synthetic workload...")
print(f"Duration: {DURATION_DAYS} days")
print(f"Stress level: {STRESS_LEVEL}")
print(f"Base arrivals/hour: {BASE_ARRIVALS_PER_HOUR}")
print()


for slot in range(number_of_slots):

    slot_start_ms = start_ms + slot * FRAGMENT_MS

    current_time = pd.Timestamp(
        slot_start_ms,
        unit="ms",
        tz="UTC",
    )

    hour = (
        current_time.hour
        + current_time.minute / 60.0
    )

    weekday_multiplier = get_weekday_multiplier(
        current_time.weekday()
    )

    daily_multiplier = get_daily_multiplier(hour)

    seasonal_multiplier = get_seasonal_multiplier(
        current_time.day_of_year
    )

    spike_factor = spike_factors[slot]

    # Combine the different workload patterns.
    arrival_rate = (
        BASE_ARRIVALS_PER_HOUR
        * daily_multiplier
        * weekday_multiplier
        * seasonal_multiplier
        * spike_factor
    )

    # Poisson arrivals within this 15-minute interval.
    expected_arrivals = arrival_rate * SLOT_HOURS

    arrivals = int(
        rng.poisson(expected_arrivals)
    )

    for _ in range(arrivals):

        # Random submission time within the current interval.
        submission_ms = (
            slot_start_ms
            + int(rng.integers(0, FRAGMENT_MS))
        )

        # Select application type.
        app_name = str(
            rng.choice(APP_NAMES, p=APP_WEIGHTS)
        )

        profile = APPLICATIONS[app_name]

        # Task duration is a multiple of 15 minutes.
        min_units = math.ceil(
            profile["duration_min"] / FRAGMENT_MINUTES
        )

        max_units = (
            profile["duration_max"] // FRAGMENT_MINUTES
        )

        duration_units = int(
            rng.integers(min_units, max_units + 1)
        )

        duration_ms = duration_units * FRAGMENT_MS

        # Do not let tasks extend beyond the simulation year.
        duration_ms = min(
            duration_ms,
            simulation_end_ms - submission_ms,
        )

        if duration_ms <= 0:
            continue

        # Base CPU/GPU utilisation for this application.
        base_cpu_util = float(
            rng.uniform(
                profile["cpu_min"],
                profile["cpu_max"],
            )
        )

        base_gpu_util = float(
            rng.uniform(
                profile["gpu_min"],
                profile["gpu_max"],
            )
        )

        # Resource demand also varies with time.
        usage_multiplier = (
            0.85 + 0.15 * daily_multiplier
        )

        if spike_factor > 1.0:
            usage_multiplier *= SPIKE_USAGE_MULTIPLIER

        # Application GPU request.
        if profile["uses_gpu"]:
            task_gpu_count = GPU_COUNT
            task_gpu_capacity = GPU_CAPACITY_MHZ
        else:
            task_gpu_count = 0
            task_gpu_capacity = 0.0

        # ----------------------------------------------------
        # Create OpenDC task record.
        # ----------------------------------------------------

        tasks.append({
            "id": task_id,
            "submission_time": submission_ms,
            "duration": duration_ms,
            "cpu_count": CPU_COUNT,
            "cpu_capacity": CPU_CAPACITY_MHZ,
            "mem_capacity": MEM_CAPACITY_MIB,
            "gpu_count": task_gpu_count,
            "gpu_capacity": task_gpu_capacity,
        })

        # ----------------------------------------------------
        # Create resource-usage fragments.
        #
        # A long task gets multiple fragments.
        # Each fragment represents up to 15 minutes.
        # ----------------------------------------------------

        remaining_ms = duration_ms

        while remaining_ms > 0:

            fragment_duration = min(
                FRAGMENT_MS,
                remaining_ms,
            )

            # Small random variations during execution.
            cpu_noise = float(
                rng.uniform(0.90, 1.10)
            )

            gpu_noise = float(
                rng.uniform(0.90, 1.10)
            )

            cpu_util = min(
                1.0,
                base_cpu_util
                * usage_multiplier
                * cpu_noise,
            )

            gpu_util = min(
                1.0,
                base_gpu_util
                * usage_multiplier
                * gpu_noise,
            )

            cpu_usage = (
                CPU_CAPACITY_MHZ * cpu_util
            )

            gpu_usage = (
                task_gpu_capacity * gpu_util
            )

            fragments.append({
                "id": task_id,
                "duration": fragment_duration,
                "cpu_usage": cpu_usage,
                "gpu_usage": gpu_usage,
            })

            remaining_ms -= fragment_duration

        # ----------------------------------------------------
        # Save metadata separately.
        # This CSV is for analysis, not OpenDC input.
        # ----------------------------------------------------

        metadata.append({
            "id": task_id,
            "application_type": app_name,
            "submission_time": pd.to_datetime(
                submission_ms,
                unit="ms",
                utc=True,
            ),
            "duration_minutes": duration_ms / MINUTES_MS,
            "base_cpu_utilisation": base_cpu_util,
            "base_gpu_utilisation": base_gpu_util,
            "spike_active_at_arrival": spike_factor > 1.0,
        })

        application_counts[app_name] += 1

        task_id += 1


# ============================================================
# 9. CREATE DATAFRAMES
# ============================================================

# ============================================================
# 8A. ADD CALENDAR-YEAR BOUNDARY MARKER TASKS
# ============================================================

# These two tiny tasks anchor the simulation to the complete
# calendar year without shifting the original workload timestamps.
#
# Start marker: 2023-01-01 00:00:00.000 UTC
# End marker:   2023-12-31 23:59:59.999 UTC
# Both tasks last exactly 1 millisecond.

year_start = pd.Timestamp(START_DATE)

if year_start.tzinfo is None:
    year_start = year_start.tz_localize("UTC")
else:
    year_start = year_start.tz_convert("UTC")

year_end = year_start + pd.Timedelta(days=DURATION_DAYS)

year_start_ms = year_start.value // 1_000_000
year_end_ms = year_end.value // 1_000_000

boundary_markers = [
    ("start", year_start_ms),
    ("end", year_end_ms - 1),
]

MARKER_CPU_COUNT = 1
MARKER_CPU_CAPACITY_MHZ = 2500.0
MARKER_CPU_USAGE_MHZ = 1.0
MARKER_MEMORY_MIB = 1
MARKER_DURATION_MS = 1

for marker_name, marker_submission_ms in boundary_markers:

    marker_id = task_id

    # OpenDC task record.
    tasks.append({
        "id": marker_id,
        "submission_time": marker_submission_ms,
        "duration": MARKER_DURATION_MS,
        "cpu_count": MARKER_CPU_COUNT,
        "cpu_capacity": MARKER_CPU_CAPACITY_MHZ,
        "mem_capacity": MARKER_MEMORY_MIB,
        "gpu_count": 0,
        "gpu_capacity": 0.0,
    })

    # Corresponding resource-usage fragment.
    fragments.append({
        "id": marker_id,
        "duration": MARKER_DURATION_MS,
        "cpu_usage": MARKER_CPU_USAGE_MHZ,
        "gpu_usage": 0.0,
    })

    # Identify boundary markers separately in analysis metadata.
    metadata.append({
        "id": marker_id,
        "application_type": "boundary_marker",
        "submission_time": pd.to_datetime(
            marker_submission_ms,
            unit="ms",
            utc=True,
        ),
        "duration_minutes": (
            MARKER_DURATION_MS / MINUTES_MS
        ),
        "base_cpu_utilisation": (
            MARKER_CPU_USAGE_MHZ / MARKER_CPU_CAPACITY_MHZ
        ),
        "base_gpu_utilisation": 0.0,
        "spike_active_at_arrival": False,
    })

    task_id += 1

print("Added 2 calendar-year boundary marker tasks.")
print(f"Simulation start: {year_start}")
print(f"Simulation end:   {year_end}")

tasks_df = pd.DataFrame(tasks)

fragments_df = pd.DataFrame(fragments)

metadata_df = pd.DataFrame(metadata)

if tasks_df.empty:
    raise RuntimeError(
        "No tasks generated. Increase the arrival rate."
    )

# Convert timestamps into the same naive millisecond
# timestamp format used by the original generator.
tasks_df["submission_time"] = pd.to_datetime(
    tasks_df["submission_time"],
    unit="ms",
)

# Sort records for easier inspection.
tasks_df = tasks_df.sort_values(
    "submission_time"
).reset_index(drop=True)

fragments_df = fragments_df.reset_index(drop=True)


# ============================================================
# 10. OPEN DC PARQUET SCHEMAS
# ============================================================

tasks_schema = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("submission_time", pa.timestamp("ms"), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_count", pa.int32(), nullable=False),
    pa.field("cpu_capacity", pa.float64(), nullable=False),
    pa.field("mem_capacity", pa.int64(), nullable=False),
    pa.field("gpu_count", pa.int32(), nullable=True),
    pa.field("gpu_capacity", pa.float64(), nullable=True),
])

frag_schema = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_usage", pa.float64(), nullable=False),
    pa.field("gpu_usage", pa.float64(), nullable=True),
])


# ============================================================
# 11. VALIDATE GENERATED TASKS AND FRAGMENTS
# ============================================================

# Every task must have corresponding fragments.
task_ids = set(tasks_df["id"].tolist())

fragment_ids = set(fragments_df["id"].tolist())

assert task_ids == fragment_ids, (
    "Task IDs and fragment IDs do not match."
)

# Total fragment duration must equal task duration.
fragment_durations = (
    fragments_df
    .groupby("id")["duration"]
    .sum()
)

task_durations = tasks_df.set_index("id")["duration"]

assert (
    fragment_durations.sort_index()
    == task_durations.sort_index()
).all(), "Fragment durations do not match task durations."

assert (
    tasks_df["duration"] > 0
).all()

assert (
    fragments_df["cpu_usage"] >= 0
).all()

assert (
    fragments_df["gpu_usage"] >= 0
).all()

assert (
    fragments_df["cpu_usage"] <= CPU_CAPACITY_MHZ
).all()

assert (
    fragments_df["gpu_usage"] <= GPU_CAPACITY_MHZ
).all()

assert (
    tasks_df["submission_time"].is_monotonic_increasing
)


# ============================================================
# 12. EXPORT OPEN DC PARQUET FILES
# ============================================================

tasks_table = pa.Table.from_pandas(
    tasks_df,
    schema=tasks_schema,
    preserve_index=False,
)

fragments_table = pa.Table.from_pandas(
    fragments_df,
    schema=frag_schema,
    preserve_index=False,
)

pq.write_table(
    tasks_table,
    TRACE_DIR / "tasks.parquet",
)

pq.write_table(
    fragments_table,
    TRACE_DIR / "fragments.parquet",
)


# ============================================================
# 13. EXPORT ADDITIONAL ANALYSIS METADATA
# ============================================================

metadata_df.to_csv(
    TRACE_DIR / "task_metadata.csv",
    index=False,
)


# ============================================================
# 14. GENERATE WORKLOAD SUMMARY
# ============================================================

# Calculate maximum concurrent tasks.
events = []

for task in tasks:
    task_start = task["submission_time"]
    task_end = task_start + task["duration"]

    events.append((task_start, 1))
    events.append((task_end, -1))

# Process task endings before task starts at the same timestamp.
events.sort(key=lambda event: (event[0], event[1]))

active_tasks = 0
max_concurrent_tasks = 0

for _, change in events:
    active_tasks += change

    max_concurrent_tasks = max(
        max_concurrent_tasks,
        active_tasks,
    )

average_duration = (
    tasks_df["duration"].mean() / MINUTES_MS
)

actual_arrival_rate = (
    len(tasks_df) / DURATION_DAYS / 24
)

print()
print("=" * 60)
print("SYNTHETIC WORKLOAD GENERATION SUMMARY")
print("=" * 60)

print(f"Simulation duration:       {DURATION_DAYS} days")
print(f"Stress level:              {STRESS_LEVEL}")
print(f"Random seed:               {RANDOM_SEED}")
print(f"Task count:                {len(tasks_df):,}")
print(f"Fragment count:            {len(fragments_df):,}")
print(f"Average task duration:     {average_duration:.2f} minutes")
print(f"Average arrivals/hour:     {actual_arrival_rate:.2f}")
print(f"Maximum concurrent tasks:  {max_concurrent_tasks:,}")

print()
print("APPLICATION DISTRIBUTION")

for app_name in APP_NAMES:

    count = application_counts[app_name]

    percentage = (
        count / len(tasks_df) * 100
    )

    print(
        f"{app_name:18s}: {count:8,} tasks "
        f"({percentage:5.1f}%)"
    )

print()
print(f"OpenDC traces saved to: {TRACE_DIR}")
print("Generated files:")
print("  - tasks.parquet")
print("  - fragments.parquet")
print("  - task_metadata.csv")

print()
print("All generator validation checks passed.")
print("=" * 60)

