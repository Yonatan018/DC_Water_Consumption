"""
Monthly Baseline Comparison: Complete vs. Missing Weather (30-Day Mean Imputed)
------------------------------------------------------------------------------
Reads No_Failure Baseline hourly water outputs and 2023 weather WUE CSVs,
applies artificial missingness (random 5%, 10%, 20%, 30% and two 7-day blocks),
imputes missing temperature/humidity using a trailing 30-day mean (720 prior
hours), recomputes wet-bulb temperature and Sen Gupta Fixed Approach WUE, and
generates monthly comparisons & plots for Direct, Indirect, and Total water.
"""

from __future__ import annotations

import calendar
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

SCRIPT_DIR = Path(__file__).resolve().parent
PKG_DIR = SCRIPT_DIR.parent
REPO_ROOT = PKG_DIR.parent

for p in (REPO_ROOT, PKG_DIR, SCRIPT_DIR, PKG_DIR / "helper_files"):
    if p.is_dir() and str(p) not in sys.path:
        sys.path.insert(0, str(p))

try:
    from helper_files.constants import (
        COOLING_TOWER_EFFICIENCY_LAMBDA,
        FIXED_APPROACH_MIN_TW_F,
        LOCATION_CONFIGS,
    )
except ModuleNotFoundError:
    from constants import (
        COOLING_TOWER_EFFICIENCY_LAMBDA,
        FIXED_APPROACH_MIN_TW_F,
        LOCATION_CONFIGS,
    )

try:
    from ThirstFlop_EU.missing_weather_experiment import (
        ROLLING_HOURS_30D,
        calc_fixed_approach_wue,
        calc_wet_bulb_stull_c,
        impute_and_recompute_wue,
        inject_missing_mask,
    )
except ModuleNotFoundError:
    from missing_weather_experiment import (
        ROLLING_HOURS_30D,
        calc_fixed_approach_wue,
        calc_wet_bulb_stull_c,
        impute_and_recompute_wue,
        inject_missing_mask,
    )

BASELINE_HOURLY_DIR = PKG_DIR / "results" / "No_Failure" / "HourlyCSV" / "Baseline"
EXP_OUT_DIR = PKG_DIR / "results" / "Missing_Weather_Experiment"
MONTHLY_OUT_DIR = EXP_OUT_DIR / "Monthly"
MONTHLY_OUT_DIR.mkdir(parents=True, exist_ok=True)

SCENARIO_SPECS = [
    ("Random 5% Missing", "random", 0.05, "#4575b4"),
    ("Random 10% Missing", "random", 0.10, "#2b8cbe"),
    ("Random 20% Missing", "random", 0.20, "#f46d43"),
    ("Random 30% Missing", "random", 0.30, "#a50026"),
    ("7-Day Sensor Outages (Feb & Jul)", "block_7d", 14.0 / 365.0, "#6a3d9a"),
]


def _load_baseline_hourly(city: str) -> pd.DataFrame:
    slug = city.lower().replace(" ", "_")
    hourly_file = BASELINE_HOURLY_DIR / f"hourly_water_scenario_0_baseline_{slug}.csv"
    if not hourly_file.is_file():
        raise FileNotFoundError(
            f"Missing baseline hourly CSV: {hourly_file}. "
            "Run water_pipeline.py for No_Failure Baseline first."
        )

    header_cols = pd.read_csv(hourly_file, nrows=1).columns
    ts_col = "timestamp_utc" if "timestamp_utc" in header_cols else "interval_start_utc"
    use_cols = [c for c in [ts_col, "E_IT_kwh", "w_direct_l", "w_indirect_l"] if c in header_cols]
    df = pd.read_csv(hourly_file, usecols=use_cols).rename(columns={ts_col: "timestamp_utc"})
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    return df


