"""Generate annual and monthly water charts for failure-model results."""

from __future__ import annotations

import argparse
import calendar
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")

import matplotlib.pyplot as plt


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_RESULTS_ROOT = SCRIPT_DIR / "results"
WATER_TOTAL_TOLERANCE_L = 0.1

ANNUAL_COLUMNS = {
    "location",
    "IT_energy_full_year_kwh",
    "direct_water_supported_hours_l",
    "indirect_water_supported_hours_l",
    "total_water_supported_hours_l",
    "direct_wue_hour_coverage_pct",
}
PANEL_ANNUAL_COLUMNS = ANNUAL_COLUMNS | {
    "EWIF_l_per_kwh",
    "completed_tasks",
}
MONTHLY_COLUMNS = {
    "city",
    "month_number",
    "direct_water_supported_hours_l",
    "total_water_supported_hours_l",
}
DIRECT_COLOR = "#0284C7"
INDIRECT_COLOR = "#E09132"
PANEL_FIGSIZE = (5.8, 1.9)
PANEL_DPI = 300
PANEL_FAILURE_CASES = [
    ("No Failure", Path("No_Failure")),
    ("Facebook", Path("Failure") / "Facebook"),
    ("Netflix", Path("Failure") / "Netflix"),
    ("Prefab", Path("Failure") / "Prefab"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Create annual direct/indirect and monthly water charts from "
            "existing Failure/<model> CSV results."
        )
    )
    parser.add_argument(
        "--failure-model",
        default="all",
        help=(
            "Failure-model folder name under results/Failure, such as "
            "Facebook, Netflix, or Prefab. Use 'all' to process every model "
            "with AnnualCSV and MonthlyCSV results (default: all)."
        ),
    )
    parser.add_argument(
        "--scenario",
        type=int,
        default=0,
        help="Scenario number used in the CSV filenames (default: 0).",
    )
    parser.add_argument(
        "--results-root",
        type=Path,
        default=DEFAULT_RESULTS_ROOT,
        help=f"Results directory (default: {DEFAULT_RESULTS_ROOT}).",
    )
    parser.add_argument(
        "--slide-panels",
        action="store_true",
        help=(
            "Generate the three compact slide panels in results/Slide_Charts "
            "instead of the per-model workload charts."
        ),
    )
    return parser.parse_args()


def find_model_dirs(results_root: Path, requested_model: str) -> list[Path]:
    failure_root = results_root / "Failure"
    if not failure_root.is_dir():
        raise FileNotFoundError(f"Failure results directory not found: {failure_root}")

    model_dirs = sorted(
        path
        for path in failure_root.iterdir()
        if path.is_dir()
        and (path / "AnnualCSV").is_dir()
        and (path / "MonthlyCSV").is_dir()
    )
    if requested_model.casefold() == "all":
        if not model_dirs:
            raise FileNotFoundError(
                f"No failure-model folders with AnnualCSV and MonthlyCSV found under {failure_root}"
            )
        return model_dirs

    matches = [
        path for path in model_dirs
        if path.name.casefold() == requested_model.casefold()
    ]
    if not matches:
        available = ", ".join(path.name for path in model_dirs) or "none"
        raise ValueError(
            f"Failure model {requested_model!r} has no matching result folder. "
            f"Available models: {available}."
        )
    return matches


def require_columns(frame: pd.DataFrame, required: set[str], path: Path) -> None:
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"{path} is missing required columns: {sorted(missing)}")


