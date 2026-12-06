"""
Monthly Workload Intensity & 1-to-1 Failure vs. Non-Failure Comparisons
-------------------------------------------------------------------------
Aggregates DailyCSV outputs across all workload intensities and failure models
by calendar month (Jan-Dec 2023) and exports separate plots for:
  1. monthly_direct_water_by_intensity.png       (Direct cooling water, m3/month)
  2. monthly_indirect_water_by_intensity.png     (Indirect grid water, m3/month)
  3. monthly_total_water_by_intensity.png        (Total supported water, m3/month)
  4. monthly_total_wue_by_intensity.png          (Total & Direct WUE, L/kWh)
  5. monthly_1to1_failure_delta_heatmaps.png     (1-to-1 % delta vs. No_Failure)
  6. monthly_intensity_1to1_summary.csv          (Full monthly 1-to-1 table)
"""

from __future__ import annotations

import calendar
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

SCRIPT_DIR = Path(__file__).resolve().parent
RESULTS_ROOT = SCRIPT_DIR / "results"
OUT_DIR = RESULTS_ROOT / "Intensity_Comparison" / "Monthly"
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

WORKLOAD_LABELS = {
    "Low": "Low",
    "CPU_Intensive": "CPU Intensive",
    "Baseline": "Baseline",
    "Bursty": "Bursty",
    "GPU_Intensive": "GPU Intensive",
    "High": "High",
    "Extreme": "Extreme",
}

CONDITION_SPECS = [
    ("No_Failure", "No Failure"),
    ("Failure/Facebook", "Failure (Facebook)"),
    ("Failure/Netflix", "Failure (Netflix)"),
    ("Failure/Prefab", "Failure (Prefab)"),
]

INTENSITY_COLORS = {
    "Low": "#4575b4",
    "CPU_Intensive": "#74add1",
    "Baseline": "#2b8cbe",
    "Bursty": "#66bd63",
    "GPU_Intensive": "#fdae61",
    "High": "#f46d43",
    "Extreme": "#a50026",
}


def load_monthly_intensity_data(scenario: int = 0) -> pd.DataFrame:
    """Read DailyCSV files across all conditions/workloads and aggregate to monthly."""
    records: list[pd.DataFrame] = []

    for run_group, cond_label in CONDITION_SPECS:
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

            daily = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
            daily["date_utc"] = pd.to_datetime(daily["date_utc"], errors="raise")
            daily["month_number"] = daily["date_utc"].dt.month

            monthly = (
                daily.groupby(["country", "city", "month_number"], as_index=False)
                .agg(
                    interval_count=("interval_count", "sum"),
                    direct_wue_valid_hours=("direct_wue_valid_hours", "sum"),
                    E_IT_kwh=("E_IT_kwh", "sum"),
                    supported_energy_kwh=("supported_energy_kwh", "sum"),
                    direct_water_l=("direct_water_supported_hours_l", lambda s: s.sum(min_count=1)),
                    indirect_water_l=("indirect_water_full_day_l", "sum"),
                    indirect_water_supported_l=(
                        "indirect_water_supported_hours_l",
                        lambda s: s.sum(min_count=1),
                    ),
                    total_water_l=("total_water_supported_hours_l", lambda s: s.sum(min_count=1)),
                )
            )
            monthly["full_year_equiv_water_l"] = (
                monthly["direct_water_l"].fillna(0.0) + monthly["indirect_water_l"]
            )

            # Effective monthly WUE intensities (L/kWh)
            supp_e = monthly["supported_energy_kwh"].to_numpy(dtype=float)
            tot_e = monthly["E_IT_kwh"].to_numpy(dtype=float)

            monthly["direct_wue_l_per_kwh"] = np.where(
                supp_e > 0,
                monthly["direct_water_l"].to_numpy(dtype=float) / supp_e,
                np.nan,
            )
            monthly["indirect_wue_l_per_kwh"] = np.where(
                tot_e > 0,
                monthly["indirect_water_l"].to_numpy(dtype=float) / tot_e,
                np.nan,
            )
            monthly["total_wue_l_per_kwh"] = np.where(
                supp_e > 0,
                monthly["total_water_l"].to_numpy(dtype=float) / supp_e,
                np.nan,
            )

            monthly["run_group"] = run_group
            monthly["condition_label"] = cond_label
            monthly["workload"] = workload
            records.append(monthly)

    if not records:
        raise FileNotFoundError(
            f"No DailyCSV files found for scenario {scenario} under {RESULTS_ROOT}"
        )

    return pd.concat(records, ignore_index=True)


