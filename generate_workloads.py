import os
import math
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

TASKS_SCHEMA = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("name", pa.string(), nullable=True),
    pa.field("submission_time", pa.timestamp("ms"), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_count", pa.int32(), nullable=False),
    pa.field("cpu_capacity", pa.float64(), nullable=False),
    pa.field("mem_capacity", pa.int64(), nullable=False),
    pa.field("gpu_count", pa.int32(), nullable=True),
    pa.field("gpu_capacity", pa.float64(), nullable=True),
    pa.field("parents", pa.list_(pa.int32()), nullable=True),
    pa.field("children", pa.list_(pa.int32()), nullable=True),
    pa.field("deferrable", pa.bool_(), nullable=True),
    pa.field("deadline", pa.int64(), nullable=True),
    pa.field("num_fragments", pa.int32(), nullable=False),
])

FRAG_SCHEMA = pa.schema([
    pa.field("id", pa.int32(), nullable=False),
    pa.field("duration", pa.int64(), nullable=False),
    pa.field("cpu_usage", pa.float64(), nullable=False),
    pa.field("gpu_usage", pa.float64(), nullable=True),
])

# Phase templates: list of (duration_fraction, cpu_mult, gpu_mult)
PHASES_3 = [(0.20, 0.90, 0.25), (0.60, 0.70, 1.00), (0.20, 0.50, 0.35)]  # ETL -> GPU peak -> Eval
PHASES_6 = [
    (0.10, 0.85, 0.30), (0.25, 0.75, 0.98), (0.15, 0.60, 0.45),
    (0.25, 0.75, 1.00), (0.15, 0.55, 0.40), (0.10, 0.40, 0.20),
]

PROFILES = {
    "5yr-low-intensity": {
        "mode": "standard", "step_h": 24, "dur_h": 24, "tasks_per_step": 3, "burst_extra": 2,
        "cpu": 48, "gpus": 1, "mem_mib": 131072, "base_util": 0.25,
        "phases": PHASES_3, "defer_prob": 0.70, "slack_mult": 3.0, "oversize_prob": 0.0,
    },
    "5yr-high-intensity": {
        "mode": "standard", "step_h": 24, "dur_h": 24, "tasks_per_step": 8, "burst_extra": 4,
        "cpu": 48, "gpus": 1, "mem_mib": 163840, "base_util": 0.85,
        "phases": PHASES_3, "defer_prob": 0.30, "slack_mult": 1.5, "oversize_prob": 0.0,
    },
    "5yr-overload-oom": {
        "mode": "standard", "step_h": 24, "dur_h": 24, "tasks_per_step": 6, "burst_extra": 4,
        "cpu": 64, "gpus": 1, "mem_mib": 327680, "base_util": 0.90,  # 320 GiB blocks 2 tasks on 384 GiB host
        "phases": PHASES_3, "defer_prob": 0.20, "slack_mult": 1.3, "oversize_prob": 0.03,
    },
    "5yr-large-long": {
        "mode": "standard", "step_h": 72, "dur_h": 72, "tasks_per_step": 4, "burst_extra": 2,
        "cpu": 96, "gpus": 2, "mem_mib": 327680, "base_util": 0.82,
        "phases": PHASES_6, "defer_prob": 0.40, "slack_mult": 2.0, "oversize_prob": 0.0,
    },
    "5yr-dag-pipelines": {
        "mode": "dag", "step_h": 24, "pipelines_per_step": 2, "burst_extra": 2,
        "base_util": 0.75, "defer_prob": 0.50, "slack_mult": 2.5,
    },
}

start_dt = pd.Timestamp("2020-01-01T00:00:00Z")
end_dt = pd.Timestamp("2024-12-31T23:59:59Z")


def add_task_with_fragments(tasks, frags, tid, task_name, sub_ms, dur_ms, cpu, gpus, mem_mib,
                            base_util, phases, deferrable, deadline_ms, parents, children, rng):
    cpu_cap = cpu * 2500.0
    gpu_cores = gpus * 5120
    gpu_cap = gpu_cores * 1500.0 if gpus > 0 else 0.0

    tasks.append({
        "id": tid,
        "name": task_name,
        "submission_time": sub_ms,
        "duration": dur_ms,
        "cpu_count": cpu,
        "cpu_capacity": cpu_cap,
        "mem_capacity": mem_mib,
        "gpu_count": gpu_cores,
        "gpu_capacity": gpu_cap,
        "parents": parents,
        "children": children,
        "deferrable": deferrable,
        "deadline": deadline_ms,
        "num_fragments": len(phases),
    })

    remaining_ms = dur_ms
    for p_idx, (frac, cpu_m, gpu_m) in enumerate(phases):
        f_dur = remaining_ms if p_idx == len(phases) - 1 else int(round(dur_ms * frac))
        remaining_ms -= f_dur
        c_util = float(np.clip(base_util * cpu_m + rng.normal(0, 0.04), 0.05, 1.0))
        g_util = float(np.clip(base_util * gpu_m + rng.normal(0, 0.04), 0.05, 1.0)) if gpus > 0 else 0.0
        frags.append({
            "id": tid,
            "duration": max(1, f_dur),
            "cpu_usage": cpu_cap * c_util,
            "gpu_usage": gpu_cap * g_util,
        })


