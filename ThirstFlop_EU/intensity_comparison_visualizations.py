"""
Workload Intensity Stacked Bar & 1-to-1 Failure vs. Non-Failure Comparison
--------------------------------------------------------------------------
Reads AnnualCSV outputs across all workload intensities for No_Failure and
Failure/* models, computes 1-to-1 deltas per city and 9-city averages, and
exports:
  1. intensity_stacked_components_1to1.png (Direct + Indirect stacked bars + % delta)
  2. intensity_stacked_countries_1to1.png  (9-country stacked bars, 1-to-1 paired)
  3. intensity_1to1_all_cities_grid.png    (3x3 per-city 1-to-1 stacked comparison)
  4. intensity_1to1_comparison_summary.csv (Complete 1-to-1 numerical table)
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
from matplotlib.patches import Patch

SCRIPT_DIR = Path(__file__).resolve().parent
RESULTS_ROOT = SCRIPT_DIR / "results"
OUT_DIR = RESULTS_ROOT / "Intensity_Comparison"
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

WORKLOAD_DISPLAY = {
    "Low": "Low",
    "CPU_Intensive": "CPU\nIntensive",
    "Baseline": "Baseline",
    "Bursty": "Bursty",
    "GPU_Intensive": "GPU\nIntensive",
    "High": "High",
    "Extreme": "Extreme",
}

CONDITION_SPECS = [
    ("No_Failure", "No Failure", "#2b5c8f", ""),
    ("Failure/Facebook", "Failure (Facebook)", "#c0392b", "//"),
    ("Failure/Netflix", "Failure (Netflix)", "#d97706", ".."),
    ("Failure/Prefab", "Failure (Prefab)", "#0f766e", "\\\\"),
]


def load_all_annual_summaries(scenario: int = 0) -> pd.DataFrame:
    """Collect annual_water_summary CSVs across No_Failure and all Failure/* groups."""
    rows: list[pd.DataFrame] = []

    for run_group, label, _, _ in CONDITION_SPECS:
        annual_root = RESULTS_ROOT / run_group / "AnnualCSV"
        if not annual_root.is_dir():
            continue

        for workload in WORKLOAD_ORDER:
            slug = workload.lower()
            csv_file = (
                annual_root
                / workload
                / f"annual_water_summary_scenario_{scenario}_{slug}.csv"
            )
            if not csv_file.is_file():
                continue

            df = pd.read_csv(csv_file)
            df["run_group"] = run_group
            df["condition_label"] = label
            df["workload"] = workload
            rows.append(df)

    if not rows:
        raise FileNotFoundError(
            f"No annual_water_summary_scenario_{scenario}_*.csv files found under {RESULTS_ROOT}"
        )

    combined = pd.concat(rows, ignore_index=True)
    combined["full_year_operational_water_l"] = (
        combined["direct_water_supported_hours_l"]
        + combined["indirect_water_full_year_l"]
    )
    return combined


def build_1to1_comparison_table(df: pd.DataFrame) -> pd.DataFrame:
    """Join each Failure/* run 1-to-1 against No_Failure on (location, workload)."""
    nf = df[df["run_group"] == "No_Failure"][
        [
            "location",
            "country",
            "workload",
            "IT_energy_full_year_kwh",
            "direct_water_supported_hours_l",
            "indirect_water_supported_hours_l",
            "indirect_water_full_year_l",
            "total_water_supported_hours_l",
            "full_year_operational_water_l",
        ]
    ].rename(
        columns={
            "IT_energy_full_year_kwh": "no_fail_it_kwh",
            "direct_water_supported_hours_l": "no_fail_direct_l",
            "indirect_water_supported_hours_l": "no_fail_indirect_supp_l",
            "indirect_water_full_year_l": "no_fail_indirect_full_l",
            "total_water_supported_hours_l": "no_fail_total_supp_l",
            "full_year_operational_water_l": "no_fail_full_year_l",
        }
    )

    fail_df = df[df["run_group"] != "No_Failure"].copy()
    comp = fail_df.merge(
        nf,
        on=["location", "country", "workload"],
        how="inner",
        validate="many_to_one",
    )

    comp["delta_it_kwh"] = comp["IT_energy_full_year_kwh"] - comp["no_fail_it_kwh"]
    comp["delta_it_pct"] = (comp["delta_it_kwh"] / comp["no_fail_it_kwh"]) * 100.0

    comp["delta_direct_l"] = (
        comp["direct_water_supported_hours_l"] - comp["no_fail_direct_l"]
    )
    comp["delta_direct_pct"] = (
        comp["delta_direct_l"] / comp["no_fail_direct_l"]
    ) * 100.0

    comp["delta_total_supp_l"] = (
        comp["total_water_supported_hours_l"] - comp["no_fail_total_supp_l"]
    )
    comp["delta_total_supp_pct"] = (
        comp["delta_total_supp_l"] / comp["no_fail_total_supp_l"]
    ) * 100.0

    comp["delta_full_year_l"] = (
        comp["full_year_operational_water_l"] - comp["no_fail_full_year_l"]
    )
    comp["delta_full_year_pct"] = (
        comp["delta_full_year_l"] / comp["no_fail_full_year_l"]
    ) * 100.0

    comp["workload"] = pd.Categorical(
        comp["workload"], categories=WORKLOAD_ORDER, ordered=True
    )
    return comp.sort_values(["run_group", "location", "workload"]).reset_index(drop=True)


def plot_stacked_components_1to1(df: pd.DataFrame, comp: pd.DataFrame) -> Path:
    """
    Top: Stacked barplot (Direct + Indirect Supported + Indirect Out-of-Domain)
         grouped 1-to-1 by workload intensity across No_Failure and Failure models.
    Bottom: 1-to-1 % change in Total Supported Water (Failure vs. No_Failure).
    """
    active_specs = [
        spec for spec in CONDITION_SPECS if spec[0] in set(df["run_group"].unique())
    ]
    n_conds = len(active_specs)
    x = np.arange(len(WORKLOAD_ORDER))
    total_group_width = 0.82
    bar_w = total_group_width / n_conds

    mean_df = (
        df.groupby(["run_group", "condition_label", "workload"], as_index=False)
        .agg(
            direct_l=("direct_water_supported_hours_l", "mean"),
            indirect_supp_l=("indirect_water_supported_hours_l", "mean"),
            indirect_ood_l=("indirect_water_out_of_domain_hours_l", "mean"),
            total_supp_l=("total_water_supported_hours_l", "mean"),
            full_year_l=("full_year_operational_water_l", "mean"),
        )
    )

    fig, (ax_top, ax_bot) = plt.subplots(
        nrows=2,
        ncols=1,
        figsize=(15.5, 9.2),
        sharex=True,
        gridspec_kw={"height_ratios": [2.7, 1.15]},
    )

    # Distinct component colors; hatch + border color distinguishes Failure vs No Failure
    c_direct = "#1f78b4"
    c_ind_supp = "#6baed6"
    c_ind_ood = "#bdd7e7"

    nf_lookup = (
        mean_df[mean_df["run_group"] == "No_Failure"]
        .set_index("workload")["total_supp_l"]
        .to_dict()
    )

    for idx, (run_group, label, edge_col, hatch) in enumerate(active_specs):
        offsets = x - (total_group_width / 2.0) + (idx + 0.5) * bar_w
        sub = (
            mean_df[mean_df["run_group"] == run_group]
            .set_index("workload")
            .reindex(WORKLOAD_ORDER)
        )

        d_vals = sub["direct_l"].to_numpy(dtype=float) / 1000.0
        is_vals = sub["indirect_supp_l"].to_numpy(dtype=float) / 1000.0
        io_vals = sub["indirect_ood_l"].to_numpy(dtype=float) / 1000.0
        tot_full = d_vals + is_vals + io_vals

        ax_top.bar(
            offsets,
            d_vals,
            width=bar_w * 0.90,
            color=c_direct,
            edgecolor=edge_col,
            linewidth=1.3,
            hatch=hatch,
        )
        ax_top.bar(
            offsets,
            is_vals,
            bottom=d_vals,
            width=bar_w * 0.90,
            color=c_ind_supp,
            edgecolor=edge_col,
            linewidth=1.3,
            hatch=hatch,
        )
        ax_top.bar(
            offsets,
            io_vals,
            bottom=d_vals + is_vals,
            width=bar_w * 0.90,
            color=c_ind_ood,
            edgecolor=edge_col,
            linewidth=1.3,
            hatch=hatch,
        )

        # Annotate 1-to-1 % change on Failure bars
        if run_group != "No_Failure":
            supp_vals = sub["total_supp_l"].to_numpy(dtype=float)
            for xi, y_top, s_val, wl in zip(offsets, tot_full, supp_vals, WORKLOAD_ORDER):
                nf_val = nf_lookup.get(wl, np.nan)
                if np.isfinite(s_val) and np.isfinite(nf_val) and nf_val > 0:
                    pct = (s_val - nf_val) / nf_val * 100.0
                    ax_top.text(
                        xi,
                        y_top + 1.2,
                        f"{pct:+.1f}%",
                        ha="center",
                        va="bottom",
                        fontsize=7.5,
                        fontweight="bold",
                        color=edge_col,
                        rotation=90 if n_conds > 2 else 0,
                    )

    ax_top.set_ylabel("Annual Operational Water (m³ / year, 9-City Mean)")
    ax_top.set_title(
        "1-to-1 Workload Intensity Comparison: Stacked Direct & Indirect Water (No Failure vs. Failure Models)",
        fontsize=12.5,
        fontweight="bold",
    )
    ax_top.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.0f}"))
    ax_top.grid(axis="y", alpha=0.3)
    ax_top.set_ylim(0, ax_top.get_ylim()[1] * 1.18)

    # Dual legend: Water Components (fill) + Experiment Condition (hatch/border)
    comp_handles = [
        Patch(facecolor=c_direct, edgecolor="#333333", label="Direct Cooling Water (Tw ≥ -1.1 °C)"),
        Patch(facecolor=c_ind_supp, edgecolor="#333333", label="Indirect Grid Water (Tw ≥ -1.1 °C)"),
        Patch(facecolor=c_ind_ood, edgecolor="#333333", label="Indirect Grid Water (Tw < -1.1 °C)"),
    ]
    cond_handles = [
        Patch(facecolor="white", edgecolor=ec, linewidth=1.5, hatch=ht, label=lbl)
        for _, lbl, ec, ht in active_specs
    ]
    leg1 = ax_top.legend(
        handles=comp_handles,
        title="Water Component (Stacked)",
        loc="upper left",
        framealpha=0.95,
    )
    ax_top.add_artist(leg1)
    ax_top.legend(
        handles=cond_handles,
        title="Condition (1-to-1 Bars Left → Right)",
        loc="upper left",
        bbox_to_anchor=(0.27, 1.0),
        framealpha=0.95,
    )

    # Bottom panel: 1-to-1 percentage delta vs. No_Failure at each intensity
    fail_specs = [s for s in active_specs if s[0] != "No_Failure"]
    n_fail = len(fail_specs)
    fail_group_w = 0.72
    fail_bar_w = fail_group_w / max(n_fail, 1)

    comp_mean = (
        comp.groupby(["run_group", "condition_label", "workload"], observed=False, as_index=False)
        .agg(
            delta_supp_pct=("delta_total_supp_pct", "mean"),
            delta_direct_pct=("delta_direct_pct", "mean"),
        )
    )

    for idx, (run_group, label, color, _) in enumerate(fail_specs):
        offsets = x - (fail_group_w / 2.0) + (idx + 0.5) * fail_bar_w
        sub = (
            comp_mean[comp_mean["run_group"] == run_group]
            .set_index("workload")
            .reindex(WORKLOAD_ORDER)
        )
        deltas = sub["delta_supp_pct"].to_numpy(dtype=float)
        bars = ax_bot.bar(
            offsets,
            deltas,
            width=fail_bar_w * 0.88,
            color=color,
            alpha=0.88,
            label=f"{label} vs. No Failure",
        )
        for bar, val in zip(bars, deltas):
            if np.isfinite(val):
                y_pos = val + (0.4 if val >= 0 else -1.1)
                ax_bot.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    y_pos,
                    f"{val:+.1f}%",
                    ha="center",
                    va="bottom" if val >= 0 else "top",
                    fontsize=7.8,
                    fontweight="bold",
                    color=color,
                )

    ax_bot.axhline(0, color="black", linewidth=0.9, linestyle="--")
    ax_bot.set_ylabel("1-to-1 Δ Water (%)")
    ax_bot.set_xlabel("Workload Intensity Profile (Ordered Low → Extreme)")
    ax_bot.set_xticks(x)
    ax_bot.set_xticklabels([WORKLOAD_DISPLAY[w] for w in WORKLOAD_ORDER])
    ax_bot.grid(axis="y", alpha=0.3)
    y_min, y_max = ax_bot.get_ylim()
    ax_bot.set_ylim(min(y_min * 1.25, -2.0), max(y_max * 1.25, 5.0))
    ax_bot.legend(loc="upper right", ncol=max(n_fail, 1), framealpha=0.95)

    fig.tight_layout()
    out_path = OUT_DIR / "intensity_stacked_components_1to1.png"
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_stacked_countries_1to1(df: pd.DataFrame) -> Path:
    """
    Paired 1-to-1 stacked barplot where each bar stacks all 9 European countries
    (total_water_supported_hours_l in m³/year) for No Failure vs. Failure at each intensity.
    """
    # Compare No_Failure side-by-side against each available Failure model in subplots
    fail_groups = [
        (rg, lbl)
        for rg, lbl, _, _ in CONDITION_SPECS
        if rg != "No_Failure" and rg in set(df["run_group"].unique())
    ]
    if not fail_groups:
        fail_groups = [("No_Failure", "No Failure")]

    # Order countries from largest water consumer to smallest so stack order is clean
    country_order = (
        df[df["run_group"] == "No_Failure"]
        .groupby("country")["total_water_supported_hours_l"]
        .mean()
        .sort_values(ascending=False)
        .index.tolist()
    )
    cmap = plt.get_cmap("tab10")
    country_colors = {c: cmap(i) for i, c in enumerate(country_order)}

    fig, axes = plt.subplots(
        nrows=len(fail_groups),
        ncols=1,
        figsize=(14.5, 4.6 * len(fail_groups)),
        sharex=True,
    )
    if len(fail_groups) == 1:
        axes = [axes]

    x = np.arange(len(WORKLOAD_ORDER))
    bar_w = 0.36

    nf_piv = (
        df[df["run_group"] == "No_Failure"]
        .pivot(index="workload", columns="country", values="total_water_supported_hours_l")
        .reindex(index=WORKLOAD_ORDER, columns=country_order)
        / 1000.0
    )

    for ax, (fail_rg, fail_lbl) in zip(axes, fail_groups):
        fl_piv = (
            df[df["run_group"] == fail_rg]
            .pivot(index="workload", columns="country", values="total_water_supported_hours_l")
            .reindex(index=WORKLOAD_ORDER, columns=country_order)
            / 1000.0
        )

        bottom_nf = np.zeros(len(WORKLOAD_ORDER))
        bottom_fl = np.zeros(len(WORKLOAD_ORDER))

        for country in country_order:
            vals_nf = nf_piv[country].fillna(0.0).to_numpy()
            vals_fl = fl_piv[country].fillna(0.0).to_numpy()

            ax.bar(
                x - bar_w / 2.0 - 0.02,
                vals_nf,
                width=bar_w,
                bottom=bottom_nf,
                color=country_colors[country],
                edgecolor="white",
                linewidth=0.6,
                label=country if ax is axes[0] else "_nolegend_",
            )
            ax.bar(
                x + bar_w / 2.0 + 0.02,
                vals_fl,
                width=bar_w,
                bottom=bottom_fl,
                color=country_colors[country],
                edgecolor="#111111",
                linewidth=0.7,
                hatch="//",
            )
            bottom_nf += vals_nf
            bottom_fl += vals_fl

        for xi, tot_nf, tot_fl in zip(x, bottom_nf, bottom_fl):
            if tot_nf > 0 and tot_fl > 0:
                pct = (tot_fl - tot_nf) / tot_nf * 100.0
                ax.text(
                    xi + bar_w / 2.0 + 0.02,
                    tot_fl + 8.0,
                    f"{pct:+.1f}%",
                    ha="center",
                    va="bottom",
                    fontsize=8.5,
                    fontweight="bold",
                    color="#8c1d1d",
                )

        ax.set_ylabel("9-Country Sum Water (m³ / yr)")
        ax.set_title(
            f"1-to-1 Country-Stacked Comparison: No Failure (Solid Left) vs. {fail_lbl} (Hatched Right)",
            fontsize=11.5,
            fontweight="bold",
        )
        ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.0f}"))
        ax.grid(axis="y", alpha=0.3)
        ax.set_ylim(0, max(bottom_nf.max(), bottom_fl.max()) * 1.15)

    axes[-1].set_xticks(x)
    axes[-1].set_xticklabels([WORKLOAD_DISPLAY[w] for w in WORKLOAD_ORDER])
    axes[-1].set_xlabel("Workload Intensity Profile (Ordered Low → Extreme)")

    country_handles = [
        Patch(facecolor=country_colors[c], edgecolor="white", label=c)
        for c in country_order
    ]
    style_handles = [
        Patch(facecolor="#cccccc", edgecolor="white", label="Left Bar: No Failure"),
        Patch(facecolor="#cccccc", edgecolor="#111111", hatch="//", label="Right Bar: Failure Model"),
    ]
    leg_c = axes[0].legend(
        handles=country_handles,
        title="Country Stack (Top → Bottom)",
        bbox_to_anchor=(1.01, 1.0),
        loc="upper left",
    )
    axes[0].add_artist(leg_c)
    if len(axes) > 1:
        axes[1].legend(
            handles=style_handles,
            title="Bar Pairing",
            bbox_to_anchor=(1.01, 1.0),
            loc="upper left",
        )

    fig.tight_layout()
    out_path = OUT_DIR / "intensity_stacked_countries_1to1.png"
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def plot_all_cities_1to1_grid(df: pd.DataFrame) -> Path:
    """3x3 grid showing 1-to-1 Direct + Indirect stacked bars for every city."""
    active_specs = [
        spec for spec in CONDITION_SPECS if spec[0] in set(df["run_group"].unique())
    ]
    cities = (
        df[df["run_group"] == "No_Failure"]
        .groupby(["country", "location"], as_index=False)["total_water_supported_hours_l"]
        .mean()
        .sort_values("total_water_supported_hours_l", ascending=False)
    )

    fig, axes = plt.subplots(3, 3, figsize=(17, 12.5), sharex=True)
    axes_flat = axes.ravel()
    x = np.arange(len(WORKLOAD_ORDER))
    total_w = 0.80
    bar_w = total_w / len(active_specs)

    for ax, (_, row) in zip(axes_flat, cities.iterrows()):
        city = row["location"]
        country = row["country"]
        sub_city = df[df["location"] == city]

        for idx, (run_group, _, edge_col, hatch) in enumerate(active_specs):
            offsets = x - (total_w / 2.0) + (idx + 0.5) * bar_w
            sub = (
                sub_city[sub_city["run_group"] == run_group]
                .set_index("workload")
                .reindex(WORKLOAD_ORDER)
            )
            d_vals = sub["direct_water_supported_hours_l"].to_numpy(dtype=float) / 1000.0
            i_vals = sub["indirect_water_supported_hours_l"].to_numpy(dtype=float) / 1000.0

            ax.bar(
                offsets,
                d_vals,
                width=bar_w * 0.90,
                color="#1f78b4",
                edgecolor=edge_col,
                linewidth=1.0,
                hatch=hatch,
            )
            ax.bar(
                offsets,
                i_vals,
                bottom=d_vals,
                width=bar_w * 0.90,
                color="#74a9cf",
                edgecolor=edge_col,
                linewidth=1.0,
                hatch=hatch,
            )

        ax.set_title(f"{country} ({city})", fontsize=10.5, fontweight="bold")
        ax.grid(axis="y", alpha=0.3)
        ax.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.0f}"))

    for ax in axes[:, 0]:
        ax.set_ylabel("Supported Water (m³ / yr)")
    for ax in axes[2, :]:
        ax.set_xticks(x)
        ax.set_xticklabels([WORKLOAD_DISPLAY[w] for w in WORKLOAD_ORDER], fontsize=8.5)

    handles = [
        Patch(facecolor="#1f78b4", edgecolor="#333333", label="Direct Cooling Water"),
        Patch(facecolor="#74a9cf", edgecolor="#333333", label="Indirect Grid Water"),
    ] + [
        Patch(facecolor="white", edgecolor=ec, linewidth=1.4, hatch=ht, label=lbl)
        for _, lbl, ec, ht in active_specs
    ]
    fig.legend(
        handles=handles,
        loc="upper center",
        bbox_to_anchor=(0.5, 1.02),
        ncol=len(handles),
        framealpha=0.95,
    )
    fig.suptitle(
        "Per-City 1-to-1 Workload Intensity Comparison: No Failure vs. Failure Models (Supported Hours)",
        fontsize=13,
        fontweight="bold",
        y=1.05,
    )
    fig.tight_layout()
    out_path = OUT_DIR / "intensity_1to1_all_cities_grid.png"
    fig.savefig(out_path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    return out_path


def main() -> None:
    df = load_all_annual_summaries(scenario=0)
    comp = build_1to1_comparison_table(df)

    csv_out = OUT_DIR / "intensity_1to1_comparison_summary.csv"
    comp.to_csv(csv_out, index=False)

    p1 = plot_stacked_components_1to1(df, comp)
    p2 = plot_stacked_countries_1to1(df)
    p3 = plot_all_cities_1to1_grid(df)

    print("\n=== 1-TO-1 WORKLOAD INTENSITY COMPARISON (9-CITY MEAN, SUPPORTED HOURS) ===")
    summary_print = (
        comp.groupby(["condition_label", "workload"], observed=False, as_index=False)
        .agg(
            no_fail_total_l=("no_fail_total_supp_l", "mean"),
            failure_total_l=("total_water_supported_hours_l", "mean"),
            delta_total_l=("delta_total_supp_l", "mean"),
            delta_total_pct=("delta_total_supp_pct", "mean"),
            delta_direct_pct=("delta_direct_pct", "mean"),
        )
    )
    print(summary_print.to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

    print(f"\nSaved 1-to-1 comparison table: {csv_out}")
    print(f"Saved component stacked plot:  {p1}")
    print(f"Saved country stacked plot:    {p2}")
    print(f"Saved 9-city 1-to-1 grid:      {p3}")


if __name__ == "__main__":
    main()
