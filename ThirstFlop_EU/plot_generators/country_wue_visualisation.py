"""
Static Monthly & Daily Water Consumption Visualizations
--------------------------------------------------------
Reads DailyCSV outputs for No_Failure and Failure/* runs, aggregates
MonthlyCSV summaries, and writes static PNG plots (no GIFs) for direct,
indirect, and total water consumption into:

    results/<RUN_GROUP>/MonthlyCSV/<WORKLOAD_NAME>/
    results/<RUN_GROUP>/monthly_charts_static/<WORKLOAD_NAME>/
    results/<RUN_GROUP>/daily_charts_static/<WORKLOAD_NAME>/
"""

from __future__ import annotations

import calendar
import sys
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import numpy as np
import pandas as pd

_THIS_DIR = Path(__file__).resolve().parent      # .../ThirstFlop_EU/plot_generators
_PKG_DIR = _THIS_DIR.parent                   # .../ThirstFlop_EU
_REPO_ROOT = _PKG_DIR.parent                  # repo root (contains helper_files/)
for _p in (str(_THIS_DIR), str(_PKG_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ThirstFlop_EU.experiment_config import (
    SCENARIOS,
    WORKLOAD_NAME,
)

BATCH_RUN_GROUPS = [
    "No_Failure",
    "Failure/Facebook",
    "Failure/Netflix",
    "Failure/Prefab",
]


def _resolve_results_root() -> Path:
    """Prefer ThirstFlop_EU/results, falling back to plot_generators/results."""
    for candidate in (_PKG_DIR / "results", _THIS_DIR / "results"):
        if candidate.is_dir() and any(candidate.glob("**/DailyCSV/*")):
            return candidate
    return _PKG_DIR / "results"


RESULTS_ROOT = _resolve_results_root()


def _discover_workloads(run_group: str) -> list[str]:
    """List non-hidden workload folders under RESULTS_ROOT/<run_group>/DailyCSV."""
    daily_root = RESULTS_ROOT / run_group / "DailyCSV"
    if not daily_root.is_dir():
        return []
    return sorted(
        entry.name
        for entry in daily_root.iterdir()
        if entry.is_dir() and not entry.name.startswith(".")
    )


def load_daily_data(daily_dir: Path, workload_slug: str, scenario: int) -> pd.DataFrame | None:
    pattern = f"daily_water_scenario_{scenario}_{workload_slug}_*.csv"
    if not daily_dir.is_dir():
        return None
    files = [
        f
        for f in sorted(daily_dir.glob(pattern))
        if f.is_file() and not f.name.startswith(".")
    ]
    if not files:
        return None

    daily = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    required = {
        "date_utc",
        "country",
        "city",
        "interval_count",
        "direct_wue_valid_hours",
        "direct_water_supported_hours_l",
        "indirect_water_full_day_l",
        "total_water_supported_hours_l",
    }
    missing = required.difference(daily.columns)
    if missing:
        raise ValueError(f"Missing required daily CSV columns: {sorted(missing)}")

    daily["date_utc"] = pd.to_datetime(daily["date_utc"], errors="raise")
    daily = daily.sort_values(["country", "date_utc"]).reset_index(drop=True)
    daily["month_number"] = daily["date_utc"].dt.month
    return daily


def create_monthly_data(daily: pd.DataFrame) -> pd.DataFrame:
    monthly = daily.groupby(["country", "city", "month_number"], as_index=False).agg(
        interval_count=("interval_count", "sum"),
        direct_wue_valid_hours=("direct_wue_valid_hours", "sum"),
        direct_water_supported_hours_l=(
            "direct_water_supported_hours_l",
            lambda s: s.sum(min_count=1),
        ),
        indirect_water_full_month_l=("indirect_water_full_day_l", "sum"),
        total_water_supported_hours_l=(
            "total_water_supported_hours_l",
            lambda s: s.sum(min_count=1),
        ),
    )
    denom = monthly["interval_count"].replace(0, np.nan)
    monthly["direct_wue_coverage_pct"] = monthly["direct_wue_valid_hours"] / denom * 100.0
    return monthly


def save_monthly_plot(
        monthly: pd.DataFrame,
        value_col: str,
        title: str,
        y_label: str,
        output_file: Path,
) -> None:
    fig, ax = plt.subplots(figsize=(13, 6))
    months = np.arange(1, 13)
    countries = sorted(monthly["country"].dropna().unique())
    cmap = plt.get_cmap("tab10")

    valid_vals = monthly[value_col].dropna()
    max_y = max(float(valid_vals.max()) * 1.10, 0.1) if not valid_vals.empty else 1.0

    for idx, country in enumerate(countries):
        subset = monthly[monthly["country"] == country]
        series = (
            subset.set_index("month_number")[value_col]
            .reindex(months)
            .to_numpy(dtype=float)
        )
        ax.plot(
            months,
            series,
            marker="o",
            linewidth=2,
            color=cmap(idx % 10),
            label=country,
        )

    ax.set_ylim(0, max_y)
    ax.set_xlim(1, 12)
    ax.set_xticks(months)
    ax.set_xticklabels(calendar.month_abbr[1:])
    ax.set_xlabel("Month (2023)")
    ax.set_ylabel(y_label)
    ax.set_title(title, fontsize=12, fontweight="bold")
    ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.0f}"))
    ax.grid(axis="y", alpha=0.3)

    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, title="Country", bbox_to_anchor=(1.02, 1), loc="upper left")

    output_file.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_file, dpi=200, bbox_inches="tight")
    plt.close(fig)


