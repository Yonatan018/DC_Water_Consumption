"""
Monthly & Daily Water Consumption, WUE, and Failure Model Visualizations
------------------------------------------------------------------------
Reads hourly/daily water CSV outputs from water_pipeline.py and failure
timelines from OpenDC outputs (with fallbacks to failure_traces/ and
No_Failure energy deltas), then generates:
  1. Four static PNG plots (indirect, direct, total, wue) inside both:
       - results/<RUN_GROUP>/monthly_charts/<WORKLOAD_NAME>/
       - results/<RUN_GROUP>/daily_charts/<WORKLOAD_NAME>/
     For Failure/* runs, each plot includes shaded failure windows and a
     synchronized lower subplot showing simulated cluster outages.
  2. A standalone failure-model comparison figure at:
       - results/Failure/failure_models_comparison_scenario_<scenario>.png
"""

import calendar
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.ticker as ticker

from experiment_config import (
    WORKLOAD_NAME,
    SCENARIOS,
    RUN_GROUP,
)

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
RESULTS_ROOT = SCRIPT_DIR / "results"
YEAR = 2023
MS_PER_HOUR = 3_600_000.0
NUM_HOSTS = 4


def _find_raw_output_roots() -> list[Path]:
    candidates = [
        ROOT_DIR / "output-generator-test",
        ROOT_DIR.parent / "DC_Water_Consumption" / "output-generator-test",
    ]
    return [p for p in candidates if p.is_dir()]


def _find_failure_traces_dir() -> Path | None:
    candidates = [
        ROOT_DIR / "failure_traces",
        ROOT_DIR.parent / "DC_Water_Consumption" / "failure_traces",
    ]
    return next((p for p in candidates if p.is_dir()), None)


def load_daily_data(daily_dir: Path, workload_slug: str, scenario: int) -> pd.DataFrame:
    pattern = f"daily_water_scenario_{scenario}_{workload_slug}_*.csv"
    daily_files = sorted(daily_dir.glob(pattern))

    if not daily_files:
        raise FileNotFoundError(
            f"No daily CSV files found for scenario {scenario} in {daily_dir}"
        )

    daily = pd.concat(
        [pd.read_csv(file) for file in daily_files],
        ignore_index=True,
    )

    required_columns = {
        "date_utc",
        "country",
        "city",
        "interval_count",
        "direct_wue_valid_hours",
        "direct_water_supported_hours_l",
        "indirect_water_full_day_l",
        "total_water_supported_hours_l",
    }
    missing = required_columns.difference(daily.columns)
    if missing:
        raise ValueError(f"Missing required daily CSV columns: {sorted(missing)}")

    daily["date_utc"] = pd.to_datetime(daily["date_utc"], errors="raise")
    daily = daily.sort_values(["country", "date_utc"]).reset_index(drop=True)
    daily["month_number"] = daily["date_utc"].dt.month
    return daily


def load_wue_series(hourly_dir: Path, workload_slug: str, scenario: int) -> pd.DataFrame | None:
    """Load hourly Fixed Approach WUE (L/kWh) and aggregate to daily mean WUE per country."""
    if not hourly_dir.is_dir():
        return None

    pattern = f"hourly_water_scenario_{scenario}_{workload_slug}_*.csv"
    hourly_files = sorted(hourly_dir.glob(pattern))
    if not hourly_files:
        return None

    frames = []
    for file in hourly_files:
        df = pd.read_csv(
            file,
            usecols=["date_utc", "country", "city", "fixed_approach_wue_l_per_kwh"],
        )
        frames.append(df)

    hourly = pd.concat(frames, ignore_index=True)
    hourly["date_utc"] = pd.to_datetime(hourly["date_utc"], errors="raise")
    hourly["fixed_approach_wue_l_per_kwh"] = pd.to_numeric(
        hourly["fixed_approach_wue_l_per_kwh"], errors="coerce"
    )

    daily_wue = (
        hourly.groupby(["country", "city", "date_utc"], as_index=False)
        .agg(mean_wue_l_per_kwh=("fixed_approach_wue_l_per_kwh", "mean"))
        .sort_values(["country", "date_utc"])
        .reset_index(drop=True)
    )
    daily_wue["month_number"] = daily_wue["date_utc"].dt.month
    return daily_wue


