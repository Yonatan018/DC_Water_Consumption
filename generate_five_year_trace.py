import os
import math
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

rng = np.random.default_rng(42)  # Deterministic seed (NFR3)
out_dir = "traces/5yr-workload-2020-2025"
os.makedirs(out_dir, exist_ok=True)

dates = pd.date_range("2020-01-01", "2024-12-31", freq="D", tz="UTC")
day_ms = 86_400_000

tasks = []
fragments = []
task_id = 0

for d_idx, dt in enumerate(dates):
    start_ms = int(dt.timestamp() * 1000)

    # Multi-year growth (e.g., 1.0x in 2020 -> 1.8x by end of 2024)
    year_growth = 1.0 + 0.8 * (d_idx / len(dates))
    # Annual seasonality + weekday/weekend pattern
    seasonal = 0.85 + 0.15 * math.sin(2 * math.pi * (dt.dayofyear - 80) / 365.25)
    weekday_factor = 1.0 if dt.dayofweek < 5 else 0.65
    # Occasional burst days (5% chance of 1.5x load spike)
    burst = 1.5 if rng.random() < 0.05 else 1.0

    # Submit 2 to 8 concurrent daily tasks across the 4-host cluster
    daily_intensity = min(1.0, 0.35 * year_growth * seasonal * weekday_factor * burst)
    num_tasks_today = max(2, min(8, int(round(daily_intensity * 8))))

    for _ in range(num_tasks_today):
        cpu_cores = 48
        cpu_cap_mhz = cpu_cores * 2500.0
        gpu_cores = 5120
        gpu_cap_mhz = gpu_cores * 1500.0
        util = float(np.clip(daily_intensity + rng.normal(0, 0.08), 0.15, 0.98))

        tasks.append({
            "id": task_id,
            "submission_time": start_ms,
            "duration": day_ms,
            "cpu_count": cpu_cores,
            "cpu_capacity": cpu_cap_mhz,
            "mem_capacity": 131072,  # 128 GiB in MiB
            "gpu_count": gpu_cores,
            "gpu_capacity": gpu_cap_mhz,
        })
        fragments.append({
            "id": task_id,
            "duration": day_ms,
            "cpu_usage": cpu_cap_mhz * util,
            "gpu_usage": gpu_cap_mhz * util,
        })
        task_id += 1

tasks_df = pd.DataFrame(tasks)
tasks_df["submission_time"] = pd.to_datetime(tasks_df["submission_time"], unit="ms")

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

pq.write_table(pa.Table.from_pandas(tasks_df, schema=tasks_schema, preserve_index=False), f"{out_dir}/tasks.parquet")
pq.write_table(pa.Table.from_pandas(pd.DataFrame(fragments), schema=frag_schema, preserve_index=False), f"{out_dir}/fragments.parquet")

print(f"Created 5-year daily trace: {len(dates)} days, {task_id:,} tasks in {out_dir}/")