def load_model_results(
    model_dir: Path,
    scenario: int,
) -> tuple[pd.DataFrame, pd.DataFrame, list[str]]:
    annual_root = model_dir / "AnnualCSV"
    monthly_root = model_dir / "MonthlyCSV"
    workload_dirs = sorted(path for path in annual_root.iterdir() if path.is_dir())
    if not workload_dirs:
        raise FileNotFoundError(f"No workload folders found under {annual_root}")

    annual_frames: list[pd.DataFrame] = []
    monthly_frames: list[pd.DataFrame] = []
    expected_locations: set[str] | None = None
    workloads: list[str] = []

    for workload_dir in workload_dirs:
        workload = workload_dir.name
        slug = workload.lower()
        annual_file = workload_dir / (
            f"annual_water_summary_scenario_{scenario}_{slug}.csv"
        )
        monthly_file = monthly_root / workload / (
            f"monthly_water_summary_scenario_{scenario}_{slug}.csv"
        )
        for path in (annual_file, monthly_file):
            if not path.is_file():
                raise FileNotFoundError(f"Required chart input not found: {path}")

        annual = pd.read_csv(annual_file)
        monthly = pd.read_csv(monthly_file)
        require_columns(annual, ANNUAL_COLUMNS, annual_file)
        require_columns(monthly, MONTHLY_COLUMNS, monthly_file)
        if annual.empty or monthly.empty:
            raise ValueError(f"Chart input is empty: {annual_file if annual.empty else monthly_file}")

        if "failure_label" in annual.columns:
            labels = {str(value).casefold() for value in annual["failure_label"].dropna().unique()}
            if labels and labels != {model_dir.name.casefold()}:
                raise ValueError(
                    f"{annual_file} contains failure labels {sorted(labels)}, "
                    f"not {model_dir.name!r}."
                )

        locations = set(annual["location"].astype(str))
        if annual["location"].duplicated().any():
            raise ValueError(f"Duplicate locations found in {annual_file}")
        if expected_locations is None:
            expected_locations = locations
        elif locations != expected_locations:
            raise ValueError(
                f"Location coverage differs for workload {workload!r} in {model_dir.name}."
            )

        monthly["month_number"] = pd.to_numeric(
            monthly["month_number"], errors="raise"
        ).astype(int)
        if not monthly["month_number"].between(1, 12).all():
            raise ValueError(f"Invalid month_number in {monthly_file}")
        if monthly.duplicated(["city", "month_number"]).any():
            raise ValueError(f"Duplicate city/month rows found in {monthly_file}")
        monthly_cities = set(monthly["city"].astype(str))
        if monthly_cities != locations:
            raise ValueError(
                f"Monthly and annual location coverage differs for {workload!r} "
                f"in {model_dir.name}."
            )
        month_counts = monthly.groupby("city")["month_number"].nunique()
        if not month_counts.eq(12).all():
            raise ValueError(
                f"Expected 12 monthly rows per city in {monthly_file}; "
                f"found counts {month_counts.to_dict()}."
            )

        supported_delta = (
            annual["total_water_supported_hours_l"]
            - annual["direct_water_supported_hours_l"]
            - annual["indirect_water_supported_hours_l"]
        )
        if supported_delta.abs().gt(WATER_TOTAL_TOLERANCE_L).any():
            raise ValueError(
                f"Supported-hour total does not equal direct plus indirect water in {annual_file}"
            )

        monthly["indirect_supported_l"] = (
            monthly["total_water_supported_hours_l"]
            - monthly["direct_water_supported_hours_l"]
        )
        if monthly["indirect_supported_l"].lt(-WATER_TOTAL_TOLERANCE_L).any():
            raise ValueError(
                f"Monthly total is less than direct water in {monthly_file}"
            )

        annual["workload"] = workload
        monthly["workload"] = workload
        annual_frames.append(annual)
        monthly_frames.append(monthly)
        workloads.append(workload)

    return (
        pd.concat(annual_frames, ignore_index=True),
        pd.concat(monthly_frames, ignore_index=True),
        workloads,
    )


def save_annual_chart(
    annual: pd.DataFrame,
    model_name: str,
    scenario: int,
    output_dir: Path,
) -> Path:
    summary = (
        annual.groupby("workload")
        .agg(
            direct_l=("direct_water_supported_hours_l", "mean"),
            indirect_l=("indirect_water_supported_hours_l", "mean"),
            total_l=("total_water_supported_hours_l", "mean"),
        )
        .sort_values("total_l")
    )
    locations = annual["location"].nunique()

    fig, ax = plt.subplots(figsize=(11.5, max(5.5, 0.72 * len(summary))))
    y_positions = list(range(len(summary)))
    direct_k_l = summary["direct_l"] / 1000
    indirect_k_l = summary["indirect_l"] / 1000
    total_k_l = summary["total_l"] / 1000

    ax.barh(y_positions, direct_k_l, color="#4C9BE8", label="Direct cooling water")
    ax.barh(
        y_positions,
        indirect_k_l,
        left=direct_k_l,
        color="#F2A541",
        label="Indirect electricity-related water",
    )
    ax.set_yticks(y_positions)
    ax.set_yticklabels([name.replace("_", " ") for name in summary.index])
    ax.set_xlabel(
        "Annual water (kL per modeled location; WUE-supported hours)"
    )
    ax.set_title(
        f"{model_name} failure case — annual water by workload\n"
        f"Mean across {locations} modeled city locations (scenario {scenario})"
    )
    ax.grid(axis="x", alpha=0.25)
    ax.set_axisbelow(True)
    for index, value in enumerate(total_k_l):
        ax.text(value + max(total_k_l) * 0.012, index, f"{value:.1f}", va="center")
    ax.set_xlim(0, float(max(total_k_l)) * 1.2)
    ax.legend(loc="lower right", frameon=False)
    fig.text(
        0.01,
        0.01,
        "Indirect water uses the same WUE-supported hours as direct water; "
        "bars are per location, not summed across cities.",
        fontsize=8,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))

    output_path = output_dir / (
        f"{model_name.lower()}_annual_water_by_workload_scenario_{scenario}.png"
    )
    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return output_path