for idx, (name, cfg) in enumerate(PROFILES.items()):
    rng = np.random.default_rng(100 + idx)
    out_dir = f"traces/{name}"
    os.makedirs(out_dir, exist_ok=True)

    timestamps = pd.date_range(start_dt, end_dt, freq=f"{cfg['step_h']}h")
    tasks, frags = [], []
    tid = 0

    for i, ts in enumerate(timestamps):
        sub_ms = int(ts.timestamp() * 1000)
        growth = 0.85 + 0.30 * (i / len(timestamps))
        seasonal = 0.90 + 0.10 * math.sin(2 * math.pi * (ts.dayofyear - 80) / 365.25)
        is_burst = rng.random() < 0.08
        burst_mult = 1.25 if is_burst else 1.0

        if cfg["mode"] == "standard":
            n_tasks = cfg["tasks_per_step"] + (cfg["burst_extra"] if is_burst else 0)
            dur_ms = cfg["dur_h"] * 3_600_000

            for _ in range(n_tasks):
                oversized = rng.random() < cfg["oversize_prob"]
                cpu = 112 if oversized else cfg["cpu"]          # > 96 cores triggers hard rejection
                gpus = cfg["gpus"]
                mem_mib = 430080 if oversized else cfg["mem_mib"]  # 420 GiB > 384 GiB host RAM
                t_name = "oversize_oom_spike" if oversized else ("burst_job" if is_burst else "std_job")

                util = float(np.clip(cfg["base_util"] * growth * seasonal * burst_mult, 0.10, 0.98))
                is_defer = bool(rng.random() < cfg["defer_prob"])
                deadline_ms = sub_ms + int(dur_ms * (cfg["slack_mult"] if is_defer else 1.2))

                add_task_with_fragments(
                    tasks, frags, tid, t_name, sub_ms, dur_ms, cpu, gpus, mem_mib,
                    util, cfg["phases"], is_defer, deadline_ms, [], [], rng
                )
                tid += 1

        else:  # 3-stage DAG pipeline: ETL (4h) -> Train (16h) -> Eval (4h)
            n_pipes = cfg["pipelines_per_step"] + (cfg["burst_extra"] if is_burst else 0)
            for _ in range(n_pipes):
                etl_id, train_id, eval_id = tid, tid + 1, tid + 2
                tid += 3
                util = float(np.clip(cfg["base_util"] * growth * seasonal * burst_mult, 0.15, 0.98))
                is_defer = bool(rng.random() < cfg["defer_prob"])
                pipe_dur = 24 * 3_600_000
                pipe_deadline = sub_ms + int(pipe_dur * (cfg["slack_mult"] if is_defer else 1.3))

                # Stage 1: CPU-heavy ETL
                add_task_with_fragments(
                    tasks, frags, etl_id, "dag_etl", sub_ms, 4 * 3_600_000, 48, 0, 196608,
                    util, [(1.0, 0.95, 0.0)], is_defer, pipe_deadline, [], [train_id], rng
                )
                # Stage 2: GPU-heavy Training (depends on ETL)
                add_task_with_fragments(
                    tasks, frags, train_id, "dag_train", sub_ms, 16 * 3_600_000, 64, 2, 262144,
                    util, PHASES_3, is_defer, pipe_deadline, [etl_id], [eval_id], rng
                )
                # Stage 3: Short Eval (depends on Train)
                add_task_with_fragments(
                    tasks, frags, eval_id, "dag_eval", sub_ms, 4 * 3_600_000, 32, 1, 98304,
                    util, [(1.0, 0.60, 0.70)], is_defer, pipe_deadline, [train_id], [], rng
                )

    tasks_df = pd.DataFrame(tasks)
    tasks_df["submission_time"] = pd.to_datetime(tasks_df["submission_time"], unit="ms")

    pq.write_table(pa.Table.from_pandas(tasks_df, schema=TASKS_SCHEMA, preserve_index=False), f"{out_dir}/tasks.parquet")
    pq.write_table(pa.Table.from_pandas(pd.DataFrame(frags), schema=FRAG_SCHEMA, preserve_index=False), f"{out_dir}/fragments.parquet")
    print(f"Generated {out_dir}/ ({tid:,} tasks, {len(frags):,} fragments)")