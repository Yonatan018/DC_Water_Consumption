"""
Signed ΔWUE (Failure - No_Failure) & Failure-Model Comparison Plots
-------------------------------------------------------------------
Writes per-workload, per-metric (direct, indirect, total) static PNGs under:

    results/comparison/<Workload>/
      netflix/{direct,indirect,total}/
      prefab/{direct,indirect,total}/
      facebook/{direct,indirect,total}/
      overall_per_country/{direct,indirect,total}/
      failure_types_avg_countries/{direct,indirect,total}/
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

_THIS_DIR = Path(__file__).resolve().parent
_PKG_DIR = _THIS_DIR.parent
_REPO_ROOT = _PKG_DIR.parent
for _p in (str(_THIS_DIR), str(_PKG_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from ThirstFlop_EU.experiment_config import SCENARIOS  # noqa: E402
from failure_workload_and_country_plots import (  # noqa: E402
    FAILURE_MODELS,
    RESULTS_ROOT,
    WORKLOAD_ORDER,
    WUE_SPECS,
    extract_daily_failure_counts,
    load_country_daily_wue,
)

COMPARISON_ROOT = RESULTS_ROOT / "comparison"
YEAR = 2023


def _safe_div(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    return np.where(den > 0.0, num / den, np.nan)


def _country_daily_matrix(
        df: pd.DataFrame, col: str, full_dates: pd.DatetimeIndex
) -> pd.DataFrame:
    d = df.copy()
    d["date_utc"] = (
        pd.to_datetime(d["date_utc"], utc=True, errors="raise")
        .dt.tz_localize(None)
        .dt.normalize()
    )
    mat = d.groupby(["date_utc", "country"], as_index=True)[col].mean().unstack("country")
    return mat.reindex(full_dates)


def _country_monthly_table(daily_df: pd.DataFrame) -> pd.DataFrame:
    df = daily_df.copy()
    df["month_number"] = df["date_utc"].dt.month
    m_c = df.groupby(["country", "month_number"], as_index=False).agg(
        tot_e=("E_IT_kwh", "sum"),
        supp_e=("supported_energy_kwh", "sum"),
        dir_w=("direct_water_supported_hours_l", lambda s: s.sum(min_count=1)),
        ind_w=("indirect_water_full_day_l", "sum"),
        tot_w=("total_water_supported_hours_l", lambda s: s.sum(min_count=1)),
    )
    supp_e = m_c["supp_e"].to_numpy(dtype=float)
    tot_e = m_c["tot_e"].to_numpy(dtype=float)
    m_c["wue_direct"] = _safe_div(m_c["dir_w"].to_numpy(dtype=float), supp_e)
    m_c["wue_indirect"] = _safe_div(m_c["ind_w"].to_numpy(dtype=float), tot_e)
    m_c["wue_total"] = _safe_div(m_c["tot_w"].to_numpy(dtype=float), supp_e)
    return m_c


def _signed_delta_matrix(
        f_mat: pd.DataFrame, nf_mat: pd.DataFrame
) -> pd.DataFrame:
    """Failure - No_Failure aligned on index/columns; 0.0 where both are 0 or finite diff is 0."""
    common_cols = sorted(set(f_mat.columns).intersection(nf_mat.columns))
    if not common_cols:
        return pd.DataFrame(index=f_mat.index)
    f_sub = f_mat[common_cols].reindex(nf_mat.index)
    nf_sub = nf_mat[common_cols]
    delta = f_sub - nf_sub
    return delta


def _save_country_delta_plots(
        out_dir: Path,
        tag: str,
        y_lbl: str,
        workload: str,
        label: str,
        scenario: int,
        daily_delta: pd.DataFrame,
        monthly_delta: pd.DataFrame,
        fail_counts: pd.Series | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = workload.lower()
    months = np.arange(1, 13)
    cmap = plt.get_cmap("tab10")

    # Daily per-country signed ΔWUE
    has_fail = fail_counts is not None and float(fail_counts.sum()) > 0.0
    if has_fail:
        fig, (ax, ax_f) = plt.subplots(
            2, 1, figsize=(14.5, 8.0), sharex=True, gridspec_kw={"height_ratios": [3.2, 1.0]}
        )
    else:
        fig, ax = plt.subplots(figsize=(14.5, 6.0))
        ax_f = None

    ax.axhline(0.0, color="#222222", linestyle="--", linewidth=1.0)
    for idx, country in enumerate(daily_delta.columns):
        s = daily_delta[country]
        ax.plot(s.index, s.to_numpy(dtype=float), linewidth=1.2, color=cmap(idx % 10), label=country)

    ax.set_title(
        f"Daily Δ {y_lbl} (Failure − No Failure) — {label}, {workload} (S{scenario})",
        fontsize=12,
        fontweight="bold",
    )
    ax.set_ylabel(f"Δ {y_lbl}")
    ax.yaxis.set_major_formatter(ticker.FormatStrFormatter("%+.4f"))
    ax.grid(True, alpha=0.3)
    ax.legend(title="Country", bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=8.5)

    if has_fail and ax_f is not None and fail_counts is not None:
        aligned = fail_counts.reindex(daily_delta.index, fill_value=0.0)
        ax_f.bar(aligned.index, aligned.to_numpy(dtype=float), width=1.1, color="#d62728", alpha=0.8)
        ax_f.set_ylabel("Failures / Day", fontsize=9)
        ax_f.grid(axis="y", alpha=0.3)

    ax_x = ax_f if ax_f is not None else ax
    ax_x.set_xlabel("Date (2023 UTC)")
    ax_x.xaxis.set_major_locator(mdates.MonthLocator())
    ax_x.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    fig.tight_layout()
    fig.savefig(
        out_dir / f"delta_wue_{tag}_{label.lower().replace(' ', '_')}_daily_s{scenario}_{slug}.png",
        dpi=200,
        bbox_inches="tight",
        )
    plt.close(fig)

    # Monthly per-country signed ΔWUE
    fig_m, ax_m = plt.subplots(figsize=(13.5, 6.0))
    ax_m.axhline(0.0, color="#222222", linestyle="--", linewidth=1.0)
    for idx, country in enumerate(monthly_delta.columns):
        vals = monthly_delta[country].reindex(months).to_numpy(dtype=float)
        ax_m.plot(months, vals, marker="o", linewidth=2.0, color=cmap(idx % 10), label=country)

    ax_m.set_title(
        f"Monthly Δ {y_lbl} (Failure − No Failure) — {label}, {workload} (S{scenario})",
        fontsize=12,
        fontweight="bold",
    )
    ax_m.set_ylabel(f"Δ {y_lbl}")
    ax_m.set_xlabel("Month (2023 UTC)")
    ax_m.set_xlim(1, 12)
    ax_m.set_xticks(months)
    ax_m.set_xticklabels(calendar.month_abbr[1:])
    ax_m.yaxis.set_major_formatter(ticker.FormatStrFormatter("%+.4f"))
    ax_m.grid(True, alpha=0.3)
    ax_m.legend(title="Country", bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=8.5)
    fig_m.tight_layout()
    fig_m.savefig(
        out_dir / f"delta_wue_{tag}_{label.lower().replace(' ', '_')}_monthly_s{scenario}_{slug}.png",
        dpi=200,
        bbox_inches="tight",
        )
    plt.close(fig_m)

def _plot_failure_bars_below(
        ax_fail: plt.Axes,
        dates_or_months: np.ndarray | pd.DatetimeIndex,
        counts_by_model: dict[str, np.ndarray],
        is_monthly: bool,
) -> None:
    models = [name for name, _, _ in FAILURE_MODELS if name in counts_by_model]
    if not models:
        return

    color_map = {name: clr for name, _, clr in FAILURE_MODELS}
    n = len(models)

    if is_monthly:
        x = np.asarray(dates_or_months, dtype=float)
        width = min(0.78 / n, 0.26)
        for i, name in enumerate(models):
            offset = (i - (n - 1) / 2.0) * width
            ax_fail.bar(
                x + offset,
                counts_by_model[name],
                width=width * 0.92,
                color=color_map.get(name, "#555555"),
                alpha=0.88,
                label=name,
                )
        ax_fail.set_ylabel("Failures / Month", fontsize=9)
    else:
        # Side-by-side day offsets for daily comparisons (pair with sharex date axis)
        x_num = mdates.date2num(pd.to_datetime(dates_or_months))
        width = 0.28
        for i, name in enumerate(models):
            offset = (i - (n - 1) / 2.0) * width
            ax_fail.bar(
                x_num + offset,
                counts_by_model[name],
                width=width,
                color=color_map.get(name, "#555555"),
                alpha=0.85,
                label=name,
                )
        ax_fail.set_ylabel("Failures / Day", fontsize=9)

    ax_fail.grid(axis="y", alpha=0.3)
    ax_fail.legend(loc="upper right", ncol=n, fontsize=8.5, framealpha=0.95)

def plot_workload_comparisons(workload: str, scenario: int) -> None:
    nf_df = load_country_daily_wue("No_Failure", workload, scenario)
    if nf_df is None or nf_df.empty:
        return

    full_dates = pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31", freq="D")
    months = np.arange(1, 13)
    slug = workload.lower()
    wl_out = COMPARISON_ROOT / workload

    nf_monthly_tbl = _country_monthly_table(nf_df)

    failure_daily_dfs: dict[str, pd.DataFrame] = {}
    failure_monthly_tbls: dict[str, pd.DataFrame] = {}
    failure_counts: dict[str, pd.Series] = {}

    for ftype, rg, _ in FAILURE_MODELS:
        fdf = load_country_daily_wue(rg, workload, scenario)
        failure_counts[ftype] = extract_daily_failure_counts(rg, workload, ftype, scenario)
        if fdf is not None and not fdf.empty:
            failure_daily_dfs[ftype] = fdf
            failure_monthly_tbls[ftype] = _country_monthly_table(fdf)

    if not failure_daily_dfs:
        return

    for tag, col, y_lbl in WUE_SPECS:
        nf_d_mat = _country_daily_matrix(nf_df, col, full_dates)
        nf_m_piv = nf_monthly_tbl.pivot(index="month_number", columns="country", values=col).reindex(months)

        per_model_d_deltas: list[pd.DataFrame] = []
        per_model_m_deltas: list[pd.DataFrame] = []
        model_avg_daily: dict[str, pd.Series] = {}
        model_avg_monthly: dict[str, pd.Series] = {}

        # 1. netflix / prefab / facebook (each vs No_Failure per country)
        for ftype, _, _ in FAILURE_MODELS:
            if ftype not in failure_daily_dfs:
                continue
            f_d_mat = _country_daily_matrix(failure_daily_dfs[ftype], col, full_dates)
            f_m_piv = failure_monthly_tbls[ftype].pivot(
                index="month_number", columns="country", values=col
            ).reindex(months)

            d_delta = _signed_delta_matrix(f_d_mat, nf_d_mat)
            m_delta = _signed_delta_matrix(f_m_piv, nf_m_piv)

            per_model_d_deltas.append(d_delta)
            per_model_m_deltas.append(m_delta)
            model_avg_daily[ftype] = f_d_mat.mean(axis=1)
            model_avg_monthly[ftype] = f_m_piv.mean(axis=1)

            _save_country_delta_plots(
                out_dir=wl_out / ftype.lower() / tag,
                tag=tag,
                y_lbl=y_lbl,
                workload=workload,
                label=ftype,
                scenario=scenario,
                daily_delta=d_delta,
                monthly_delta=m_delta,
                fail_counts=failure_counts[ftype],
            )

        # 2. overall_per_country (average of available failures vs No_Failure per country)
        if per_model_d_deltas:
            avg_f_d = pd.concat(per_model_d_deltas, keys=range(len(per_model_d_deltas))).groupby(level=1).mean()
            avg_f_m = pd.concat(per_model_m_deltas, keys=range(len(per_model_m_deltas))).groupby(level=1).mean()
            combined_cnt = pd.concat(list(failure_counts.values()), axis=1).sum(axis=1)

            _save_country_delta_plots(
                out_dir=wl_out / "overall_per_country" / tag,
                tag=tag,
                y_lbl=y_lbl,
                workload=workload,
                label="Overall Failures",
                scenario=scenario,
                daily_delta=avg_f_d,
                monthly_delta=avg_f_m,
                fail_counts=combined_cnt,
            )

        # 3. failure_types_avg_countries (average across all countries, comparing the 3 failure types)
        ft_out = wl_out / "failure_types_avg_countries" / tag
        ft_out.mkdir(parents=True, exist_ok=True)

        daily_counts_by_model = {
            ftype: failure_counts[ftype].reindex(full_dates, fill_value=0.0).to_numpy(dtype=float)
            for ftype, _, _ in FAILURE_MODELS
            if ftype in failure_counts
        }
        monthly_counts_by_model = {
            ftype: (
                failure_counts[ftype]
                .groupby(failure_counts[ftype].index.month)
                .sum()
                .reindex(months, fill_value=0.0)
                .to_numpy(dtype=float)
            )
            for ftype, _, _ in FAILURE_MODELS
            if ftype in failure_counts
        }

        fig_d, (ax_d_top, ax_d_bot) = plt.subplots(
            2, 1, figsize=(14.5, 8.2), sharex=True, gridspec_kw={"height_ratios": [2.6, 1.1]}
        )
        nf_avg_d = nf_d_mat.mean(axis=1)
        ax_d_top.plot(full_dates, nf_avg_d.to_numpy(dtype=float), linestyle="--", linewidth=1.3, color="#333333", label="No Failure (avg)")
        for ftype, _, clr in FAILURE_MODELS:
            if ftype in model_avg_daily:
                s = model_avg_daily[ftype].reindex(full_dates)
                ax_d_top.plot(full_dates, s.to_numpy(dtype=float), linewidth=1.6, color=clr, label=ftype)
        ax_d_top.set_title(f"Country-Avg Daily {y_lbl} — Failure Types ({workload}, S{scenario})", fontsize=12, fontweight="bold")
        ax_d_top.set_ylabel(y_lbl)
        ax_d_top.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.4f"))
        ax_d_top.grid(True, alpha=0.3)
        ax_d_top.legend(loc="upper right", framealpha=0.95)
        _plot_failure_bars_below(ax_d_bot, full_dates, daily_counts_by_model, is_monthly=False)
        ax_d_bot.set_xlabel("Date (2023 UTC)")
        ax_d_bot.xaxis.set_major_locator(mdates.MonthLocator())
        ax_d_bot.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        fig_d.tight_layout()
        fig_d.savefig(ft_out / f"failure_types_avg_countries_{tag}_daily_s{scenario}_{slug}.png", dpi=200, bbox_inches="tight")
        plt.close(fig_d)

        fig_m, (ax_m_top, ax_m_bot) = plt.subplots(
            2, 1, figsize=(13.5, 7.8), sharex=True, gridspec_kw={"height_ratios": [2.6, 1.1]}
        )
        nf_avg_m = nf_m_piv.mean(axis=1).reindex(months)
        ax_m_top.plot(months, nf_avg_m.to_numpy(dtype=float), marker="s", linestyle="--", linewidth=1.5, color="#333333", label="No Failure (avg)")
        for ftype, _, clr in FAILURE_MODELS:
            if ftype in model_avg_monthly:
                s = model_avg_monthly[ftype].reindex(months)
                ax_m_top.plot(months, s.to_numpy(dtype=float), marker="o", linewidth=2.2, color=clr, label=ftype)
        ax_m_top.set_title(f"Country-Avg Monthly {y_lbl} — Failure Types ({workload}, S{scenario})", fontsize=12, fontweight="bold")
        ax_m_top.set_ylabel(y_lbl)
        ax_m_top.set_xlabel("Month (2023 UTC)")
        ax_m_top.set_xlim(0.4, 12.6)
        ax_m_top.set_xticks(months)
        ax_m_top.set_xticklabels(calendar.month_abbr[1:])
        ax_m_top.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.4f"))
        ax_m_top.grid(True, alpha=0.3)
        ax_m_top.legend(loc="upper right", framealpha=0.95)
        _plot_failure_bars_below(ax_m_bot, months, monthly_counts_by_model, is_monthly=True)
        fig_m.tight_layout()
        fig_m.savefig(ft_out / f"failure_types_avg_countries_{tag}_monthly_s{scenario}_{slug}.png", dpi=200, bbox_inches="tight")
        plt.close(fig_m)


def main() -> None:
    workloads = sorted({
        p.name
        for rg in ("No_Failure", "Failure/Facebook", "Failure/Netflix", "Failure/Prefab")
        for p in (RESULTS_ROOT / rg / "DailyCSV").glob("*")
        if p.is_dir() and not p.name.startswith(".")
    })
    ordered = [w for w in WORKLOAD_ORDER if w in workloads] + [
        w for w in workloads if w not in WORKLOAD_ORDER
    ]

    for scen in SCENARIOS:
        for wl in ordered:
            plot_workload_comparisons(wl, scen)

    print(f"Saved comparison plots under {COMPARISON_ROOT}")


if __name__ == "__main__":
    main()