def save_monthly_chart(
    monthly: pd.DataFrame,
    workloads: list[str],
    model_name: str,
    scenario: int,
    output_dir: Path,
) -> Path:
    monthly_mean = (
        monthly.groupby(["workload", "month_number"], as_index=False)[
            ["direct_water_supported_hours_l", "indirect_supported_l"]
        ]
        .mean()
    )
    colors = {
        workload: plt.get_cmap("tab20")(index % 20)
        for index, workload in enumerate(workloads)
    }

    fig, axes = plt.subplots(2, 1, figsize=(12.5, 8.3), sharex=True)
    components = [
        ("direct_water_supported_hours_l", "Direct cooling water"),
        ("indirect_supported_l", "Indirect electricity-related water"),
    ]
    for ax, (column, title) in zip(axes, components):
        for workload in workloads:
            data = monthly_mean[monthly_mean["workload"].eq(workload)]
            ax.plot(
                data["month_number"],
                data[column] / 1000,
                marker="o",
                linewidth=1.8,
                markersize=3.5,
                color=colors[workload],
                label=workload.replace("_", " "),
            )
        ax.set_ylabel("kL / modeled location / month")
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
        ax.grid(True, alpha=0.25)
        ax.set_axisbelow(True)

    axes[-1].set_xticks(
        range(1, 13),
        [calendar.month_abbr[month] for month in range(1, 13)],
    )
    axes[-1].set_xlabel("Month")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="lower center",
        ncol=4,
        frameon=False,
        bbox_to_anchor=(0.5, 0.015),
    )
    locations = monthly["city"].nunique()
    fig.suptitle(
        f"{model_name} failure case — monthly water by workload\n"
        f"Mean across {locations} modeled city locations; "
        f"matched WUE-supported hours (scenario {scenario})",
        fontsize=13,
        fontweight="bold",
    )
    fig.tight_layout(rect=(0, 0.09, 1, 0.92))

    output_path = output_dir / (
        f"{model_name.lower()}_monthly_components_by_workload_scenario_{scenario}.png"
    )
    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return output_path


def load_baseline_annual(
    results_root: Path,
    result_group: Path,
    scenario: int,
) -> tuple[pd.DataFrame, Path]:
    path = (
        results_root
        / result_group
        / "AnnualCSV"
        / "Baseline"
        / f"annual_water_summary_scenario_{scenario}_baseline.csv"
    )
    if not path.is_file():
        raise FileNotFoundError(f"Required chart input not found: {path}")

    annual = pd.read_csv(path)
    require_columns(annual, PANEL_ANNUAL_COLUMNS, path)
    if annual.empty or annual["location"].duplicated().any():
        raise ValueError(f"Expected one non-empty annual row per location in {path}")
    return annual, path