def create_monthly_data(daily: pd.DataFrame) -> pd.DataFrame:
    monthly = (
        daily.groupby(["country", "city", "month_number"], as_index=False)
        .agg(
            interval_count=("interval_count", "sum"),
            direct_wue_valid_hours=("direct_wue_valid_hours", "sum"),
            direct_water_supported_hours_l=(
                "direct_water_supported_hours_l",
                lambda x: x.sum(min_count=1),
            ),
            indirect_water_full_month_l=("indirect_water_full_day_l", "sum"),
            total_water_supported_hours_l=(
                "total_water_supported_hours_l",
                lambda x: x.sum(min_count=1),
            ),
        )
    )
    monthly["direct_wue_coverage_pct"] = (
        monthly["direct_wue_valid_hours"] / monthly["interval_count"] * 100
    )
    return monthly


def _locate_opendc_run_dir(run_group: str, exp_name: str, scenario: int) -> Path | None:
    for root in _find_raw_output_roots():
        for rel in (
            Path(run_group) / exp_name / "raw-output" / str(scenario) / "seed=0",
            Path(exp_name) / "raw-output" / str(scenario) / "seed=0",
        ):
            candidate = root / rel
            if candidate.is_dir():
                return candidate
    return None


def _extract_from_opendc_parquet(base_dir: Path, daily_fail: pd.DataFrame) -> pd.DataFrame:
    sim_file = base_dir / "meta" / "simulation.parquet"
    if sim_file.is_file():
        sim_meta = pd.read_parquet(sim_file)
        start_time_utc = pd.to_datetime(int(sim_meta["start_time"].iloc[0]), unit="ms", utc=True)
    else:
        start_time_utc = pd.Timestamp(f"{YEAR}-01-01 00:00:00", tz="UTC")

    year_end_utc = pd.Timestamp(year=YEAR + 1, month=1, day=1, tz="UTC")

    # 1. Extract host downtime from host.parquet (supports both downtime and uptime columns)
    host_file = base_dir / "host.parquet"
    if host_file.is_file():
        host = pd.read_parquet(host_file)
        if {"timestamp", "host_id"}.issubset(host.columns) and not host.empty:
            host = (
                host.sort_values(["host_id", "timestamp"], kind="stable")
                .drop_duplicates(subset=["host_id", "timestamp"], keep="last")
            )
            ts_per_host = pd.to_numeric(host["timestamp"])
            prev_per_host = ts_per_host.groupby(host["host_id"]).shift(1).fillna(0.0)
            dur_ms = (ts_per_host - prev_per_host).clip(lower=0.0)

            if "downtime" in host.columns:
                dt_raw = pd.to_numeric(host["downtime"], errors="coerce").fillna(0.0)
                dt_diffs = dt_raw.groupby(host["host_id"]).diff()
                is_cum = (dt_diffs.dropna() >= -1e-6).all() and (dt_raw.max() > dur_ms.max())
                host["interval_downtime_ms"] = (
                    dt_diffs.fillna(dt_raw).clip(lower=0.0) if is_cum else dt_raw.clip(lower=0.0)
                )
            elif "uptime" in host.columns:
                up_raw = pd.to_numeric(host["uptime"], errors="coerce").fillna(0.0)
                up_diffs = up_raw.groupby(host["host_id"]).diff()
                is_cum = (up_diffs.dropna() >= -1e-6).all() and (up_raw.max() > dur_ms.max())
                interval_up = up_diffs.fillna(up_raw).clip(lower=0.0) if is_cum else up_raw.clip(lower=0.0)
                host["interval_downtime_ms"] = (dur_ms - interval_up).clip(lower=0.0)
            else:
                host["interval_downtime_ms"] = 0.0

            agg_host = (
                host.groupby("timestamp", as_index=False)["interval_downtime_ms"]
                .sum()
                .sort_values("timestamp")
            )
            ts_ms = pd.to_numeric(agg_host["timestamp"])
            prev_ms = ts_ms.shift(1).fillna(0)
            agg_host["interval_start_utc"] = start_time_utc + pd.to_timedelta(prev_ms, unit="ms")
            agg_host["interval_end_utc"] = start_time_utc + pd.to_timedelta(ts_ms, unit="ms")
            agg_host = agg_host[agg_host["interval_end_utc"] <= year_end_utc].copy()
            agg_host["date_utc"] = pd.to_datetime(agg_host["interval_start_utc"].dt.date)

            by_day = agg_host.groupby("date_utc", as_index=False)["interval_downtime_ms"].sum()
            by_day["outage_host_hours"] = by_day["interval_downtime_ms"] / MS_PER_HOUR
            daily_fail = daily_fail.drop(columns=["outage_host_hours"]).merge(
                by_day[["date_utc", "outage_host_hours"]], on="date_utc", how="left"
            )
            daily_fail["outage_host_hours"] = daily_fail["outage_host_hours"].fillna(0.0)

    # 2. Extract BOTH hosts_down and tasks_terminated from service.parquet
    service_file = base_dir / "service.parquet"
    if service_file.is_file():
        service = pd.read_parquet(service_file)
        if "timestamp" in service.columns and not service.empty:
            service = service.sort_values("timestamp").drop_duplicates("timestamp", keep="last")
            ts_ms = pd.to_numeric(service["timestamp"])
            prev_ms = ts_ms.shift(1).fillna(0)
            service["interval_start_utc"] = start_time_utc + pd.to_timedelta(prev_ms, unit="ms")
            service["interval_end_utc"] = start_time_utc + pd.to_timedelta(ts_ms, unit="ms")
            service = service[service["interval_end_utc"] <= year_end_utc].copy()
            service["date_utc"] = pd.to_datetime(service["interval_start_utc"].dt.date)

            if "hosts_down" in service.columns:
                hd = pd.to_numeric(service["hosts_down"], errors="coerce").fillna(0.0)
                dur_h = ((ts_ms - prev_ms) / MS_PER_HOUR).clip(lower=0.0)
                service["svc_outage_hh"] = hd * dur_h
                by_day_hd = service.groupby("date_utc", as_index=False)["svc_outage_hh"].sum()
                daily_fail = daily_fail.merge(by_day_hd, on="date_utc", how="left")
                if daily_fail["outage_host_hours"].sum() == 0:
                    daily_fail["outage_host_hours"] = daily_fail["svc_outage_hh"].fillna(0.0)
                daily_fail["failed_events"] += daily_fail["svc_outage_hh"].fillna(0.0)
                daily_fail = daily_fail.drop(columns=["svc_outage_hh"])

            if "tasks_terminated" in service.columns:
                term = pd.to_numeric(service["tasks_terminated"], errors="coerce").fillna(0.0)
                service["new_terminated"] = term.diff().fillna(term).clip(lower=0.0)
                by_day_term = service.groupby("date_utc", as_index=False)["new_terminated"].sum()
                daily_fail = daily_fail.merge(by_day_term, on="date_utc", how="left")
                daily_fail["failed_events"] += daily_fail["new_terminated"].fillna(0.0)
                daily_fail = daily_fail.drop(columns=["new_terminated"])

    return daily_fail