def build_monthly_1to1_table(df: pd.DataFrame) -> pd.DataFrame:
    """Compute 1-to-1 monthly deltas (Failure vs. No_Failure) per city, workload, and month."""
    nf = df[df["run_group"] == "No_Failure"][
        [
            "country",
            "city",
            "workload",
            "month_number",
            "E_IT_kwh",
            "direct_water_l",
            "indirect_water_l",
            "total_water_l",
            "direct_wue_l_per_kwh",
            "total_wue_l_per_kwh",
        ]
    ].rename(
        columns={
            "E_IT_kwh": "nf_E_IT_kwh",
            "direct_water_l": "nf_direct_water_l",
            "indirect_water_l": "nf_indirect_water_l",
            "total_water_l": "nf_total_water_l",
            "direct_wue_l_per_kwh": "nf_direct_wue_l_per_kwh",
            "total_wue_l_per_kwh": "nf_total_wue_l_per_kwh",
        }
    )

    fail_df = df[df["run_group"] != "No_Failure"].copy()
    comp = fail_df.merge(
        nf,
        on=["country", "city", "workload", "month_number"],
        how="inner",
        validate="many_to_one",
    )

    for metric, nf_col, out_prefix in [
        ("direct_water_l", "nf_direct_water_l", "delta_direct"),
        ("indirect_water_l", "nf_indirect_water_l", "delta_indirect"),
        ("total_water_l", "nf_total_water_l", "delta_total"),
    ]:
        diff = comp[metric] - comp[nf_col]
        comp[f"{out_prefix}_l"] = diff
        comp[f"{out_prefix}_pct"] = np.where(
            comp[nf_col] > 0, (diff / comp[nf_col]) * 100.0, np.nan
        )

    comp["workload"] = pd.Categorical(
        comp["workload"], categories=WORKLOAD_ORDER, ordered=True
    )
    return comp.sort_values(
        ["run_group", "country", "workload", "month_number"]
    ).reset_index(drop=True)