def _aggregate_monthly(hourly_merged: pd.DataFrame, pue: float, ewif: float) -> pd.DataFrame:
    df = hourly_merged.copy()
    df["month_number"] = df["timestamp_utc"].dt.month

    # Ground-truth (complete weather) monthly totals
    gt_valid = (
            df["fixed_approach_domain_valid_gt"].astype(bool)
            & df["fixed_approach_wue_l_per_kwh_gt"].notna()
    )
    gt_direct = df["w_direct_l"]
    gt_indirect = df["w_indirect_l"]
    gt_total = pd.Series(np.where(gt_valid, gt_direct + gt_indirect, np.nan), index=df.index)

    # Missing/imputed monthly totals
    imp_valid = (
            df["fixed_approach_domain_valid_imp"].astype(bool)
            & df["fixed_approach_wue_l_per_kwh_imp"].notna()
    )
    imp_direct = df["E_IT_kwh"] * df["fixed_approach_wue_l_per_kwh_imp"]
    imp_indirect = df["E_IT_kwh"] * pue * ewif
    imp_total = pd.Series(np.where(imp_valid, imp_direct + imp_indirect, np.nan), index=df.index)

    df["_gt_direct"] = gt_direct
    df["_gt_indirect"] = gt_indirect
    df["_gt_total"] = gt_total
    df["_imp_direct"] = imp_direct
    df["_imp_indirect"] = imp_indirect
    df["_imp_total"] = imp_total

    m = (
        df.groupby("month_number", as_index=False)
        .agg(
            gt_direct_l=("_gt_direct", lambda s: s.sum(min_count=1)),
            gt_indirect_l=("_gt_indirect", "sum"),
            gt_total_l=("_gt_total", lambda s: s.sum(min_count=1)),
            imp_direct_l=("_imp_direct", lambda s: s.sum(min_count=1)),
            imp_indirect_l=("_imp_indirect", "sum"),
            imp_total_l=("_imp_total", lambda s: s.sum(min_count=1)),
        )
        .sort_values("month_number")
        .reset_index(drop=True)
    )

    for comp in ("direct", "indirect", "total"):
        gt_col = f"gt_{comp}_l"
        imp_col = f"imp_{comp}_l"
        diff = m[imp_col] - m[gt_col]
        m[f"diff_{comp}_l"] = diff
        m[f"diff_{comp}_pct"] = np.where(
            m[gt_col].abs() > 0, (diff / m[gt_col]) * 100.0, np.nan
        )

    return m