def save_daily_plot(
        daily: pd.DataFrame,
        value_col: str,
        title: str,
        y_label: str,
        output_file: Path,
) -> None:
    fig, ax = plt.subplots(figsize=(14, 6))
    countries = sorted(daily["country"].dropna().unique())
    cmap = plt.get_cmap("tab10")

    valid_vals = daily[value_col].dropna()
    max_y = max(float(valid_vals.max()) * 1.10, 0.1) if not valid_vals.empty else 1.0

    for idx, country in enumerate(countries):
        subset = daily[daily["country"] == country]
        ax.plot(
            subset["date_utc"],
            subset[value_col],
            linewidth=1.2,
            alpha=0.9,
            color=cmap(idx % 10),
            label=country,
        )

    ax.set_ylim(0, max_y)
    ax.set_ylabel(y_label)
    ax.set_title(title, fontsize=12, fontweight="bold")
    ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.0f}"))
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_xlabel("Date (2023 UTC)")
    ax.grid(True, alpha=0.3)

    handles, labels = ax.get_legend_handles_labels()
    if handles:
        ax.legend(handles, labels, title="Country", bbox_to_anchor=(1.02, 1), loc="upper left")

    output_file.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_file, dpi=200, bbox_inches="tight")
    plt.close(fig)


def generate_for_workload(run_group: str, workload_name: str, scenario: int) -> None:
    slug = workload_name.lower()
    base_dir = RESULTS_ROOT / run_group
    daily_dir = base_dir / "DailyCSV" / workload_name
    monthly_csv_dir = base_dir / "MonthlyCSV" / workload_name
    monthly_out = base_dir / "monthly_charts_static" / workload_name
    daily_out = base_dir / "daily_charts_static" / workload_name

    daily = load_daily_data(daily_dir, slug, scenario)
    if daily is None:
        print(f"[SKIP] No daily CSVs for [{run_group} / {workload_name}] scenario {scenario}")
        return

    monthly = create_monthly_data(daily)
    monthly_csv_dir.mkdir(parents=True, exist_ok=True)
    monthly.to_csv(
        monthly_csv_dir / f"monthly_water_summary_scenario_{scenario}_{slug}.csv",
        index=False,
        )

    monthly_specs = [
        (
            "indirect_water_full_month_l",
            f"Monthly Indirect Water — {workload_name} ({run_group}, S{scenario})",
            "Indirect water (Litres/month)",
            f"indirect_monthly_scenario_{scenario}_{slug}.png",
        ),
        (
            "direct_water_supported_hours_l",
            f"Monthly Direct Water — {workload_name} ({run_group}, S{scenario})",
            "Direct water (Litres/month; supported hours)",
            f"direct_monthly_scenario_{scenario}_{slug}.png",
        ),
        (
            "total_water_supported_hours_l",
            f"Monthly Total Water — {workload_name} ({run_group}, S{scenario})",
            "Total water (Litres/month; supported hours)",
            f"total_monthly_scenario_{scenario}_{slug}.png",
        ),
    ]
    for col, title, y_label, fname in monthly_specs:
        save_monthly_plot(monthly, col, title, y_label, monthly_out / fname)

    daily_specs = [
        (
            "indirect_water_full_day_l",
            f"Daily Indirect Water — {workload_name} ({run_group}, S{scenario})",
            "Indirect water (Litres/day)",
            f"indirect_daily_scenario_{scenario}_{slug}.png",
        ),
        (
            "direct_water_supported_hours_l",
            f"Daily Direct Water — {workload_name} ({run_group}, S{scenario})",
            "Direct water (Litres/day; supported hours)",
            f"direct_daily_scenario_{scenario}_{slug}.png",
        ),
        (
            "total_water_supported_hours_l",
            f"Daily Total Water — {workload_name} ({run_group}, S{scenario})",
            "Total water (Litres/day; supported hours)",
            f"total_daily_scenario_{scenario}_{slug}.png",
        ),
    ]
    for col, title, y_label, fname in daily_specs:
        save_daily_plot(daily, col, title, y_label, daily_out / fname)

    print(f"[{run_group} / {workload_name}] Saved monthly & daily direct/indirect/total PNGs (S{scenario}).")


def _parse_run_group_override() -> str | None:
    if "--run-group" not in sys.argv:
        return None
    idx = sys.argv.index("--run-group")
    if idx + 1 < len(sys.argv):
        return sys.argv[idx + 1]
    return None


def main() -> None:
    override_group = _parse_run_group_override()
    run_group = override_group or globals().get("RUN_GROUP", "No_Failure")

    if "--single" in sys.argv:
        for scenario in SCENARIOS:
            generate_for_workload(run_group, WORKLOAD_NAME, scenario)
        return

    groups = [override_group] if override_group else BATCH_RUN_GROUPS
    plotted_any = False

    for group in groups:
        workloads = _discover_workloads(group)
        if not workloads:
            print(f"[SKIP] No DailyCSV workloads for {group} under {RESULTS_ROOT}")
            continue
        for workload in workloads:
            for scenario in SCENARIOS:
                generate_for_workload(group, workload, scenario)
                plotted_any = True

    if not plotted_any:
        print(f"[WARN] No DailyCSV workloads found under {RESULTS_ROOT} for {groups}")


if __name__ == "__main__":
    main()
