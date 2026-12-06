"""
Signed WUE Difference Analysis (Per Country, Daily & Monthly)
-------------------------------------------------------------
Tests whether workload intensity or failure injection alters effective WUE
(L/kWh) by computing and plotting ONLY the signed differences (positive /
negative) separately for each of the 9 European countries:

  Part A — Workload vs. Baseline (within No_Failure, plus each Failure/* group):
           ΔWUE(workload, c, t) = WUE(workload, c, t) - WUE(Baseline, c, t)

  Part B — Failure vs. No_Failure (for every workload & failure type):
           ΔWUE(failure, w, c, t) = WUE(failure, w, c, t) - WUE(No_Failure, w, c, t)

Outputs saved under ThirstFlop_EU/results/WUE_Differences/:
  - CSV tables of daily and monthly signed WUE differences per country
  - Per-country 3x3 small-multiples plots (daily & monthly) for Direct, Indirect,
    and Total WUE differences
"""

from __future__ import annotations

import calendar
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as ticker

SCRIPT_DIR = Path(__file__).resolve().parent
RESULTS_ROOT = SCRIPT_DIR / "results"
OUT_DIR = RESULTS_ROOT / "WUE_Differences"
OUT_DIR.mkdir(parents=True, exist_ok=True)

WORKLOAD_ORDER = [
    "Low",
    "CPU_Intensive",
    "Baseline",
    "Bursty",
    "GPU_Intensive",
    "High",
    "Extreme",
]

NON_BASELINE_WORKLOADS = [w for w in WORKLOAD_ORDER if w != "Baseline"]

WORKLOAD_COLORS = {
    "Low": "#3b4cc0",
    "CPU_Intensive": "#6788ee",
    "Bursty": "#2ca02c",
    "GPU_Intensive": "#ff7f0e",
    "High": "#d62728",
    "Extreme": "#7f0000",
}

FAILURE_GROUPS = [
    ("Failure/Facebook", "Facebook"),
    ("Failure/Netflix", "Netflix"),
    ("Failure/Prefab", "Prefab"),
]

FAILURE_COLORS = {
    "Facebook": "#c0392b",
    "Netflix": "#d97706",
    "Prefab": "#0f766e",
}

ALL_GROUPS = ["No_Failure", "Failure/Facebook", "Failure/Netflix", "Failure/Prefab"]


def _safe_div(num: pd.Series | np.ndarray, den: pd.Series | np.ndarray) -> np.ndarray:
    num_a = np.asarray(num, dtype=float)
    den_a = np.asarray(den, dtype=float)
    return np.where(den_a > 0.0, num_a / den_a, np.nan)


def load_all_daily_wue(scenario: int = 0) -> pd.DataFrame:
    """Load DailyCSV across all conditions/workloads and compute daily effective WUE."""
    frames: list[pd.DataFrame] = []

    for run_group in ALL_GROUPS:
        daily_root = RESULTS_ROOT / run_group / "DailyCSV"
        if not daily_root.is_dir():
            continue

        for workload in WORKLOAD_ORDER:
            wl_dir = daily_root / workload
            if not wl_dir.is_dir():
                continue

            slug = workload.lower()
            files = sorted(wl_dir.glob(f"daily_water_scenario_{scenario}_{slug}_*.csv"))
            if not files:
                continue

            df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
            df["date_utc"] = pd.to_datetime(df["date_utc"], errors="raise")
            df["month_number"] = df["date_utc"].dt.month

            df["wue_direct"] = _safe_div(
                df["direct_water_supported_hours_l"], df["supported_energy_kwh"]
            )
            df["wue_indirect"] = _safe_div(
                df["indirect_water_full_day_l"], df["E_IT_kwh"]
            )
            df["wue_total"] = _safe_div(
                df["total_water_supported_hours_l"], df["supported_energy_kwh"]
            )

            df["run_group"] = run_group
            df["workload"] = workload
            frames.append(df)

    if not frames:
        raise FileNotFoundError(
            f"No DailyCSV files found for scenario {scenario} under {RESULTS_ROOT}"
        )

    return pd.concat(frames, ignore_index=True)