def _plot_monthly_component(
        monthly_df: pd.DataFrame,
        comp: str,
        comp_title: str,
        y_unit_label: str,
        filename: str,
) -> Path:
    """
    Top row: 9-city mean monthly water (m3/month) — Complete vs. Imputed scenarios.
    Bottom row: Monthly % difference (Imputed - Complete) across scenarios.
    """
    months = np.arange(1, 13)
    gt_col = f"gt_{comp}_l"
    imp_col = f"imp_{comp}_l"
    pct_col = f"diff_{comp}_pct"

    gt_m = (
            monthly_df.groupby("month_number", as_index=False)[gt_col]
            .mean()
            .set_index("month_number")[gt_col]
            .reindex(months)
            / 1000.0
    )

    scen_series = {}
    pct_series = {}
    for scen_label, _, _, color in SCENARIO_SPECS:
        sub = monthly_df[monthly_df["scenario"] == scen_label]
        if sub.empty:
            continue
        m_imp = (
                sub.groupby("month_number", as_index=False)[imp_col]
                .mean()
                .set_index("month_number")[imp_col]
                .reindex(months)
                / 1000.0
        )
        m_pct = (
            sub.groupby("month_number", as_index=False)[pct_col]
            .mean()
            .set_index("month_number")[pct_col]
            .reindex(months)
        )
        scen_series[scen_label] = (m_imp, color)
        pct_series[scen_label] = (m_pct, color)

    fig, (ax_top, ax_bot) = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(14, 8.2),
        sharex=True,
        gridspec_kw={"height_ratios": [2.4, 1.3]},
    )

    ax_top.plot(
        months,
        gt_m.to_numpy(dtype=float),
        marker="o",
        linewidth=2.6,
        color="#111111",
        label="Complete Weather (Non-Missing)",
    )
    for scen_label, (vals, color) in scen_series.items():
        ax_top.plot(
            months,
            vals.to_numpy(dtype=float),
            marker="s",
            markersize=4.5,
            linewidth=1.6,
            linestyle="--",
            color=color,
            label=f"{scen_label} (30d Mean)",
        )

    ax_top.set_ylabel(y_unit_label)
    ax_top.set_title(
        f"Monthly {comp_title} (Baseline, No Failure): Complete vs. Missing Weather",
        fontsize=12.5,
        fontweight="bold",
    )
    ax_top.set_ylim(0, max(float(gt_m.max()) * 1.15, 0.1))
    ax_top.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.2f}"))
    ax_top.grid(True, alpha=0.3)
    ax_top.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), framealpha=0.95)

    ax_bot.axhline(0.0, color="#222222", linestyle="--", linewidth=0.9)
    n_s = max(len(pct_series), 1)
    bar_w = 0.76 / n_s
    all_pct_vals = []

    for idx, (scen_label, (p_vals, color)) in enumerate(pct_series.items()):
        arr = p_vals.to_numpy(dtype=float)
        all_pct_vals.append(arr[np.isfinite(arr)])
        offsets = months - 0.38 + (idx + 0.5) * bar_w
        ax_bot.bar(
            offsets,
            arr,
            width=bar_w * 0.90,
            color=color,
            alpha=0.88,
            label=scen_label,
        )

    ax_bot.set_ylabel("Difference vs.\nComplete (%)")
    ax_bot.set_xlabel("Month (2023 UTC)")
    ax_bot.set_xlim(0.4, 12.6)
    ax_bot.set_xticks(months)
    ax_bot.set_xticklabels(calendar.month_abbr[1:])
    ax_bot.yaxis.set_major_formatter(ticker.FormatStrFormatter("%+.1f%%"))
    ax_bot.grid(axis="y", alpha=0.3)

    if all_pct_vals and len(np.concatenate(all_pct_vals)) > 0:
        finite_cat = np.concatenate(all_pct_vals)
        lo = min(float(finite_cat.min()) * 1.25, -1.0)
        hi = max(float(finite_cat.max()) * 1.25, 1.0)
        ax_bot.set_ylim(lo, hi)

    ax_bot.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), framealpha=0.95)
    fig.tight_layout()

    out_file = MONTHLY_OUT_DIR / filename
    fig.savefig(out_file, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_file


def _plot_city_grid_total(monthly_df: pd.DataFrame) -> Path:
    """3x3 city grid comparing monthly Total Water (m3) for Complete vs. 20% Missing."""
    target_scen = "Random 20% Missing"
    sub = monthly_df[monthly_df["scenario"] == target_scen]
    if sub.empty:
        sub = monthly_df

    cities = sorted(sub["city"].unique())
    months = np.arange(1, 13)

    fig, axes = plt.subplots(3, 3, figsize=(16, 11.5), sharex=True)
    axes_flat = axes.ravel()

    for ax, city in zip(axes_flat, cities):
        c_df = sub[sub["city"] == city].set_index("month_number").reindex(months)
        gt_vals = c_df["gt_total_l"].to_numpy(dtype=float) / 1000.0
        imp_vals = c_df["imp_total_l"].to_numpy(dtype=float) / 1000.0

        ax.plot(months, gt_vals, marker="o", linewidth=2.0, color="#111111", label="Complete")
        ax.plot(
            months,
            imp_vals,
            marker="s",
            linewidth=1.6,
            linestyle="--",
            color="#d62728",
            label="20% Missing (30d Mean)",
        )
        ax.set_title(city, fontsize=10.5, fontweight="bold")
        ax.set_ylim(0, max(float(np.nanmax(np.r_[gt_vals, imp_vals])) * 1.15, 0.1))
        ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.1f}"))
        ax.grid(True, alpha=0.3)

    for ax in axes[:, 0]:
        ax.set_ylabel("Total Water (m³ / month)")
    for ax in axes[2, :]:
        ax.set_xticks(months)
        ax.set_xticklabels(calendar.month_abbr[1:], fontsize=8.5)

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.5, 1.02), ncol=2)
    fig.suptitle(
        "Per-City Monthly Total Water: Complete Weather vs. 20% Missing (30-Day Trailing Mean)",
        fontsize=13,
        fontweight="bold",
        y=1.05,
    )
    fig.tight_layout()

    out_file = MONTHLY_OUT_DIR / "monthly_total_water_by_city_missing_vs_complete.png"
    fig.savefig(out_file, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_file


def main() -> None:
    all_monthly_rows: list[pd.DataFrame] = []

    for city, cfg in LOCATION_CONFIGS.items():
        orig_wue_file = Path(cfg["weather_file"])
        orig_wue = pd.read_csv(orig_wue_file)
        orig_wue["timestamp_utc"] = pd.to_datetime(orig_wue["timestamp_utc"], utc=True)

        energy_df = _load_baseline_hourly(city)
        pue = float(cfg["pue"])
        ewif = float(cfg["ewif_l_per_kwh"])

        for idx, (scen_label, mode, rate, _) in enumerate(SCENARIO_SPECS):
            rng = np.random.default_rng(42 + idx)
            mask = inject_missing_mask(len(orig_wue), mode, rate, rng)
            imp_wue = impute_and_recompute_wue(orig_wue, mask)

            merged = energy_df.merge(
                orig_wue[
                    [
                        "timestamp_utc",
                        "fixed_approach_wue_l_per_kwh",
                        "fixed_approach_domain_valid",
                    ]
                ].rename(
                    columns={
                        "fixed_approach_wue_l_per_kwh": "fixed_approach_wue_l_per_kwh_gt",
                        "fixed_approach_domain_valid": "fixed_approach_domain_valid_gt",
                    }
                ),
                on="timestamp_utc",
                how="inner",
            ).merge(
                imp_wue[
                    [
                        "timestamp_utc",
                        "fixed_approach_wue_l_per_kwh",
                        "fixed_approach_domain_valid",
                    ]
                ].rename(
                    columns={
                        "fixed_approach_wue_l_per_kwh": "fixed_approach_wue_l_per_kwh_imp",
                        "fixed_approach_domain_valid": "fixed_approach_domain_valid_imp",
                    }
                ),
                on="timestamp_utc",
                how="inner",
            )

            m_city = _aggregate_monthly(merged, pue=pue, ewif=ewif)
            m_city.insert(0, "city", city)
            m_city.insert(1, "country", cfg["country"])
            m_city.insert(2, "scenario", scen_label)
            m_city.insert(3, "missing_rate_pct", round(float(mask.mean() * 100.0), 2))
            all_monthly_rows.append(m_city)

    monthly_df = pd.concat(all_monthly_rows, ignore_index=True)
    csv_out = MONTHLY_OUT_DIR / "monthly_missing_vs_complete_baseline.csv"
    monthly_df.to_csv(csv_out, index=False)

    p_direct = _plot_monthly_component(
        monthly_df,
        comp="direct",
        comp_title="Direct Cooling Water",
        y_unit_label="Direct Water (m³ / month)",
        filename="monthly_direct_water_missing_vs_complete.png",
    )
    p_indirect = _plot_monthly_component(
        monthly_df,
        comp="indirect",
        comp_title="Indirect Grid Water",
        y_unit_label="Indirect Water (m³ / month)",
        filename="monthly_indirect_water_missing_vs_complete.png",
    )
    p_total = _plot_monthly_component(
        monthly_df,
        comp="total",
        comp_title="Total Operational Water (Supported Hours)",
        y_unit_label="Total Water (m³ / month)",
        filename="monthly_total_water_missing_vs_complete.png",
    )
    p_grid = _plot_city_grid_total(monthly_df)

    print("\n=== MONTHLY 9-CITY MEAN % DIFFERENCE: 20% RANDOM MISSING (30D MEAN) vs. COMPLETE ===")
    sub20 = monthly_df[monthly_df["scenario"] == "Random 20% Missing"]
    piv_pct = (
        sub20.groupby("month_number", as_index=False)[
            ["diff_direct_pct", "diff_indirect_pct", "diff_total_pct"]
        ]
        .mean()
        .set_index("month_number")
    )
    piv_pct.index = calendar.month_abbr[1:]
    print(piv_pct.to_string(float_format=lambda x: f"{x:+.2f}%"))

    print(f"\nSaved monthly CSV table:      {csv_out}")
    print(f"Saved Direct water plot:      {p_direct}")
    print(f"Saved Indirect water plot:    {p_indirect}")
    print(f"Saved Total water plot:       {p_total}")
    print(f"Saved 9-city Total water grid:{p_grid}")


if __name__ == "__main__":
    main()