def _extract_from_failure_trace(label: str, daily_fail: pd.DataFrame) -> pd.DataFrame:
    """Fallback: reconstruct 2023 outage host-hours from failure_traces/<label>_failures.parquet."""
    traces_dir = _find_failure_traces_dir()
    if traces_dir is None:
        return daily_fail

    trace_file = traces_dir / f"{label}_failures.parquet"
    if not trace_file.is_file():
        return daily_fail

    df_t = pd.read_parquet(trace_file)
    if df_t.empty:
        return daily_fail

    year_start = pd.Timestamp(f"{YEAR}-01-01 00:00:00", tz="UTC")
    year_end = pd.Timestamp(f"{YEAR + 1}-01-01 00:00:00", tz="UTC")
    year_ms = (year_end - year_start).total_seconds() * 1000.0

    if {"failure_interval", "failure_duration"}.issubset(df_t.columns):
        intervals = pd.to_numeric(df_t["failure_interval"], errors="coerce").fillna(0.0).to_numpy()
        durations = pd.to_numeric(df_t["failure_duration"], errors="coerce").fillna(0.0).to_numpy()
        intensities = (
            pd.to_numeric(df_t["failure_intensity"], errors="coerce").fillna(0.25).to_numpy()
            if "failure_intensity" in df_t.columns
            else np.full(len(df_t), 0.25)
        )
        starts_ms = np.cumsum(intervals)
        ends_ms = starts_ms + durations
    elif {"timestamp", "duration"}.issubset(df_t.columns):
        starts_ms = pd.to_numeric(df_t["timestamp"], errors="coerce").fillna(0.0).to_numpy()
        durations = pd.to_numeric(df_t["duration"], errors="coerce").fillna(0.0).to_numpy()
        intensities = (
            pd.to_numeric(df_t["intensity"], errors="coerce").fillna(0.25).to_numpy()
            if "intensity" in df_t.columns
            else np.full(len(df_t), 0.25)
        )
        ends_ms = starts_ms + durations
    else:
        return daily_fail

    day_offsets_ms = np.arange(len(daily_fail), dtype=float) * 24.0 * MS_PER_HOUR
    outage_hh = np.zeros(len(daily_fail), dtype=float)
    events = np.zeros(len(daily_fail), dtype=float)

    for s_ms, e_ms, inten in zip(starts_ms, ends_ms, intensities):
        if s_ms >= year_ms or e_ms <= 0:
            continue
        s_clamped = max(0.0, float(s_ms))
        e_clamped = min(year_ms, float(e_ms))
        d_start = int(s_clamped // (24.0 * MS_PER_HOUR))
        d_end = min(len(daily_fail) - 1, int(max(s_clamped, e_clamped - 1.0) // (24.0 * MS_PER_HOUR)))
        for d in range(d_start, d_end + 1):
            win_s = day_offsets_ms[d]
            win_e = win_s + 24.0 * MS_PER_HOUR
            overlap_ms = max(0.0, min(e_clamped, win_e) - max(s_clamped, win_s))
            if overlap_ms > 0:
                outage_hh[d] += (overlap_ms / MS_PER_HOUR) * float(inten) * NUM_HOSTS
                events[d] += 1.0

    daily_fail["outage_host_hours"] = outage_hh
    daily_fail["failed_events"] = events
    return daily_fail


def _extract_from_energy_delta(
    workload_name: str,
    scenario: int,
    daily_water: pd.DataFrame | None,
    daily_fail: pd.DataFrame,
) -> pd.DataFrame:
    """Fallback: detect outage/recovery days via daily IT energy divergence vs. No_Failure."""
    if daily_water is None or "E_IT_kwh" not in daily_water.columns:
        return daily_fail

    nf_file = (
        RESULTS_ROOT
        / "No_Failure"
        / "DailyCSV"
        / workload_name
        / f"daily_water_scenario_{scenario}_{workload_name.lower()}_frankfurt.csv"
    )
    if not nf_file.is_file():
        return daily_fail

    nf = pd.read_csv(nf_file, usecols=["date_utc", "E_IT_kwh"]).rename(
        columns={"E_IT_kwh": "E_IT_nf"}
    )
    nf["date_utc"] = pd.to_datetime(nf["date_utc"])

    first_city = daily_water["city"].iloc[0]
    f_sub = (
        daily_water[daily_water["city"] == first_city][["date_utc", "E_IT_kwh"]]
        .copy()
        .sort_values("date_utc")
    )
    comp = daily_fail[["date_utc"]].merge(f_sub, on="date_utc", how="left").merge(
        nf, on="date_utc", how="left"
    )
    delta_kwh = (comp["E_IT_kwh"] - comp["E_IT_nf"]).abs().fillna(0.0)
    active = delta_kwh > 1e-2
    daily_fail["failed_events"] = np.where(active, delta_kwh, 0.0)
    return daily_fail


def load_failure_timeline(
    run_group: str,
    workload_name: str,
    scenario: int,
    daily_water: pd.DataFrame | None = None,
) -> pd.DataFrame | None:
    """Extract daily simulated outage metrics with multi-source fallbacks."""
    if not run_group.startswith("Failure/"):
        return None

    label = run_group.split("/", 1)[1].lower()
    exp_name = f"dc-water-365d-{workload_name.lower()}-failure-{label}"

    full_dates = pd.date_range(f"{YEAR}-01-01", f"{YEAR}-12-31", freq="D")
    daily_fail = pd.DataFrame({
        "date_utc": full_dates,
        "outage_host_hours": 0.0,
        "failed_events": 0.0,
    })

    # Tier 1: Direct OpenDC Parquet outputs
    base_dir = _locate_opendc_run_dir(run_group, exp_name, scenario)
    if base_dir is not None:
        daily_fail = _extract_from_opendc_parquet(base_dir, daily_fail)

    # Tier 2: Raw failure_traces/<label>_failures.parquet
    if daily_fail["outage_host_hours"].sum() == 0 and daily_fail["failed_events"].sum() == 0:
        daily_fail = _extract_from_failure_trace(label, daily_fail)

    # Tier 3: Daily IT energy divergence relative to No_Failure
    if daily_fail["outage_host_hours"].sum() == 0 and daily_fail["failed_events"].sum() == 0:
        daily_fail = _extract_from_energy_delta(workload_name, scenario, daily_water, daily_fail)

    daily_fail["failure_active"] = (
        (daily_fail["outage_host_hours"] > 0) | (daily_fail["failed_events"] > 0)
    )
    return daily_fail


def _format_failure_subplot(
    ax_main: plt.Axes,
    ax_fail: plt.Axes,
    daily_fail: pd.DataFrame,
    is_monthly: bool,
) -> None:
    use_downtime = daily_fail["outage_host_hours"].sum() > 0

    if is_monthly:
        months = np.arange(1, 13)
        df_m = daily_fail.copy()
        df_m["month_number"] = df_m["date_utc"].dt.month
        m_fail = (
            df_m.groupby("month_number", as_index=False)
            .agg(
                outage_host_hours=("outage_host_hours", "sum"),
                failed_events=("failed_events", "sum"),
                failure_days=("failure_active", "sum"),
            )
            .set_index("month_number")
            .reindex(months, fill_value=0.0)
        )
        metric_vals = m_fail["outage_host_hours"] if use_downtime else m_fail["failed_events"]
        fail_ylabel = "Outage\n(host-hrs)" if use_downtime else "Failure / ΔE\nactivity"

        for m in months:
            if metric_vals.loc[m] > 0 or m_fail.loc[m, "failure_days"] > 0:
                ax_main.axvspan(m - 0.35, m + 0.35, color="#d62728", alpha=0.10, zorder=0)

        ax_fail.bar(months, metric_vals.to_numpy(dtype=float), width=0.55, color="#d62728", alpha=0.85)
        ax_fail.set_ylabel(fail_ylabel, fontsize=9)
        ax_fail.set_xlabel("Month (2023)")
        ax_fail.set_xticks(months)
        ax_fail.set_xticklabels(calendar.month_abbr[1:])
        ax_fail.set_xlim(0.5, 12.5)
        ax_fail.grid(axis="y", alpha=0.3)

        summary_txt = (
            f"Total Outage: {m_fail['outage_host_hours'].sum():.1f} host-hrs | "
            if use_downtime
            else ""
        )
        ax_fail.set_title(
            f"Simulated Failure Activity ({summary_txt}Active Days: {int(m_fail['failure_days'].sum())})",
            fontsize=9.5,
            color="#8c1d1d",
        )
    else:
        active_days = daily_fail.loc[daily_fail["failure_active"], "date_utc"]
        for d in active_days:
            ax_main.axvspan(
                d - pd.Timedelta(hours=12),
                d + pd.Timedelta(hours=12),
                color="#d62728",
                alpha=0.14,
                linewidth=0,
                zorder=0,
            )

        metric_vals = daily_fail["outage_host_hours"] if use_downtime else daily_fail["failed_events"]
        fail_ylabel = "Outage\n(host-hrs)" if use_downtime else "Failure / ΔE\nactivity"

        ax_fail.bar(daily_fail["date_utc"], metric_vals, width=1.2, color="#d62728", alpha=0.85)
        ax_fail.set_ylabel(fail_ylabel, fontsize=9)
        ax_fail.set_xlabel("Date (2023 UTC)")
        ax_fail.xaxis.set_major_locator(mdates.MonthLocator())
        ax_fail.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax_fail.grid(True, alpha=0.3)

        summary_txt = (
            f"Total Outage: {daily_fail['outage_host_hours'].sum():.1f} host-hrs across "
            if use_downtime
            else "Detected across "
        )
        ax_fail.set_title(
            f"Simulated Failure Timeline (Red shading = outage day | {summary_txt}{len(active_days)} days)",
            fontsize=9.5,
            color="#8c1d1d",
        )


def save_monthly_plot(
    monthly: pd.DataFrame,
    value_col: str,
    title: str,
    y_label: str,
    output_file: Path,
    daily_fail: pd.DataFrame | None = None,
    float_axis: bool = False,
) -> None:
    has_failures = daily_fail is not None and daily_fail["failure_active"].any()

    if has_failures:
        fig, (ax, ax_fail) = plt.subplots(
            nrows=2,
            ncols=1,
            figsize=(13, 7.5),
            sharex=True,
            gridspec_kw={"height_ratios": [3.5, 1.0]},
        )
    else:
        fig, ax = plt.subplots(figsize=(13, 6))
        ax_fail = None

    months = np.arange(1, 13)
    countries = sorted(monthly["country"].unique())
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
            color=cmap(idx),
            label=country,
        )

    ax.set_ylim(0, max_y)
    ax.set_ylabel(y_label)
    ax.set_title(title, fontsize=12, fontweight="bold")
    fmt = "{x:,.2f}" if float_axis else "{x:,.0f}"
    ax.yaxis.set_major_formatter(ticker.StrMethodFormatter(fmt))
    ax.grid(axis="y", alpha=0.3)

    if has_failures and ax_fail is not None:
        _format_failure_subplot(ax, ax_fail, daily_fail, is_monthly=True)
    else:
        ax.set_xlim(1, 12)
        ax.set_xticks(months)
        ax.set_xticklabels(calendar.month_abbr[1:])
        ax.set_xlabel("Month (2023)")

    ax.legend(title="Country", bbox_to_anchor=(1.02, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(output_file, dpi=200, bbox_inches="tight")
    plt.close(fig)


def save_daily_plot(
    daily: pd.DataFrame,
    value_col: str,
    title: str,
    y_label: str,
    output_file: Path,
    daily_fail: pd.DataFrame | None = None,
    float_axis: bool = False,
) -> None:
    has_failures = daily_fail is not None and daily_fail["failure_active"].any()

    if has_failures:
        fig, (ax, ax_fail) = plt.subplots(
            nrows=2,
            ncols=1,
            figsize=(14, 7.5),
            sharex=True,
            gridspec_kw={"height_ratios": [3.5, 1.0]},
        )
    else:
        fig, ax = plt.subplots(figsize=(14, 6))
        ax_fail = None

    countries = sorted(daily["country"].unique())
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
            color=cmap(idx),
            label=country,
        )

    ax.set_ylim(0, max_y)
    ax.set_ylabel(y_label)
    ax.set_title(title, fontsize=12, fontweight="bold")
    fmt = "{x:,.2f}" if float_axis else "{x:,.0f}"
    ax.yaxis.set_major_formatter(ticker.StrMethodFormatter(fmt))
    ax.grid(True, alpha=0.3)

    if has_failures and ax_fail is not None:
        _format_failure_subplot(ax, ax_fail, daily_fail, is_monthly=False)
    else:
        ax.xaxis.set_major_locator(mdates.MonthLocator())
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
        ax.set_xlabel("Date (2023 UTC)")

    ax.legend(title="Country", bbox_to_anchor=(1.02, 1), loc="upper left")
    fig.tight_layout()
    fig.savefig(output_file, dpi=200, bbox_inches="tight")
    plt.close(fig)


def generate_standalone_failure_comparison(scenario: int = 0) -> None:
    """Create a standalone comparison plot of the three failure models over 2023."""
    failure_root = RESULTS_ROOT / "Failure"
    if not failure_root.is_dir():
        return

    models = [
        ("Failure/Prefab", "Baseline", "Prefab (G5k06Exp)"),
        ("Failure/Netflix", "Baseline", "Netflix Trace"),
        ("Failure/Facebook", "Baseline", "Facebook Trace"),
    ]

    timelines = []
    for rg, wl, label in models:
        daily_csv_dir = RESULTS_ROOT / rg / "DailyCSV" / wl
        daily_w = load_daily_data(daily_csv_dir, wl.lower(), scenario) if daily_csv_dir.is_dir() else None
        df_f = load_failure_timeline(rg, wl, scenario, daily_water=daily_w)
        if df_f is not None and df_f["failure_active"].any():
            timelines.append((label, df_f))

    if not timelines:
        return

    fig, axes = plt.subplots(
        nrows=len(timelines),
        ncols=1,
        figsize=(14, 3.2 * len(timelines)),
        sharex=True,
    )
    if len(timelines) == 1:
        axes = [axes]

    colors = ["#1f77b4", "#ff7f0e", "#d62728"]
    for ax, (label, df_f), color in zip(axes, timelines, colors):
        use_downtime = df_f["outage_host_hours"].sum() > 0
        vals = df_f["outage_host_hours"] if use_downtime else df_f["failed_events"]
        ylabel = "Outage (host-hrs/day)" if use_downtime else "Energy Δ (kWh/day)"
        metric_note = (
            f"Total Outage: {df_f['outage_host_hours'].sum():.1f} host-hrs | "
            if use_downtime
            else ""
        )

        ax.bar(df_f["date_utc"], vals, width=1.4, color=color, alpha=0.85)
        ax.set_ylabel(ylabel)
        ax.set_title(
            f"{label} — {metric_note}Active Outage Days: {int(df_f['failure_active'].sum())}",
            fontsize=11,
            fontweight="bold",
        )
        ax.grid(True, alpha=0.3)

    axes[-1].set_xlabel("Date (2023 UTC)")
    axes[-1].xaxis.set_major_locator(mdates.MonthLocator())
    axes[-1].xaxis.set_major_formatter(mdates.DateFormatter("%b"))

    fig.suptitle(
        "Comparison of OpenDC Simulated Failure Models (2023 Baseline Workload)",
        fontsize=13,
        fontweight="bold",
    )
    fig.tight_layout()
    out_path = failure_root / f"failure_models_comparison_scenario_{scenario}.png"
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print(f"Standalone failure model comparison saved: {out_path}")


def generate_for_workload(run_group: str, workload_name: str, scenario: int) -> None:
    workload_slug = workload_name.lower()
    group_dir = RESULTS_ROOT / run_group

    daily_csv_dir = group_dir / "DailyCSV" / workload_name
    hourly_csv_dir = group_dir / "HourlyCSV" / workload_name
    monthly_csv_dir = group_dir / "MonthlyCSV" / workload_name
    monthly_charts_dir = group_dir / "monthly_charts_static" / workload_name
    daily_charts_dir = group_dir / "daily_charts_static" / workload_name

    for folder in (monthly_csv_dir, monthly_charts_dir, daily_charts_dir):
        folder.mkdir(parents=True, exist_ok=True)

    daily = load_daily_data(daily_csv_dir, workload_slug, scenario)
    monthly = create_monthly_data(daily)
    daily_fail = load_failure_timeline(run_group, workload_name, scenario, daily_water=daily)

    monthly_file = (
        monthly_csv_dir
        / f"monthly_water_summary_scenario_{scenario}_{workload_slug}.csv"
    )
    monthly.to_csv(monthly_file, index=False)

    monthly_specs = [
        (
            "indirect_water_full_month_l",
            f"Monthly Indirect Water — {workload_name} ({run_group}, Scenario {scenario})",
            "Indirect water (Litres/month)",
            f"indirect_monthly_scenario_{scenario}_{workload_slug}.png",
        ),
        (
            "direct_water_supported_hours_l",
            f"Monthly Direct Water (Supported Hours) — {workload_name} ({run_group}, Scenario {scenario})",
            "Direct water (Litres/month; supported hours)",
            f"direct_monthly_scenario_{scenario}_{workload_slug}.png",
        ),
        (
            "total_water_supported_hours_l",
            f"Monthly Total Water (Supported Hours) — {workload_name} ({run_group}, Scenario {scenario})",
            "Total water (Litres/month; supported hours)",
            f"total_monthly_scenario_{scenario}_{workload_slug}.png",
        ),
    ]

    for col, title, y_label, fname in monthly_specs:
        save_monthly_plot(
            monthly,
            col,
            title,
            y_label,
            monthly_charts_dir / fname,
            daily_fail=daily_fail,
        )

    daily_specs = [
        (
            "indirect_water_full_day_l",
            f"Daily Indirect Water — {workload_name} ({run_group}, Scenario {scenario})",
            "Indirect water (Litres/day)",
            f"indirect_daily_scenario_{scenario}_{workload_slug}.png",
        ),
        (
            "direct_water_supported_hours_l",
            f"Daily Direct Water (Supported Hours) — {workload_name} ({run_group}, Scenario {scenario})",
            "Direct water (Litres/day; supported hours)",
            f"direct_daily_scenario_{scenario}_{workload_slug}.png",
        ),
        (
            "total_water_supported_hours_l",
            f"Daily Total Water (Supported Hours) — {workload_name} ({run_group}, Scenario {scenario})",
            "Total water (Litres/day; supported hours)",
            f"total_daily_scenario_{scenario}_{workload_slug}.png",
        ),
    ]

    for col, title, y_label, fname in daily_specs:
        save_daily_plot(
            daily,
            col,
            title,
            y_label,
            daily_charts_dir / fname,
            daily_fail=daily_fail,
        )

    # Also plot Fixed Approach WUE (L/kWh) alongside failure timeline if HourlyCSV exists
    daily_wue = load_wue_series(hourly_csv_dir, workload_slug, scenario)
    wue_count = 0
    if daily_wue is not None:
        monthly_wue = (
            daily_wue.groupby(["country", "city", "month_number"], as_index=False)
            .agg(mean_wue_l_per_kwh=("mean_wue_l_per_kwh", "mean"))
        )
        save_monthly_plot(
            monthly_wue,
            "mean_wue_l_per_kwh",
            f"Monthly Mean Direct WUE — {workload_name} ({run_group}, Scenario {scenario})",
            "Fixed Approach WUE (L/kWh)",
            monthly_charts_dir / f"wue_monthly_scenario_{scenario}_{workload_slug}.png",
            daily_fail=daily_fail,
            float_axis=True,
        )
        save_daily_plot(
            daily_wue,
            "mean_wue_l_per_kwh",
            f"Daily Mean Direct WUE — {workload_name} ({run_group}, Scenario {scenario})",
            "Fixed Approach WUE (L/kWh)",
            daily_charts_dir / f"wue_daily_scenario_{scenario}_{workload_slug}.png",
            daily_fail=daily_fail,
            float_axis=True,
        )
        wue_count = 1

    fail_tag = " + failure overlay" if (daily_fail is not None and daily_fail["failure_active"].any()) else ""
    print(f"[{run_group} / {workload_name}] Generated {3 + wue_count} monthly + {3 + wue_count} daily plots{fail_tag}.")


def main() -> None:
    if "--single" in sys.argv:
        for scenario in SCENARIOS:
            generate_for_workload(RUN_GROUP, WORKLOAD_NAME, scenario)
    else:
        daily_dirs = sorted(RESULTS_ROOT.glob("**/DailyCSV/*"))
        if not daily_dirs:
            raise FileNotFoundError(f"No DailyCSV folders found under {RESULTS_ROOT}")
        for daily_dir in daily_dirs:
            if not daily_dir.is_dir() or daily_dir.name.startswith("."):
                continue
            workload_name = daily_dir.name
            run_group = daily_dir.parent.parent.relative_to(RESULTS_ROOT).as_posix()
            for scenario in SCENARIOS:
                generate_for_workload(run_group, workload_name, scenario)

    for scenario in SCENARIOS:
        generate_standalone_failure_comparison(scenario)

    print("\nCompleted generating all water, WUE, and failure visualizations.")


if __name__ == "__main__":
    main()