def aggregate_monthly_wue(daily: pd.DataFrame) -> pd.DataFrame:
    """Aggregate daily energy & water to monthly energy-weighted WUE per country."""
    monthly = (
        daily.groupby(
            ["run_group", "workload", "country", "city", "month_number"],
            as_index=False,
        )
        .agg(
            E_IT_kwh=("E_IT_kwh", "sum"),
            supported_energy_kwh=("supported_energy_kwh", "sum"),
            direct_water_supported_hours_l=(
                "direct_water_supported_hours_l",
                lambda s: s.sum(min_count=1),
            ),
            indirect_water_full_day_l=("indirect_water_full_day_l", "sum"),
            total_water_supported_hours_l=(
                "total_water_supported_hours_l",
                lambda s: s.sum(min_count=1),
            ),
        )
    )

    monthly["wue_direct"] = _safe_div(
        monthly["direct_water_supported_hours_l"], monthly["supported_energy_kwh"]
    )
    monthly["wue_indirect"] = _safe_div(
        monthly["indirect_water_full_day_l"], monthly["E_IT_kwh"]
    )
    monthly["wue_total"] = _safe_div(
        monthly["total_water_supported_hours_l"], monthly["supported_energy_kwh"]
    )
    return monthly


def compute_workload_vs_baseline_diffs(
    df: pd.DataFrame,
    time_col: str,
    run_group: str = "No_Failure",
) -> pd.DataFrame:
    """Compute ΔWUE = WUE(workload) - WUE(Baseline) per country and time step."""
    sub = df[df["run_group"] == run_group].copy()
    base = sub[sub["workload"] == "Baseline"][
        ["country", "city", time_col, "wue_direct", "wue_indirect", "wue_total"]
    ].rename(
        columns={
            "wue_direct": "base_direct",
            "wue_indirect": "base_indirect",
            "wue_total": "base_total",
        }
    )

    non_base = sub[sub["workload"] != "Baseline"].copy()
    merged = non_base.merge(
        base,
        on=["country", "city", time_col],
        how="inner",
        validate="many_to_one",
    )
    merged["delta_wue_direct"] = merged["wue_direct"] - merged["base_direct"]
    merged["delta_wue_indirect"] = merged["wue_indirect"] - merged["base_indirect"]
    merged["delta_wue_total"] = merged["wue_total"] - merged["base_total"]
    return merged


def compute_failure_vs_nofailure_diffs(
    df: pd.DataFrame,
    time_col: str,
) -> pd.DataFrame:
    """Compute ΔWUE = WUE(Failure) - WUE(No_Failure) per country, workload, and time step."""
    nf = df[df["run_group"] == "No_Failure"][
        ["workload", "country", "city", time_col, "wue_direct", "wue_indirect", "wue_total"]
    ].rename(
        columns={
            "wue_direct": "nf_direct",
            "wue_indirect": "nf_indirect",
            "wue_total": "nf_total",
        }
    )

    fail = df[df["run_group"] != "No_Failure"].copy()
    merged = fail.merge(
        nf,
        on=["workload", "country", "city", time_col],
        how="inner",
        validate="many_to_one",
    )
    merged["failure_label"] = merged["run_group"].str.split("/", n=1).str[1]
    merged["delta_wue_direct"] = merged["wue_direct"] - merged["nf_direct"]
    merged["delta_wue_indirect"] = merged["wue_indirect"] - merged["nf_indirect"]
    merged["delta_wue_total"] = merged["wue_total"] - merged["nf_total"]
    return merged


def _symmetric_ylim(series: pd.Series, min_span: float = 1e-4) -> tuple[float, float]:
    vals = series.dropna().to_numpy(dtype=float)
    if vals.size == 0:
        return (-min_span, min_span)
    max_abs = float(np.nanmax(np.abs(vals)))
    bound = max(max_abs * 1.18, min_span)
    return (-bound, bound)