def save_location_energy_source_panel(
    annual: pd.DataFrame,
    output_path: Path,
) -> None:
    cities = annual.copy()
    cities["direct_k_l"] = cities["direct_water_supported_hours_l"] / 1000
    cities["indirect_k_l"] = cities["indirect_water_supported_hours_l"] / 1000
    cities["total_k_l"] = cities["direct_k_l"] + cities["indirect_k_l"]
    cities = cities.sort_values("total_k_l", ascending=False).reset_index(drop=True)

    fig, ax = plt.subplots(figsize=PANEL_FIGSIZE, facecolor="white")
    y = list(range(len(cities)))
    ax.barh(
        y,
        cities["direct_k_l"],
        color=DIRECT_COLOR,
        label="Direct",
        height=0.68,
    )
    ax.barh(
        y,
        cities["indirect_k_l"],
        left=cities["direct_k_l"],
        color=INDIRECT_COLOR,
        label="Indirect",
        height=0.68,
    )
    ax.set_yticks(y)
    ax.set_yticklabels(cities["location"], fontsize=5)
    ax.invert_yaxis()
    ax.set_xlabel("Annual water (kL/location; matched supported hours)", fontsize=5)
    ax.tick_params(axis="x", labelsize=4.8, length=2, pad=1)
    ax.tick_params(axis="y", length=0, pad=2)
    ax.grid(axis="x", alpha=0.2, linewidth=0.4)
    ax.set_axisbelow(True)
    ax.set_title("Facebook Baseline — location and energy source", loc="left", fontsize=7, pad=2)

    max_total = float(cities["total_k_l"].max())
    ax.set_xlim(0, max_total * 1.37)
    for row, city in cities.iterrows():
        ax.text(
            city["total_k_l"] + max_total * 0.012,
            row,
            f'{city["total_k_l"]:.1f} | EWIF {city["EWIF_l_per_kwh"]:.2f}',
            va="center",
            fontsize=4.6,
            clip_on=False,
        )
    ax.legend(
        loc="lower right",
        ncol=2,
        fontsize=4.8,
        frameon=False,
        handlelength=0.9,
        columnspacing=0.8,
        borderaxespad=0.1,
    )
    fig.subplots_adjust(left=0.18, right=0.99, top=0.86, bottom=0.23)
    fig.savefig(output_path, dpi=PANEL_DPI, facecolor="white")
    plt.close(fig)


def save_seasonality_and_coverage_panel(
    monthly: pd.DataFrame,
    annual: pd.DataFrame,
    output_path: Path,
) -> None:
    monthly = monthly.copy()
    monthly["indirect_supported_l"] = (
        monthly["total_water_supported_hours_l"]
        - monthly["direct_water_supported_hours_l"]
    )
    mean_by_month = (
        monthly.groupby("month_number", as_index=False)[
            ["direct_water_supported_hours_l", "indirect_supported_l"]
        ]
        .mean()
        .sort_values("month_number")
    )
    coverage = annual.sort_values(
        "direct_wue_hour_coverage_pct", ascending=False
    ).reset_index(drop=True)

    fig, (ax_month, ax_coverage) = plt.subplots(
        1,
        2,
        figsize=PANEL_FIGSIZE,
        gridspec_kw={"width_ratios": [1.65, 1.0]},
        facecolor="white",
    )
    ax_month.plot(
        mean_by_month["month_number"],
        mean_by_month["direct_water_supported_hours_l"] / 1000,
        color=DIRECT_COLOR,
        marker="o",
        markersize=2.2,
        linewidth=1.1,
        label="Direct",
    )
    ax_month.plot(
        mean_by_month["month_number"],
        mean_by_month["indirect_supported_l"] / 1000,
        color=INDIRECT_COLOR,
        marker="o",
        markersize=2.2,
        linewidth=1.1,
        label="Indirect",
    )
    ax_month.set_title("Facebook Baseline — monthly mean", fontsize=6.4, pad=2)
    ax_month.set_ylabel("kL/location/month", fontsize=5)
    ax_month.set_xticks(
        range(1, 13),
        [calendar.month_abbr[month] for month in range(1, 13)],
        fontsize=4.4,
    )
    ax_month.tick_params(axis="y", labelsize=4.6, length=2, pad=1)
    ax_month.tick_params(axis="x", length=2, pad=1)
    ax_month.grid(axis="y", alpha=0.2, linewidth=0.4)
    ax_month.set_axisbelow(True)
    ax_month.legend(
        loc="upper left",
        fontsize=4.6,
        frameon=False,
        ncol=2,
        handlelength=0.9,
        columnspacing=0.8,
        borderaxespad=0.1,
    )

    y = list(range(len(coverage)))
    values = coverage["direct_wue_hour_coverage_pct"]
    ax_coverage.barh(y, values, color=DIRECT_COLOR, height=0.62)
    ax_coverage.set_yticks(y)
    ax_coverage.set_yticklabels(coverage["location"], fontsize=4.5)
    ax_coverage.invert_yaxis()
    ax_coverage.set_xlim(0, 115)
    ax_coverage.set_xticks([0, 50, 100])
    ax_coverage.tick_params(axis="x", labelsize=4.2, length=2, pad=1)
    ax_coverage.tick_params(axis="y", length=0, pad=1)
    ax_coverage.set_title("WUE-valid hours", fontsize=6.4, pad=2)
    ax_coverage.grid(axis="x", alpha=0.2, linewidth=0.4)
    ax_coverage.set_axisbelow(True)
    for row, value in enumerate(values):
        ax_coverage.text(value + 1, row, f"{value:.0f}%", va="center", fontsize=4.2)

    fig.subplots_adjust(left=0.09, right=0.99, top=0.84, bottom=0.24, wspace=0.55)
    fig.savefig(output_path, dpi=PANEL_DPI, facecolor="white")
    plt.close(fig)


