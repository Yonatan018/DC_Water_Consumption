from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ThirstFlop_EU.experiment_config import (
    STRESS_LEVEL,
    WORKLOAD_NAME,
    WORKLOAD_SLUG,
)
from helper_files.trace_generator import generate_workload_trace

ALL_WORKLOAD_RUNS: tuple[tuple[str, str, str], ...] = (
    ("Baseline", "baseline", "moderate"),
    ("Baseline", "low", "low"),
    ("Baseline", "high", "high"),
    ("Baseline", "extreme", "extreme"),
    ("Bursty", "bursty", "bursty"),
    ("CPU_Intensive", "cpu_intensive", "moderate"),
    ("GPU_Intensive", "gpu_intensive", "moderate"),
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate 365-day OpenDC workload traces."
    )
    parser.add_argument(
        "--single",
        action="store_true",
        help="Generate only the workload configured in experiment_config.py.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    runs = (
        [(WORKLOAD_NAME, WORKLOAD_SLUG, STRESS_LEVEL)]
        if args.single
        else list(ALL_WORKLOAD_RUNS)
    )

    for workload_name, slug, stress_level in runs:
        trace_dir = ROOT_DIR / "traces" / f"{slug}-workload"
        generate_workload_trace(
            workload_name=workload_name,
            workload_slug=slug,
            stress_level=stress_level,
            trace_dir=trace_dir,
        )


if __name__ == "__main__":
    main()