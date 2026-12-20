"""
Failure WUE (Direct, Indirect & Total) + Failure Count Plots Across Workloads
-----------------------------------------------------------------------------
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

from ThirstFlop_EU.experiment_config import SCENARIOS

SCRIPT_DIR = _THIS_DIR
ROOT_DIR = _REPO_ROOT
RESULTS_ROOT = _PKG_DIR / "results"
OUT_ROOT = RESULTS_ROOT / "Failure_Comparisons"
YEAR = 2023
MS_PER_HOUR = 3_600_000.0

FAILURE_MODELS = [
    ("Facebook", "Failure/Facebook", "#c0392b"),
    ("Netflix", "Failure/Netflix", "#d97706"),
    ("Prefab", "Failure/Prefab", "#0f766e"),
]

WORKLOAD_ORDER = [
    "Low",
    "CPU_Intensive",
    "Baseline",
    "Bursty",
    "GPU_Intensive",
    "High",
    "Extreme",
]

WUE_SPECS = [
    ("direct", "wue_direct", "Direct Cooling WUE (L / kWh)"),
    ("indirect", "wue_indirect", "Indirect Grid WUE (L / kWh)"),
    ("total", "wue_total", "Total Operational WUE (L / kWh)"),
]


def _safe_div(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    return np.where(den > 0.0, num / den, np.nan)


def _raw_roots() -> list[Path]:
    return [
        p
        for p in [
            ROOT_DIR / "output-generator-test",
            SCRIPT_DIR / "output-generator-test",
            ROOT_DIR.parent / "DC_Water_Consumption" / "output-generator-test",
            ]
        if p.is_dir()
    ]


def _locate_run(run_group: str, workload: str, ftype: str, scenario: int) -> Path | None:
    exp_name = f"dc-water-365d-{workload.lower()}-failure-{ftype.lower()}"
    for root in _raw_roots():
        for cand in [
            root / run_group / exp_name / "raw-output" / str(scenario) / "seed=0",
            root / ftype / exp_name / "raw-output" / str(scenario) / "seed=0",
            root / exp_name / "raw-output" / str(scenario) / "seed=0",
        ]:
            if cand.is_dir():
                return cand
    return None


def extract_daily_failure_counts(run_group: str, workload: str, ftype: str, scenario: int) -> pd.Series:
    """Return daily failure event/downtime counts indexed by 2023 dates."""
    full_dates = pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31", freq="D")
    zero_series = pd.Series(0.0, index=full_dates)

    run_dir = _locate_run(run_group, workload, ftype, scenario)
    if run_dir is None:
        return zero_series

    sim_file = run_dir / "meta" / "simulation.parquet"
    start_utc = (
        pd.to_datetime(int(pd.read_parquet(sim_file)["start_time"].iloc[0]), unit="ms", utc=True)
        if sim_file.is_file()
        else pd.Timestamp(f"{YEAR}-01-01 00:00:00", tz="UTC")
    )
    end_utc = pd.Timestamp(year=YEAR + 1, month=1, day=1, tz="UTC")

    host_file = run_dir / "host.parquet"
    if host_file.is_file():
        host = pd.read_parquet(host_file)
        if not host.empty and "timestamp" in host.columns:
            host = host.sort_values(
                ["host_id", "timestamp"] if "host_id" in host.columns else ["timestamp"],
                kind="stable",
            )
            ts_ms = pd.to_numeric(host["timestamp"], errors="coerce").fillna(0.0)
            ev_utc = start_utc + pd.to_timedelta(ts_ms, unit="ms")
            mask = (ev_utc >= start_utc) & (ev_utc < end_utc)
            host = host.loc[mask].copy()
            host["d"] = pd.to_datetime(ev_utc[mask].dt.date)

            for col in ("tasks_terminated", "tasks_error", "tasks_invalid"):
                if col in host.columns:
                    raw = pd.to_numeric(host[col], errors="coerce").fillna(0.0)
                    inc = (
                        raw.groupby(host["host_id"]).diff().fillna(raw).clip(lower=0.0)
                        if "host_id" in host.columns
                        else raw.clip(lower=0.0)
                    )
                    s = inc.groupby(host["d"]).sum()
                    if s.sum() > 0:
                        return full_dates.to_series().map(s).fillna(0.0)

            if "downtime" in host.columns:
                dt_raw = pd.to_numeric(host["downtime"], errors="coerce").fillna(0.0)
                dt_ms = (
                    dt_raw.groupby(host["host_id"]).diff().fillna(dt_raw).clip(lower=0.0)
                    if "host_id" in host.columns
                    else dt_raw.clip(lower=0.0)
                )
                s_dt = (dt_ms / MS_PER_HOUR).groupby(host["d"]).sum()
                return full_dates.to_series().map(s_dt).fillna(0.0)

    return zero_series


def load_country_daily_wue(run_group: str, workload: str, scenario: int) -> pd.DataFrame | None:
    slug = workload.lower()
    d_dir = RESULTS_ROOT / run_group / "DailyCSV" / workload
    if not d_dir.is_dir():
        return None
    files = sorted(d_dir.glob(f"daily_water_scenario_{scenario}_{slug}_*.csv"))
    if not files:
        return None

    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    date_col = "date_utc" if "date_utc" in df.columns else "timestamp_utc"
    df["date_utc"] = pd.to_datetime(df[date_col], utc=True, errors="raise").dt.normalize()
    df["month_number"] = df["date_utc"].dt.month

    supp_e = df["supported_energy_kwh"].to_numpy(dtype=float)
    tot_e = df["E_IT_kwh"].to_numpy(dtype=float)

    df["wue_direct"] = _safe_div(df["direct_water_supported_hours_l"].to_numpy(dtype=float), supp_e)
    df["wue_indirect"] = _safe_div(df["indirect_water_full_day_l"].to_numpy(dtype=float), tot_e)
    df["wue_total"] = _safe_div(df["total_water_supported_hours_l"].to_numpy(dtype=float), supp_e)
    df["wue_l_per_kwh"] = df["wue_total"]
    return df


def _monthly_country_table(cdf: pd.DataFrame) -> pd.DataFrame:
    m_c = cdf.groupby(["country", "month_number"], as_index=False).agg(
        E_IT_kwh=("E_IT_kwh", "sum"),
        supp_e=("supported_energy_kwh", "sum"),
        dir_w=("direct_water_supported_hours_l", lambda s: s.sum(min_count=1)),
        ind_w=("indirect_water_full_day_l", "sum"),
        tot_w=("total_water_supported_hours_l", lambda s: s.sum(min_count=1)),
    )
    supp_e = m_c["supp_e"].to_numpy(dtype=float)
    tot_e = m_c["E_IT_kwh"].to_numpy(dtype=float)
    m_c["wue_direct"] = _safe_div(m_c["dir_w"].to_numpy(dtype=float), supp_e)
    m_c["wue_indirect"] = _safe_div(m_c["ind_w"].to_numpy(dtype=float), tot_e)
    m_c["wue_total"] = _safe_div(m_c["tot_w"].to_numpy(dtype=float), supp_e)
    return m_c


def plot_failure_models_for_workload(workload: str, scenario: int) -> None:
    wl_root = OUT_ROOT / workload
    slug = workload.lower()

    daily_by_model: dict[str, pd.DataFrame] = {}
    daily_cnt_map: dict[str, pd.Series] = {}
    country_monthly_map: dict[str, pd.DataFrame] = {}

    for ftype, rg, _ in FAILURE_MODELS:
        cdf = load_country_daily_wue(rg, workload, scenario)
        daily_cnt_map[ftype] = extract_daily_failure_counts(rg, workload, ftype, scenario)
        if cdf is not None and not cdf.empty:
            daily_by_model[ftype] = cdf
            country_monthly_map[ftype] = _monthly_country_table(cdf)

    if not daily_by_model:
        return

    full_dates = pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31", freq="D")
    months = np.arange(1, 13)

    # 1. Daily & Monthly 2-panel plots in daily_charts/<tag>/ and monthly_charts/<tag>/
    for tag, col, y_lbl in WUE_SPECS:
        d_out = wl_root / "daily_charts" / tag
        m_out = wl_root / "monthly_charts" / tag
        d_out.mkdir(parents=True, exist_ok=True)
        m_out.mkdir(parents=True, exist_ok=True)

        fig, (ax_top, ax_bot) = plt.subplots(
            2, 1, figsize=(14.5, 8.2), sharex=True, gridspec_kw={"height_ratios": [2.6, 1.1]}
        )
        for ftype, _, clr in FAILURE_MODELS:
            if ftype in daily_by_model:
                s = daily_by_model[ftype].groupby("date_utc")[col].mean().reindex(full_dates)
                ax_top.plot(full_dates, s.to_numpy(dtype=float), linewidth=1.35, color=clr, label=ftype)

        ax_top.set_title(
            f"Daily Country-Avg {y_lbl} & Failures — {workload} (S{scenario})",
            fontsize=12.5,
            fontweight="bold",
        )
        ax_top.set_ylabel(y_lbl)
        ax_top.yaxis.set_major_formatter(ticker.FormatStrFormatter("%.4f"))
        ax_top.grid(True, alpha=0.3)
        ax_top.legend(title="Failure Model", loc="upper right", framealpha=0.95)

        bottom_d = np.zeros(len(full_dates), dtype=float)
        for ftype, _, clr in FAILURE_MODELS:
            vals = daily_cnt_map[ftype].reindex(full_dates, fill_value=0.0).to_numpy(dtype=float)
            ax_bot.bar(full_dates, vals, bottom=bottom_d, width=1.0, color=clr, alpha=0.85, label=ftype)
            bottom_d += vals

        ax_bot.set_ylabel("Stacked Failures / Day")
        ax_bot.set_xlabel("Date (2023 UTC)")
        ax_bot.set_xlim(full_dates[0], full_dates[-1])
        ax_bot.xaxis.set_major_locator(mdates.MonthLocator())
        ax_bot.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax_bot.grid(axis="y", alpha=0.3)
        ax_bot.legend(loc="upper right", ncol=3, fontsize=8.5, framealpha=0.95)
        fig.tight_layout()
        fig.savefig(d_out / f"failure_models_{tag}_daily_s{scenario}_{slug}.png", dpi=220, bbox_inches="tight")
        plt.close(fig)

        fig_m, (ax_mt, ax_mb) = plt.subplots(
            2, 1, figsize=(13.5, 7.8), sharex=True, gridspec_kw={"height_ratios": [2.6, 1.1]}
        )
        for ftype, _, clr in FAILURE_MODELS:
            if ftype in country_monthly_map:
                m_avg = country_monthly_map[ftype].groupby("month_number")[col].mean().reindex(months)
                ax_mt.plot(months, m_avg.to_numpy(dtype=float), marker="o", linewidth=2.0, color=clr, label=ftype)

        ax_mt.set_title(
            f"Monthly Country-Avg {y_lbl} & Failures — {workload} (S{scenario})",
            fontsize=12.5,
            fontweight="bold",
        )
        ax_mt.set_ylabel(y_lbl)
        ax_mt.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.2f}"))
        ax_mt.grid(True, alpha=0.3)
        ax_mt.legend(title="Failure Model", loc="upper right", framealpha=0.95)

        bottom_m = np.zeros(len(months), dtype=float)
        for ftype, _, clr in FAILURE_MODELS:
            cnt_d = daily_cnt_map[ftype]
            m_cnt = cnt_d.groupby(cnt_d.index.month).sum().reindex(months, fill_value=0.0).to_numpy(dtype=float)
            ax_mb.bar(months, m_cnt, bottom=bottom_m, width=0.58, color=clr, alpha=0.88, label=ftype)
            bottom_m += m_cnt

        ax_mb.set_ylabel("Stacked Failures / Month")
        ax_mb.set_xlabel("Month (2023 UTC)")
        ax_mb.set_xticks(months)
        ax_mb.set_xticklabels(calendar.month_abbr[1:])
        ax_mb.grid(axis="y", alpha=0.3)
        ax_mb.legend(loc="upper right", ncol=3, fontsize=8.5, framealpha=0.95)
        fig_m.tight_layout()
        fig_m.savefig(m_out / f"failure_models_{tag}_monthly_s{scenario}_{slug}.png", dpi=220, bbox_inches="tight")
        plt.close(fig_m)

    # 2. Per-country monthly plots in monthly_charts/<tag>/
    nf_df = load_country_daily_wue("No_Failure", workload, scenario)
    nf_monthly = _monthly_country_table(nf_df) if (nf_df is not None and not nf_df.empty) else None
    cmap = plt.get_cmap("tab10")

    for ftype, _, _ in FAILURE_MODELS:
        if ftype not in country_monthly_map:
            continue
        for tag, col, y_lbl in WUE_SPECS:
            m_out = wl_root / "monthly_charts" / tag
            m_out.mkdir(parents=True, exist_ok=True)

            f_m = country_monthly_map[ftype].copy()
            if nf_monthly is not None:
                f_m = f_m.merge(
                    nf_monthly[["country", "month_number", col]].rename(columns={col: "nf_val"}),
                    on=["country", "month_number"],
                    how="left",
                )

            countries = sorted(f_m["country"].dropna().unique())
            fig_c, ax_c = plt.subplots(figsize=(13.5, 6.2))
            for c_idx, country in enumerate(countries):
                sub = f_m[f_m["country"] == country].set_index("month_number").reindex(months)
                c_clr = cmap(c_idx % 10)
                ax_c.plot(
                    months,
                    sub[col].to_numpy(dtype=float),
                    marker="o",
                    linewidth=2.0,
                    color=c_clr,
                    label=f"{country} ({ftype})",
                )
                if "nf_val" in sub.columns and sub["nf_val"].notna().any():
                    ax_c.plot(
                        months,
                        sub["nf_val"].to_numpy(dtype=float),
                        linestyle="--",
                        linewidth=1.1,
                        alpha=0.75,
                        color=c_clr,
                        label=f"{country} (No Failure)",
                    )

            ax_c.set_title(
                f"Monthly {y_lbl} by Country — {ftype} vs. No Failure ({workload}, S{scenario})",
                fontsize=12.5,
                fontweight="bold",
            )
            ax_c.set_xlabel("Month (2023 UTC)")
            ax_c.set_ylabel(y_lbl)
            ax_c.set_xlim(1, 12)
            ax_c.set_xticks(months)
            ax_c.set_xticklabels(calendar.month_abbr[1:])
            ax_c.yaxis.set_major_formatter(ticker.StrMethodFormatter("{x:,.2f}"))
            ax_c.grid(True, alpha=0.3)
            ax_c.legend(bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=8)
            fig_c.tight_layout()
            fig_c.savefig(
                m_out / f"monthly_per_country_{tag}_{ftype.lower()}_s{scenario}_{slug}.png",
                dpi=220,
                bbox_inches="tight",
                )
            plt.close(fig_c)


def main() -> None:
    workloads = sorted({
        p.name
        for rg in ("Failure/Facebook", "Failure/Netflix", "Failure/Prefab")
        for p in (RESULTS_ROOT / rg / "DailyCSV").glob("*")
        if p.is_dir() and not p.name.startswith(".")
    })
    ordered = [w for w in WORKLOAD_ORDER if w in workloads] + [
        w for w in workloads if w not in WORKLOAD_ORDER
    ]
    for wl in ordered:
        for scen in SCENARIOS:
            plot_failure_models_for_workload(wl, scen)


if __name__ == "__main__":
    main()