def save_failure_scenarios_panel(
    scenario_frames: list[tuple[str, pd.DataFrame]],
    output_path: Path,
) -> None:
    labels = [label for label, _ in scenario_frames]
    direct = [
        frame["direct_water_supported_hours_l"].mean() / 1000
        for _, frame in scenario_frames
    ]
    indirect = [
        frame["indirect_water_supported_hours_l"].mean() / 1000
        for _, frame in scenario_frames
    ]
    completed_tasks = [
        frame["completed_tasks"].mean() / 1000
        for _, frame in scenario_frames
    ]
    use_tasks = any(
        abs(value - completed_tasks[0]) > 1e-9 for value in completed_tasks[1:]
    )
    right_values = completed_tasks if use_tasks else [
        frame["IT_energy_full_year_kwh"].mean() / 1000
        for _, frame in scenario_frames
    ]
    right_title = "Tasks completed (k)" if use_tasks else "IT energy (MWh)"

    fig, (ax_water, ax_activity) = plt.subplots(
        1,
        2,
        figsize=PANEL_FIGSIZE,
        gridspec_kw={"width_ratios": [1.45, 1.0]},
        facecolor="white",
    )
    y = list(range(len(labels)))
    ax_water.barh(y, direct, color=DIRECT_COLOR, label="Direct", height=0.62)
    ax_water.barh(
        y,
        indirect,
        left=direct,
        color=INDIRECT_COLOR,
        label="Indirect",
        height=0.62,
    )
    ax_water.set_yticks(y)
    ax_water.set_yticklabels(labels, fontsize=5)
    ax_water.invert_yaxis()
    ax_water.set_xlabel("Water (kL/location-year)", fontsize=4.8)
    ax_water.set_title("Baseline — 9-city mean", fontsize=6.4, pad=2)
    ax_water.tick_params(axis="x", labelsize=4.5, length=2, pad=1)
    ax_water.tick_params(axis="y", length=0, pad=2)
    ax_water.grid(axis="x", alpha=0.2, linewidth=0.4)
    ax_water.set_axisbelow(True)
    max_water = max(direct[index] + indirect[index] for index in y)
    ax_water.set_xlim(0, max_water * 1.28)
    for row, total in enumerate(direct[index] + indirect[index] for index in y):
        ax_water.text(
            total + max_water * 0.015,
            row,
            f"{total:.1f}",
            va="center",
            fontsize=4.5,
        )

    ax_activity.barh(y, right_values, color="#64748B", height=0.62)
    ax_activity.set_yticks(y)
    ax_activity.set_yticklabels(labels, fontsize=5)
    ax_activity.invert_yaxis()
    ax_activity.set_xlabel(right_title, fontsize=4.8)
    ax_activity.set_title("Simulation activity", fontsize=6.4, pad=2)
    ax_activity.tick_params(axis="x", labelsize=4.5, length=2, pad=1)
    ax_activity.tick_params(axis="y", length=0, pad=2)
    ax_activity.grid(axis="x", alpha=0.2, linewidth=0.4)
    ax_activity.set_axisbelow(True)
    max_activity = max(right_values)
    ax_activity.set_xlim(0, max_activity * 1.35)
    for row, value in enumerate(right_values):
        ax_activity.text(
            value + max_activity * 0.015,
            row,
            f"{value:.1f}",
            va="center",
            fontsize=4.5,
        )

    handles, legend_labels = ax_water.get_legend_handles_labels()
    fig.legend(
        handles,
        legend_labels,
        loc="upper center",
        bbox_to_anchor=(0.53, 1.0),
        ncol=2,
        fontsize=4.8,
        frameon=False,
        handlelength=0.9,
        columnspacing=0.8,
    )
    fig.subplots_adjust(left=0.12, right=0.99, top=0.82, bottom=0.24, wspace=0.5)
    fig.savefig(output_path, dpi=PANEL_DPI, facecolor="white")
    plt.close(fig)


