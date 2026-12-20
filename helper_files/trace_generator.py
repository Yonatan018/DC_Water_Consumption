from __future__ import annotations

import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from helper_files.traces_constants import (
    CPU_CAPACITY_MHZ,
    CPU_COUNT,
    DURATION_DAYS,
    FRAGMENT_MINUTES,
    FRAGMENT_MS,
    FRAG_SCHEMA,
    GPU_CAPACITY_MHZ,
    GPU_COUNT,
    MARKER_CPU_CAPACITY_MHZ,
    MARKER_CPU_COUNT,
    MARKER_CPU_USAGE_MHZ,
    MARKER_DURATION_MS,
    MARKER_MEMORY_MIB,
    MEM_CAPACITY_MIB,
    MINUTES_MS,
    RANDOM_SEED,
    TASKS_SCHEMA,
    resolve_workload_settings,
)
from helper_files.trace_time import (
    build_time_bounds,
    compute_slot_expected_arrivals,
    generate_spike_factors,
)


def _append_boundary_markers(
        tasks: list[dict],
        fragments: list[dict],
        metadata: list[dict],
        start_ms: int,
        end_ms: int,
        next_task_id: int,
) -> int:
    """Anchor the trace to the exact calendar year with two 1 ms marker tasks."""
    boundary_markers = [
        ("start", start_ms),
        ("end", end_ms - 1),
    ]

    for _, marker_submission_ms in boundary_markers:
        tasks.append({
            "id": next_task_id,
            "submission_time": marker_submission_ms,
            "duration": MARKER_DURATION_MS,
            "cpu_count": MARKER_CPU_COUNT,
            "cpu_capacity": MARKER_CPU_CAPACITY_MHZ,
            "mem_capacity": MARKER_MEMORY_MIB,
            "gpu_count": 0,
            "gpu_capacity": 0.0,
        })
        fragments.append({
            "id": next_task_id,
            "duration": MARKER_DURATION_MS,
            "cpu_usage": MARKER_CPU_USAGE_MHZ,
            "gpu_usage": 0.0,
        })
        metadata.append({
            "id": next_task_id,
            "application_type": "boundary_marker",
            "submission_time": pd.to_datetime(marker_submission_ms, unit="ms", utc=True),
            "duration_minutes": MARKER_DURATION_MS / MINUTES_MS,
            "base_cpu_utilisation": MARKER_CPU_USAGE_MHZ / MARKER_CPU_CAPACITY_MHZ,
            "base_gpu_utilisation": 0.0,
            "spike_active_at_arrival": False,
        })
        next_task_id += 1

    return next_task_id


def _validate_trace_dataframes(tasks_df: pd.DataFrame, fragments_df: pd.DataFrame) -> None:
    """Validate task/fragment alignment, duration sums, and non-negative resource bounds."""
    if tasks_df.empty:
        raise RuntimeError("No tasks generated. Increase the arrival rate.")

    assert set(tasks_df["id"].tolist()) == set(fragments_df["id"].tolist()), (
        "Task IDs and fragment IDs do not match."
    )

    fragment_durations = fragments_df.groupby("id")["duration"].sum()
    task_durations = tasks_df.set_index("id")["duration"]
    assert (fragment_durations.sort_index() == task_durations.sort_index()).all(), (
        "Fragment durations do not match task durations."
    )

    assert (tasks_df["duration"] > 0).all()
    assert (fragments_df["cpu_usage"] >= 0).all()
    assert (fragments_df["gpu_usage"] >= 0).all()
    assert (fragments_df["cpu_usage"] <= CPU_CAPACITY_MHZ).all()
    assert (fragments_df["gpu_usage"] <= GPU_CAPACITY_MHZ).all()
    assert tasks_df["submission_time"].is_monotonic_increasing


def _compute_max_concurrent_tasks(tasks: list[dict]) -> int:
    events: list[tuple[int, int]] = []
    for task in tasks:
        t_start = int(task["submission_time"])
        events.append((t_start, 1))
        events.append((t_start + int(task["duration"]), -1))

    events.sort(key=lambda event: (event[0], event[1]))
    active = 0
    max_active = 0
    for _, delta in events:
        active += delta
        max_active = max(max_active, active)
    return max_active


