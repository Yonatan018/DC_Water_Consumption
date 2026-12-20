"""
Master Visualization Runner
---------------------------
Executes all plotting scripts across No_Failure, Failure/*, Intensity Comparison,
WUE Differences, and Missing Weather experiments in a single run.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PKG_DIR = SCRIPT_DIR.parent
REPO_ROOT = PKG_DIR.parent
RESULTS_ROOT = PKG_DIR / "results"

PLOT_SCRIPTS = [
    "country_wue_visualisation.py",
    "delta_wue_failure_and_workload_plots.py",
    "monthly_missing_weather_comparison.py",
    "failure_workload_and_country_plots.py",
]


def _resolve_script(script_name: str) -> Path | None:
    for folder in (SCRIPT_DIR, PKG_DIR):
        candidate = folder / script_name
        if candidate.is_file():
            return candidate
    return None


def _build_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_paths = [str(REPO_ROOT), str(PKG_DIR), str(PKG_DIR / "helper_files")]
    existing = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(extra_paths + existing)
    return env


def main() -> None:
    executed: list[str] = []
    skipped: list[str] = []
    env = _build_env()

    for script_name in PLOT_SCRIPTS:
        script_path = _resolve_script(script_name)
        if script_path is None:
            skipped.append(script_name)
            print(f"[SKIP] {script_name} not found in {SCRIPT_DIR} or {PKG_DIR}")
            continue

        print(f"\n{'=' * 70}")
        print(f"[RUN]  {script_path.relative_to(PKG_DIR)}")
        print(f"{'=' * 70}")
        subprocess.run(
            [sys.executable, str(script_path)],
            cwd=str(PKG_DIR),
            env=env,
            check=True,
        )
        executed.append(script_name)

    png_files = sorted(RESULTS_ROOT.rglob("*.png")) if RESULTS_ROOT.is_dir() else []

    print(f"\n{'=' * 70}")
    print("ALL VISUALIZATIONS COMPLETE")
    print(f"{'=' * 70}")
    print(f"Scripts executed ({len(executed)}): {', '.join(executed)}")
    if skipped:
        print(f"Scripts skipped  ({len(skipped)}): {', '.join(skipped)}")
    print(f"Total PNG plots in {RESULTS_ROOT}: {len(png_files)}")


if __name__ == "__main__":
    main()