def generate_slide_panels(results_root: Path, scenario: int) -> list[Path]:
    facebook_annual, annual_path = load_baseline_annual(
        results_root, Path("Failure") / "Facebook", scenario
    )
    monthly_path = (
        results_root
        / "Failure"
        / "Facebook"
        / "MonthlyCSV"
        / "Baseline"
        / f"monthly_water_summary_scenario_{scenario}_baseline.csv"
    )
    if not monthly_path.is_file():
        raise FileNotFoundError(f"Required chart input not found: {monthly_path}")
    facebook_monthly = pd.read_csv(monthly_path)
    require_columns(facebook_monthly, MONTHLY_COLUMNS, monthly_path)
    facebook_monthly["month_number"] = pd.to_numeric(
        facebook_monthly["month_number"], errors="raise"
    ).astype(int)
    expected_locations = set(facebook_annual["location"].astype(str))
    monthly_locations = set(facebook_monthly["city"].astype(str))
    if monthly_locations != expected_locations:
        raise ValueError(
            f"Monthly and annual location coverage differs between "
            f"{monthly_path} and {annual_path}."
        )
    if not facebook_monthly["month_number"].between(1, 12).all():
        raise ValueError(f"Invalid month_number in {monthly_path}")
    if facebook_monthly.duplicated(["city", "month_number"]).any():
        raise ValueError(f"Duplicate city/month rows found in {monthly_path}")
    month_counts = facebook_monthly.groupby("city")["month_number"].nunique()
    if not month_counts.eq(12).all():
        raise ValueError(
            f"Expected 12 monthly rows per city in {monthly_path}; "
            f"found counts {month_counts.to_dict()}."
        )

    scenario_frames: list[tuple[str, pd.DataFrame]] = []
    for label, result_group in PANEL_FAILURE_CASES:
        frame, path = load_baseline_annual(results_root, result_group, scenario)
        if "completed_tasks" not in frame.columns:
            raise ValueError(f"{path} is missing required column 'completed_tasks'")
        if set(frame["location"].astype(str)) != expected_locations:
            raise ValueError(
                f"Expected the same locations as {annual_path} in {path}"
            )
        scenario_frames.append((label, frame))

    output_dir = results_root / "Slide_Charts"
    output_dir.mkdir(parents=True, exist_ok=True)
    outputs = [
        output_dir / "panel2_location_energy_source.png",
        output_dir / "panel3_seasonality_and_coverage.png",
        output_dir / "panel4_failure_scenarios.png",
    ]
    save_location_energy_source_panel(facebook_annual, outputs[0])
    save_seasonality_and_coverage_panel(
        facebook_monthly, facebook_annual, outputs[1]
    )
    save_failure_scenarios_panel(scenario_frames, outputs[2])
    return outputs


def main() -> int:
    args = parse_args()
    results_root = args.results_root.expanduser().resolve()
    if args.slide_panels:
        for output_path in generate_slide_panels(results_root, args.scenario):
            print(f"Saved {output_path}")
        return 0

    model_dirs = find_model_dirs(results_root, args.failure_model)

    for model_dir in model_dirs:
        annual, monthly, workloads = load_model_results(model_dir, args.scenario)
        output_dir = model_dir / "Slide_Analysis"
        output_dir.mkdir(parents=True, exist_ok=True)
        annual_path = save_annual_chart(
            annual, model_dir.name, args.scenario, output_dir
        )
        monthly_path = save_monthly_chart(
            monthly, workloads, model_dir.name, args.scenario, output_dir
        )
        print(f"[{model_dir.name}] Saved {annual_path}")
        print(f"[{model_dir.name}] Saved {monthly_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