def generate_workload_trace(
        workload_name: str,
        workload_slug: str,
        stress_level: str,
        trace_dir: Path,
        seed: int = RANDOM_SEED,
) -> None:
    """Generate, validate, and export tasks.parquet, fragments.parquet, and task_metadata.csv."""
    trace_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)

    cfg = resolve_workload_settings(workload_name, stress_level)
    apps = cfg["applications"]
    app_names = list(apps.keys())
    app_weights = np.array([apps[name]["weight"] for name in app_names], dtype=float)

    if not np.isclose(app_weights.sum(), 1.0):
        raise ValueError("Application weights must sum to 1.0")

    bounds = build_time_bounds()
    start_ms = int(bounds["start_ms"])
    end_ms = int(bounds["end_ms"])
    number_of_slots = int(bounds["number_of_slots"])

    spike_factors = generate_spike_factors(
        rng=rng,
        number_of_slots=number_of_slots,
        number_of_days=DURATION_DAYS,
        spike_probability_per_day=cfg["spike_probability_per_day"],
        spike_arrival_multiplier=cfg["spike_arrival_multiplier"],
        spike_minutes_min=cfg["spike_minutes_min"],
        spike_minutes_max=cfg["spike_minutes_max"],
    )

    tasks: list[dict] = []
    fragments: list[dict] = []
    metadata: list[dict] = []
    application_counts: Counter[str] = Counter()
    task_id = 0

    print("Generating synthetic workload...")
    print(f"Duration: {DURATION_DAYS} days")
    print(f"Profile / regime: {workload_name} ({stress_level})")
    print(f"Base arrivals/hour: {cfg['base_arrivals_per_hour']}\n")

    for slot in range(number_of_slots):
        slot_start_ms = start_ms + slot * FRAGMENT_MS
        spike_factor = float(spike_factors[slot])

        expected_arrivals, daily_mult = compute_slot_expected_arrivals(
            slot_start_ms=slot_start_ms,
            base_arrivals_per_hour=cfg["base_arrivals_per_hour"],
            spike_factor=spike_factor,
        )
        arrivals = int(rng.poisson(expected_arrivals))

        for _ in range(arrivals):
            submission_ms = slot_start_ms + int(rng.integers(0, FRAGMENT_MS))
            app_name = str(rng.choice(app_names, p=app_weights))
            profile = apps[app_name]

            min_units = math.ceil(profile["duration_min"] / FRAGMENT_MINUTES)
            max_units = profile["duration_max"] // FRAGMENT_MINUTES
            duration_ms = min(
                int(rng.integers(min_units, max_units + 1)) * FRAGMENT_MS,
                end_ms - submission_ms,
                )
            if duration_ms <= 0:
                continue

            base_cpu_util = float(rng.uniform(profile["cpu_min"], profile["cpu_max"]))
            base_gpu_util = float(rng.uniform(profile["gpu_min"], profile["gpu_max"]))

            usage_mult = 0.85 + 0.15 * daily_mult
            if spike_factor > 1.0:
                usage_mult *= cfg["spike_usage_multiplier"]

            task_gpu_count = GPU_COUNT if profile["uses_gpu"] else 0
            task_gpu_capacity = GPU_CAPACITY_MHZ if profile["uses_gpu"] else 0.0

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

            remaining_ms = duration_ms
            while remaining_ms > 0:
                frag_dur = min(FRAGMENT_MS, remaining_ms)
                cpu_util = min(1.0, base_cpu_util * usage_mult * float(rng.uniform(0.90, 1.10)))
                gpu_util = min(1.0, base_gpu_util * usage_mult * float(rng.uniform(0.90, 1.10)))

                fragments.append({
                    "id": task_id,
                    "duration": frag_dur,
                    "cpu_usage": CPU_CAPACITY_MHZ * cpu_util,
                    "gpu_usage": task_gpu_capacity * gpu_util,
                })
                remaining_ms -= frag_dur

            metadata.append({
                "id": task_id,
                "application_type": app_name,
                "submission_time": pd.to_datetime(submission_ms, unit="ms", utc=True),
                "duration_minutes": duration_ms / MINUTES_MS,
                "base_cpu_utilisation": base_cpu_util,
                "base_gpu_utilisation": base_gpu_util,
                "spike_active_at_arrival": spike_factor > 1.0,
            })

            application_counts[app_name] += 1
            task_id += 1

    _append_boundary_markers(tasks, fragments, metadata, start_ms, end_ms, task_id)
    print("Added 2 calendar-year boundary marker tasks.")
    print(f"Simulation start: {bounds['year_start']}")
    print(f"Simulation end:   {bounds['year_end']}")

    tasks_df = pd.DataFrame(tasks)
    tasks_df["submission_time"] = pd.to_datetime(tasks_df["submission_time"], unit="ms")
    tasks_df = tasks_df.sort_values("submission_time").reset_index(drop=True)

    fragments_df = pd.DataFrame(fragments).reset_index(drop=True)
    metadata_df = pd.DataFrame(metadata)

    _validate_trace_dataframes(tasks_df, fragments_df)

    pq.write_table(
        pa.Table.from_pandas(tasks_df, schema=TASKS_SCHEMA, preserve_index=False),
        trace_dir / "tasks.parquet",
        )
    pq.write_table(
        pa.Table.from_pandas(fragments_df, schema=FRAG_SCHEMA, preserve_index=False),
        trace_dir / "fragments.parquet",
        )
    metadata_df.to_csv(trace_dir / "task_metadata.csv", index=False)

    max_concurrent = _compute_max_concurrent_tasks(tasks)
    avg_duration = tasks_df["duration"].mean() / MINUTES_MS
    actual_arrival_rate = len(tasks_df) / DURATION_DAYS / 24

    print("\n" + "=" * 60)
    print("SYNTHETIC WORKLOAD GENERATION SUMMARY")
    print("=" * 60)
    print(f"Simulation duration:       {DURATION_DAYS} days")
    print(f"Profile / regime:          {workload_name} ({stress_level})")
    print(f"Random seed:               {seed}")
    print(f"Task count:                {len(tasks_df):,}")
    print(f"Fragment count:            {len(fragments_df):,}")
    print(f"Average task duration:     {avg_duration:.2f} minutes")
    print(f"Average arrivals/hour:     {actual_arrival_rate:.2f}")
    print(f"Maximum concurrent tasks:  {max_concurrent:,}\n")
    print("APPLICATION DISTRIBUTION")
    for app_name in app_names:
        count = application_counts[app_name]
        pct = count / len(tasks_df) * 100
        print(f"{app_name:18s}: {count:8,} tasks ({pct:5.1f}%)")
    print(f"\nOpenDC traces saved to: {trace_dir}")
    print("All generator validation checks passed.")
    print("=" * 60)