def plot_monthly_water_metric(
    df: pd.DataFrame,
    value_col: str,
    title: str,
    y_label: str,
    filename: str,
) -> Path:
    """2x2 panel plot comparing monthly water across all 7 intensities per condition."""
    active_specs = [
        (rg, lbl) for rg, lbl in CONDITION_SPECS if rg in set(df["run_group"].unique())
    ]
    n_panels = len(active_specs)
    ncols = 2 if n_panels > 1 else 1
    nrows = int(np.ceil(n_panels / ncols))

    agg = (
        df.groupby(["run_group", "workload", "month_number"], as_index=False)[value_col]
        .mean()
    )
    agg["value_m3"] = agg[value_col] / 1000.0

    max_y = max(float(agg["value_m3"].max()) * 1.12, 0.1)
    months = np.arange(1, 13)

    fig, axes = plt.subplots(
        nrows=nrows,
        ncols=ncols,
        figsize=(15.5, 4.7 * nrows),
        sharex=True,
        sharey=True,
    )
    axes_flat = np.atleast_1d(axes).ravel()

    for ax, (run_group, cond_label) in zip(axes_flat, active_specs):
        sub_cond = agg[agg["run_group"] == run_group]
        for workload in WORKLOAD_ORDER:
            sub_wl = (
                sub_cond[sub_cond["workload"] == workload]
                .set_index("month_number")["value_m3"]
                .reindex(months)
            )
            if sub_wl.isna().all():
                continue
            ax.plot(
                months,
                sub_wl.to_numpy(dtype=float),
                marker="o",
                markersize=4.5,
                linewidth=2.0,
                color=INTENSITY_COLORS[workload],
                label=WORKLOAD_LABELS[workload],
            )

        ax.set_title(cond_label, fontsize=11.5, fontweight="bold")
        ax.set_ylim(0, max_y)
        ax.set_xlim(1, 12)
        ax.set_xticks(months)
        ax.set_xticklabels(calendar.month_abbr[1:])
        ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.2f}"))
        ax.grid(True, alpha=0.3)

    for idx in range(n_panels, len(axes_flat)):
        axes_flat[idx].set_visible(False)

    for r in range(nrows):
        axes_flat[r * ncols].set_ylabel(y_label)
    for c in range(ncols):
        last_idx = (nrows - 1) * ncols + c
        if last_idx < n_panels:
            axes_flat[last_idx].set_xlabel("Month (2023 UTC)")

    handles, labels = axes_flat[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        title="Workload Intensity (Low → Extreme)",
        loc="upper center",
        bbox_to_anchor=(0.5, 1.03),
        ncol=len(WORKLOAD_ORDER),
        framealpha=0.95,
    )
    fig.suptitle(title, fontsize=13.5, fontweight="bold", y=1.08)
    fig.tight_layout()

    out_path = OUT_DIR / filename
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_monthly_wue_comparison(df: pd.DataFrame) -> Path:
    """
    Separate monthly WUE (L/kWh) plot:
      Row 1: Monthly Total WUE (L/kWh) across intensities & conditions
      Row 2: Monthly Direct Cooling WUE (L/kWh) across intensities & conditions
    """
    active_specs = [
        (rg, lbl) for rg, lbl in CONDITION_SPECS if rg in set(df["run_group"].unique())
    ]
    n_cols = len(active_specs)
    months = np.arange(1, 13)

    agg = (
        df.groupby(["run_group", "workload", "month_number"], as_index=False)
        .agg(
            total_wue=("total_wue_l_per_kwh", "mean"),
            direct_wue=("direct_wue_l_per_kwh", "mean"),
        )
    )

    fig, axes = plt.subplots(
        nrows=2,
        ncols=n_cols,
        figsize=(4.6 * n_cols, 8.2),
        sharex=True,
        sharey="row",
    )
    if n_cols == 1:
        axes = axes.reshape(2, 1)

    max_tot_wue = max(float(agg["total_wue"].max()) * 1.12, 0.5)
    max_dir_wue = max(float(agg["direct_wue"].max()) * 1.15, 0.2)

    for col_idx, (run_group, cond_label) in enumerate(active_specs):
        sub_cond = agg[agg["run_group"] == run_group]
        ax_tot = axes[0, col_idx]
        ax_dir = axes[1, col_idx]

        for workload in WORKLOAD_ORDER:
            sub_wl = sub_cond[sub_cond["workload"] == workload].set_index("month_number")
            if sub_wl.empty:
                continue

            ax_tot.plot(
                months,
                sub_wl["total_wue"].reindex(months).to_numpy(dtype=float),
                marker="o",
                markersize=4,
                linewidth=1.9,
                color=INTENSITY_COLORS[workload],
                label=WORKLOAD_LABELS[workload],
            )
            ax_dir.plot(
                months,
                sub_wl["direct_wue"].reindex(months).to_numpy(dtype=float),
                marker="s",
                markersize=4,
                linewidth=1.9,
                color=INTENSITY_COLORS[workload],
                label=WORKLOAD_LABELS[workload],
            )

        ax_tot.set_title(cond_label, fontsize=11.5, fontweight="bold")
        ax_tot.set_ylim(0, max_tot_wue)
        ax_dir.set_ylim(0, max_dir_wue)

        for ax in (ax_tot, ax_dir):
            ax.set_xlim(1, 12)
            ax.set_xticks(months)
            ax.set_xticklabels(calendar.month_abbr[1:], fontsize=8.5)
            ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.2f}"))
            ax.grid(True, alpha=0.3)

        ax_dir.set_xlabel("Month (2023 UTC)")

    axes[0, 0].set_ylabel("Total WUE (L / kWh)\n[Direct + Indirect, Tw ≥ -1.1 °C]")
    axes[1, 0].set_ylabel("Direct Cooling WUE (L / kWh)\n[Sen Gupta Fixed Approach]")

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        title="Workload Intensity (Low → Extreme)",
        loc="upper center",
        bbox_to_anchor=(0.5, 1.03),
        ncol=len(WORKLOAD_ORDER),
        framealpha=0.95,
    )
    fig.suptitle(
        "Monthly Water Usage Effectiveness (Total WUE & Direct WUE) Across Intensities and Failure Models",
        fontsize=13,
        fontweight="bold",
        y=1.08,
    )
    fig.tight_layout()

    out_path = OUT_DIR / "monthly_total_wue_by_intensity.png"
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_monthly_1to1_delta_heatmaps(comp: pd.DataFrame) -> Path | None:
    """
    1-to-1 monthly % delta heatmaps (Failure vs. No_Failure) for:
      - Direct Cooling Water
      - Indirect Grid Water
      - Total Operational Water
    """
    fail_specs = [
        (rg, lbl) for rg, lbl in CONDITION_SPECS if rg != "No_Failure" and rg in set(comp["run_group"].unique())
    ]
    if not fail_specs:
        return None

    metrics = [
        ("delta_direct_pct", "Direct Water Δ (%)"),
        ("delta_indirect_pct", "Indirect Water Δ (%)"),
        ("delta_total_pct", "Total Water Δ (%)"),
    ]

    n_rows = len(fail_specs)
    n_cols = len(metrics)
    months = np.arange(1, 13)

    fig, axes = plt.subplots(
        nrows=n_rows,
        ncols=n_cols,
        figsize=(16.5, 3.8 * n_rows),
        sharex=True,
        sharey=True,
    )
    if n_rows == 1:
        axes = axes.reshape(1, n_cols)

    mean_comp = (
        comp.groupby(["run_group", "workload", "month_number"], observed=False, as_index=False)
        .agg(
            delta_direct_pct=("delta_direct_pct", "mean"),
            delta_indirect_pct=("delta_indirect_pct", "mean"),
            delta_total_pct=("delta_total_pct", "mean"),
        )
    )

    vmax = max(
        float(
            np.nanmax(
                np.abs(
                    mean_comp[["delta_direct_pct", "delta_indirect_pct", "delta_total_pct"]].to_numpy()
                )
            )
        ),
        5.0,
    )

    for r_idx, (fail_rg, fail_lbl) in enumerate(fail_specs):
        sub_rg = mean_comp[mean_comp["run_group"] == fail_rg]
        for c_idx, (col, col_title) in enumerate(metrics):
            ax = axes[r_idx, c_idx]
            piv = (
                sub_rg.pivot(index="workload", columns="month_number", values=col)
                .reindex(index=WORKLOAD_ORDER, columns=months)
            )
            mat = piv.to_numpy(dtype=float)

            im = ax.imshow(
                mat,
                aspect="auto",
                cmap="RdBu_r",
                vmin=-vmax,
                vmax=vmax,
            )

            for i in range(mat.shape[0]):
                for j in range(mat.shape[1]):
                    val = mat[i, j]
                    if np.isfinite(val):
                        txt_color = "white" if abs(val) > vmax * 0.55 else "black"
                        ax.text(
                            j,
                            i,
                            f"{val:+.1f}",
                            ha="center",
                            va="center",
                            fontsize=7.2,
                            color=txt_color,
                        )

            if r_idx == 0:
                ax.set_title(col_title, fontsize=11, fontweight="bold")
            if c_idx == 0:
                ax.set_ylabel(f"{fail_lbl}\nWorkload Intensity", fontsize=10, fontweight="bold")
                ax.set_yticks(np.arange(len(WORKLOAD_ORDER)))
                ax.set_yticklabels([WORKLOAD_LABELS[w] for w in WORKLOAD_ORDER], fontsize=8.5)
            if r_idx == n_rows - 1:
                ax.set_xticks(np.arange(12))
                ax.set_xticklabels(calendar.month_abbr[1:], fontsize=8.5)
                ax.set_xlabel("Month (2023 UTC)")

    cbar = fig.colorbar(im, ax=axes.ravel().tolist(), shrink=0.82, pad=0.02)
    cbar.set_label("1-to-1 Change vs. No Failure (%)")

    fig.suptitle(
        "Monthly 1-to-1 Failure vs. Non-Failure Comparison (% Change in Direct, Indirect, and Total Water)",
        fontsize=13,
        fontweight="bold",
        y=1.02,
    )
    out_path = OUT_DIR / "monthly_1to1_failure_delta_heatmaps.png"
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def main() -> None:
    df = load_monthly_intensity_data(scenario=0)
    comp = build_monthly_1to1_table(df)

    csv_path = OUT_DIR / "monthly_intensity_1to1_summary.csv"
    comp.to_csv(csv_path, index=False)

    p_direct = plot_monthly_water_metric(
        df,
        value_col="direct_water_l",
        title="Monthly Direct Cooling Water by Workload Intensity (No Failure vs. Failure Models)",
        y_label="Direct Cooling Water (m³ / month)",
        filename="monthly_direct_water_by_intensity.png",
    )
    p_indirect = plot_monthly_water_metric(
        df,
        value_col="indirect_water_l",
        title="Monthly Indirect Grid Water by Workload Intensity (No Failure vs. Failure Models)",
        y_label="Indirect Grid Water (m³ / month)",
        filename="monthly_indirect_water_by_intensity.png",
    )
    p_total = plot_monthly_water_metric(
        df,
        value_col="total_water_l",
        title="Monthly Total Operational Water by Workload Intensity (Supported Hours, Tw ≥ -1.1 °C)",
        y_label="Total Operational Water (m³ / month)",
        filename="monthly_total_water_by_intensity.png",
    )
    p_wue = plot_monthly_wue_comparison(df)
    p_heat = plot_monthly_1to1_delta_heatmaps(comp)

    print("\n=== MONTHLY 9-CITY MEAN SUMMARY BY WORKLOAD INTENSITY (NO FAILURE) ===")
    nf_piv = (
        df[df["run_group"] == "No_Failure"]
        .groupby(["workload", "month_number"], as_index=False)["total_water_l"]
        .mean()
        .pivot(index="workload", columns="month_number", values="total_water_l")
        .reindex(WORKLOAD_ORDER)
    )
    nf_piv.columns = calendar.month_abbr[1:]
    print((nf_piv / 1000.0).to_string(float_format=lambda x: f"{x:,.2f}"))

    print(f"\nSaved monthly summary CSV:     {csv_path}")
    print(f"Saved Direct Water plot:       {p_direct}")
    print(f"Saved Indirect Water plot:     {p_indirect}")
    print(f"Saved Total Water plot:        {p_total}")
    print(f"Saved Total & Direct WUE plot: {p_wue}")
    if p_heat is not None:
        print(f"Saved 1-to-1 Delta heatmaps:   {p_heat}")


if __name__ == "__main__":
    main()