def plot_country_grid_differences(
    diff_df: pd.DataFrame,
    time_col: str,
    delta_col: str,
    series_col: str,
    series_order: list[str],
    color_map: dict[str, str],
    title: str,
    y_label: str,
    out_file: Path,
    is_monthly: bool,
) -> None:
    """3x3 per-country grid plotting ONLY signed WUE differences (positive/negative)."""
    countries = sorted(diff_df["country"].unique())
    city_map = (
        diff_df[["country", "city"]]
        .drop_duplicates()
        .set_index("country")["city"]
        .to_dict()
    )

    fig, axes = plt.subplots(3, 3, figsize=(17.5, 11.5), sharex=True, sharey=True)
    axes_flat = axes.ravel()
    ylim = _symmetric_ylim(diff_df[delta_col])
    months = np.arange(1, 13)

    for idx, country in enumerate(countries):
        ax = axes_flat[idx]
        sub_c = diff_df[diff_df["country"] == country]

        ax.axhline(0.0, color="#222222", linestyle="--", linewidth=0.9, zorder=1)

        for label in series_order:
            sub_s = sub_c[sub_c[series_col] == label].sort_values(time_col)
            if sub_s.empty:
                continue

            if is_monthly:
                y_vals = (
                    sub_s.set_index("month_number")[delta_col]
                    .reindex(months)
                    .to_numpy(dtype=float)
                )
                ax.plot(
                    months,
                    y_vals,
                    marker="o",
                    markersize=4.0,
                    linewidth=1.6,
                    alpha=0.9,
                    color=color_map[label],
                    label=label.replace("_", " "),
                )
            else:
                ax.plot(
                    sub_s["date_utc"],
                    sub_s[delta_col],
                    linewidth=0.85,
                    alpha=0.85,
                    color=color_map[label],
                    label=label.replace("_", " "),
                )

        ax.set_title(f"{country} ({city_map[country]})", fontsize=10.5, fontweight="bold")
        ax.set_ylim(ylim)
        ax.grid(True, alpha=0.3)
        ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%+.4f"))

        if is_monthly:
            ax.set_xlim(1, 12)
            ax.set_xticks(months)
            ax.set_xticklabels(calendar.month_abbr[1:], fontsize=8.5)
        else:
            ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))

    for idx in range(len(countries), len(axes_flat)):
        axes_flat[idx].set_visible(False)

    for r in range(3):
        axes[r, 0].set_ylabel(y_label, fontsize=9.5)
    for c in range(3):
        axes[2, c].set_xlabel("Month (2023 UTC)" if is_monthly else "Date (2023 UTC)", fontsize=9.5)

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=len(series_order),
        framealpha=0.95,
    )
    fig.suptitle(title, fontsize=13, fontweight="bold", y=1.06)
    fig.tight_layout()
    fig.savefig(out_file, dpi=220, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    daily = load_all_daily_wue(scenario=0)
    monthly = aggregate_monthly_wue(daily)

    wl_dir = OUT_DIR / "1_Workload_vs_Baseline"
    fl_dir = OUT_DIR / "2_Failure_vs_NoFailure"
    wl_dir.mkdir(parents=True, exist_ok=True)
    fl_dir.mkdir(parents=True, exist_ok=True)

    # =========================================================================
    # PART A: Each Workload minus Baseline (No_Failure, per country, daily & monthly)
    # =========================================================================
    wl_daily_diff = compute_workload_vs_baseline_diffs(daily, "date_utc", run_group="No_Failure")
    wl_monthly_diff = compute_workload_vs_baseline_diffs(monthly, "month_number", run_group="No_Failure")

    wl_daily_diff.to_csv(wl_dir / "daily_wue_diff_workloads_vs_baseline_by_country.csv", index=False)
    wl_monthly_diff.to_csv(wl_dir / "monthly_wue_diff_workloads_vs_baseline_by_country.csv", index=False)

    wue_metrics = [
        ("delta_wue_direct", "Direct WUE", "Δ Direct WUE (L/kWh)"),
        ("delta_wue_indirect", "Indirect WUE", "Δ Indirect WUE (L/kWh)"),
        ("delta_wue_total", "Total WUE", "Δ Total WUE (L/kWh)"),
    ]

    for delta_col, metric_name, y_lbl in wue_metrics:
        short = delta_col.replace("delta_", "")
        plot_country_grid_differences(
            wl_monthly_diff,
            time_col="month_number",
            delta_col=delta_col,
            series_col="workload",
            series_order=NON_BASELINE_WORKLOADS,
            color_map=WORKLOAD_COLORS,
            title=f"Monthly {metric_name} Difference vs. Baseline by Country [Δ = Workload − Baseline]",
            y_label=y_lbl,
            out_file=wl_dir / f"monthly_{short}_diff_vs_baseline_by_country.png",
            is_monthly=True,
        )
        plot_country_grid_differences(
            wl_daily_diff,
            time_col="date_utc",
            delta_col=delta_col,
            series_col="workload",
            series_order=NON_BASELINE_WORKLOADS,
            color_map=WORKLOAD_COLORS,
            title=f"Daily {metric_name} Difference vs. Baseline by Country [Δ = Workload − Baseline]",
            y_label=y_lbl,
            out_file=wl_dir / f"daily_{short}_diff_vs_baseline_by_country.png",
            is_monthly=False,
        )

    # =========================================================================
    # PART B: Failure minus No_Failure (per workload & failure type, by country)
    # =========================================================================
    fl_daily_diff = compute_failure_vs_nofailure_diffs(daily, "date_utc")
    fl_monthly_diff = compute_failure_vs_nofailure_diffs(monthly, "month_number")

    fl_daily_diff.to_csv(fl_dir / "daily_wue_diff_failure_vs_nofailure_by_country.csv", index=False)
    fl_monthly_diff.to_csv(fl_dir / "monthly_wue_diff_failure_vs_nofailure_by_country.csv", index=False)

    failure_labels = [lbl for _, lbl in FAILURE_GROUPS if lbl in set(fl_monthly_diff["failure_label"].unique())]

    for workload in WORKLOAD_ORDER:
        wl_slug = workload.lower()
        sub_m = fl_monthly_diff[fl_monthly_diff["workload"] == workload]
        sub_d = fl_daily_diff[fl_daily_diff["workload"] == workload]
        if sub_m.empty:
            continue

        for delta_col, metric_name, y_lbl in wue_metrics:
            short = delta_col.replace("delta_", "")
            plot_country_grid_differences(
                sub_m,
                time_col="month_number",
                delta_col=delta_col,
                series_col="failure_label",
                series_order=failure_labels,
                color_map=FAILURE_COLORS,
                title=f"Monthly {metric_name} Difference: Failure − No Failure ({workload}) by Country",
                y_label=y_lbl,
                out_file=fl_dir / f"monthly_{short}_diff_failure_vs_nf_{wl_slug}_by_country.png",
                is_monthly=True,
            )
            plot_country_grid_differences(
                sub_d,
                time_col="date_utc",
                delta_col=delta_col,
                series_col="failure_label",
                series_order=failure_labels,
                color_map=FAILURE_COLORS,
                title=f"Daily {metric_name} Difference: Failure − No Failure ({workload}) by Country",
                y_label=y_lbl,
                out_file=fl_dir / f"daily_{short}_diff_failure_vs_nf_{wl_slug}_by_country.png",
                is_monthly=False,
            )

    print("\n=== MAX ABSOLUTE ΔWUE (L/kWh) SUMMARY ACROSS ALL 9 COUNTRIES ===")
    print("1) Workload vs. Baseline (Monthly):")
    print(
        wl_monthly_diff.groupby("workload", as_index=False)[
            ["delta_wue_direct", "delta_wue_indirect", "delta_wue_total"]
        ]
        .agg(lambda s: np.nanmax(np.abs(s)))
        .to_string(index=False, float_format=lambda x: f"{x:.6f}")
    )

    print("\n2) Failure vs. No_Failure (Monthly):")
    print(
        fl_monthly_diff.groupby(["failure_label", "workload"], as_index=False)[
            ["delta_wue_direct", "delta_wue_indirect", "delta_wue_total"]
        ]
        .agg(lambda s: np.nanmax(np.abs(s)))
        .to_string(index=False, float_format=lambda x: f"{x:.6f}")
    )

    print(f"\nSaved Workload vs. Baseline difference plots & CSVs to: {wl_dir}")
    print(f"Saved Failure vs. No_Failure difference plots & CSVs to: {fl_dir}")


if __name__ == "__main__":
    main()
