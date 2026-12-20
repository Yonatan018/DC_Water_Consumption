"""
Missing Weather Data & 30-Day Rolling Mean WUE Experiment
---------------------------------------------------------
Artificially removes temperature and relative humidity observations from the
complete 2023 hourly weather dataset, imputes missing values using the trailing
30-day mean (720 prior hours), recomputes wet-bulb temperature and Sen Gupta
Fixed Approach WUE, and compares resulting direct & total water consumption
against the complete ground-truth dataset across all 9 European locations.
"""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent

for candidate in (REPO_ROOT, REPO_ROOT / "helper file"):
    if candidate.is_dir() and str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from helper_files.constants import (
    COOLING_TOWER_EFFICIENCY_LAMBDA,
    FIXED_APPROACH_MIN_TW_F,
    LOCATION_CONFIGS,
)


SCRIPT_DIR = Path(__file__).resolve().parent
WUE_DIR = SCRIPT_DIR / "weather_data" / "2023" / "WUE_Values"
BASELINE_HOURLY_DIR = SCRIPT_DIR / "results" / "No_Failure" / "HourlyCSV" / "Baseline"
OUT_DIR = SCRIPT_DIR / "results" / "Missing_Weather_Experiment"
DEGRADED_WUE_DIR = SCRIPT_DIR / "weather_data" / "2023" / "WUE_Values_Missing_20pct"

OUT_DIR.mkdir(parents=True, exist_ok=True)
DEGRADED_WUE_DIR.mkdir(parents=True, exist_ok=True)

ROLLING_HOURS_30D = 30 * 24  # 720 hours
BASE_SEED = 42


def calc_wet_bulb_stull_c(temp_c: pd.Series, rh_pct: pd.Series) -> pd.Series:
    """Stull (2011) empirical wet-bulb temperature (C) from dry-bulb T (C) and RH (%)."""
    t = temp_c.astype(float)
    rh = rh_pct.clip(lower=1.0, upper=100.0).astype(float)
    return (
            t * np.arctan(0.151977 * np.sqrt(rh + 8.313659))
            + np.arctan(t + rh)
            - np.arctan(rh - 1.676331)
            + 0.00391838 * (rh ** 1.5) * np.arctan(0.023101 * rh)
            - 4.686035
    )


def calc_fixed_approach_wue(
        tw_f: pd.Series,
        lam: float = COOLING_TOWER_EFFICIENCY_LAMBDA,
) -> tuple[pd.Series, pd.Series]:
    """Sen Gupta et al. (2024) Fixed Approach WUE (L/kWh) for Tw >= 30 F."""
    domain_valid = tw_f >= FIXED_APPROACH_MIN_TW_F
    wue = lam * (-0.0001896 * (tw_f ** 2) + 0.03095 * tw_f + 0.4442)
    wue = wue.where(domain_valid, np.nan)
    return wue, domain_valid


def inject_missing_mask(
        n_rows: int,
        mode: str,
        missing_rate: float | None,
        rng: np.random.Generator,
) -> np.ndarray:
    """Create a boolean mask (True = artificially missing observation)."""
    if mode == "random":
        if missing_rate is None:
            raise ValueError("missing_rate is required for random missingness mode.")
        return rng.random(n_rows) < missing_rate
    if mode == "block_7d":
        # Two 7-day sensor outages (168h each): one in winter (Feb), one in summer (Jul)
        mask = np.zeros(n_rows, dtype=bool)
        mask[35 * 24 : 42 * 24] = True    # Feb 5 - Feb 11
        mask[195 * 24 : 202 * 24] = True  # Jul 15 - Jul 21
        return mask
    raise ValueError(f"Unsupported missingness mode: {mode}")


def impute_and_recompute_wue(
        wue_df: pd.DataFrame,
        missing_mask: np.ndarray,
) -> pd.DataFrame:
    """Mask T & RH, impute with trailing 30-day mean, and recompute WUE on missing hours."""
    df = wue_df.copy()

    temp_masked = df["air_temperature_c"].where(~missing_mask, np.nan)
    rh_masked = df["relative_humidity_pct"].where(~missing_mask, np.nan)

    # Trailing 30-day rolling mean using strictly prior hours (shift(1))
    temp_30d_mean = temp_masked.shift(1).rolling(window=ROLLING_HOURS_30D, min_periods=1).mean()
    rh_30d_mean = rh_masked.shift(1).rolling(window=ROLLING_HOURS_30D, min_periods=1).mean()

    # Fill missing hours with 30-day trailing mean (bfill fallback only if Jan 1 t=0 is masked)
    temp_filled = temp_masked.fillna(temp_30d_mean).bfill()
    rh_filled = rh_masked.fillna(rh_30d_mean).bfill().clip(1.0, 100.0)

    tw_c_imputed = calc_wet_bulb_stull_c(temp_filled, rh_filled)
    tw_f_imputed = (tw_c_imputed * 9.0 / 5.0) + 32.0
    wue_imputed, valid_imputed = calc_fixed_approach_wue(tw_f_imputed)

    df["is_artificially_missing"] = missing_mask
    df["air_temperature_c"] = np.where(missing_mask, temp_filled, df["air_temperature_c"])
    df["relative_humidity_pct"] = np.where(missing_mask, rh_filled, df["relative_humidity_pct"])
    df["wet_bulb_temperature_c"] = np.where(missing_mask, tw_c_imputed, df["wet_bulb_temperature_c"])
    df["wet_bulb_temperature_f"] = np.where(missing_mask, tw_f_imputed, df["wet_bulb_temperature_f"])
    df["fixed_approach_wue_l_per_kwh"] = np.where(
        missing_mask, wue_imputed, df["fixed_approach_wue_l_per_kwh"]
    )
    df["fixed_approach_domain_valid"] = np.where(
        missing_mask, valid_imputed, df["fixed_approach_domain_valid"]
    )
    return df


def main() -> None:
    scenarios: list[tuple[str, str, float | None]] = [
        ("Random 5% Missing", "random", 0.05),
        ("Random 10% Missing", "random", 0.10),
        ("Random 20% Missing", "random", 0.20),
        ("Random 30% Missing", "random", 0.30),
        ("7-Day Sensor Outages (Feb & Jul)", "block_7d", None),
    ]

    summary_rows: list[dict] = []
    frankfurt_daily_traces: dict[str, pd.Series] = {}

    for city, cfg in LOCATION_CONFIGS.items():
        slug = city.lower()
        orig_wue_file = Path(cfg["weather_file"])
        hourly_energy_file = BASELINE_HOURLY_DIR / f"hourly_water_scenario_0_baseline_{slug}.csv"

        if not hourly_energy_file.is_file():
            raise FileNotFoundError(
                f"Missing baseline hourly CSV: {hourly_energy_file}. "
                "Run water_pipeline.py for No_Failure Baseline first."
            )

        orig_wue = pd.read_csv(orig_wue_file)
        header_cols = pd.read_csv(hourly_energy_file, nrows=1).columns
        ts_col = "timestamp_utc" if "timestamp_utc" in header_cols else "interval_start_utc"
        energy_df = pd.read_csv(hourly_energy_file)[
            [ts_col, "E_IT_kwh", "w_direct_l", "w_indirect_l"]
        ].rename(columns={ts_col: "timestamp_utc"})

        orig_wue["timestamp_utc"] = pd.to_datetime(orig_wue["timestamp_utc"], utc=True)
        energy_df["timestamp_utc"] = pd.to_datetime(energy_df["timestamp_utc"], utc=True)

        true_direct_sum = float(energy_df["w_direct_l"].sum())
        true_valid_hours = int(orig_wue["fixed_approach_domain_valid"].astype(bool).sum())

        if city == "Frankfurt":
            dt_idx = pd.to_datetime(energy_df["timestamp_utc"]).dt.date
            frankfurt_daily_traces["Ground Truth (Complete)"] = (
                energy_df.assign(date=dt_idx).groupby("date")["w_direct_l"].sum(min_count=1)
            )

        for idx, (scen_label, mode, rate) in enumerate(scenarios):
            rng = np.random.default_rng(BASE_SEED + idx)
            mask = inject_missing_mask(len(orig_wue), mode, rate, rng)
            imp_wue = impute_and_recompute_wue(orig_wue, mask)

            # Save degraded WUE CSV for Random 20% Missing so water_pipeline.py can ingest it directly
            if mode == "random" and rate is not None and np.isclose(rate, 0.20):
                export_cols = list(orig_wue.columns)
                imp_wue[export_cols].to_csv(
                    DEGRADED_WUE_DIR / f"{slug}_2023_fixed_approach_wue.csv", index=False
                )

            merged = energy_df.merge(
                imp_wue[["timestamp_utc", "fixed_approach_wue_l_per_kwh", "fixed_approach_domain_valid"]],
                on="timestamp_utc",
                how="inner",
            )
            merged["w_direct_imp_l"] = (
                    merged["E_IT_kwh"] * merged["fixed_approach_wue_l_per_kwh"]
            )

            imp_direct_sum = float(merged["w_direct_imp_l"].sum())
            imp_valid_hours = int(merged["fixed_approach_domain_valid"].astype(bool).sum())
            pct_err = (
                ((imp_direct_sum - true_direct_sum) / true_direct_sum) * 100.0
                if true_direct_sum != 0.0
                else np.nan
            )

            both_valid = merged["w_direct_l"].notna() & merged["w_direct_imp_l"].notna()
            hourly_mae_l = (
                float(
                    (merged.loc[both_valid, "w_direct_imp_l"] - merged.loc[both_valid, "w_direct_l"])
                    .abs()
                    .mean()
                )
                if both_valid.any()
                else np.nan
            )

            summary_rows.append({
                "seed": BASE_SEED + idx,
                "scenario": scen_label,
                "city": city,
                "country": cfg["country"],
                "missing_hours": int(mask.sum()),
                "missing_pct": round(float(mask.mean() * 100.0), 2),
                "true_valid_hours": true_valid_hours,
                "imputed_valid_hours": imp_valid_hours,
                "valid_hours_delta": imp_valid_hours - true_valid_hours,
                "true_direct_water_l": round(true_direct_sum, 2),
                "imputed_direct_water_l": round(imp_direct_sum, 2),
                "direct_water_error_l": round(imp_direct_sum - true_direct_sum, 2),
                "direct_water_error_pct": round(pct_err, 3) if np.isfinite(pct_err) else np.nan,
                "hourly_direct_mae_l": round(hourly_mae_l, 4) if np.isfinite(hourly_mae_l) else np.nan,
            })

            if city == "Frankfurt" and scen_label in {
                "Random 20% Missing",
                "7-Day Sensor Outages (Feb & Jul)",
            }:
                dt_idx = pd.to_datetime(merged["timestamp_utc"]).dt.date
                frankfurt_daily_traces[scen_label] = (
                    merged.assign(date=dt_idx).groupby("date")["w_direct_imp_l"].sum(min_count=1)
                )

    summary_df = pd.DataFrame(summary_rows)
    summary_csv = OUT_DIR / "missing_weather_30d_mean_summary.csv"
    summary_df.to_csv(summary_csv, index=False)

    print("\n=== SUMMARY ACROSS ALL 9 CITIES (MEAN OVER 9 LOCATIONS) ===")
    agg = (
        summary_df.groupby("scenario", sort=False)
        .agg(
            missing_pct=("missing_pct", "mean"),
            avg_valid_hours_delta=("valid_hours_delta", "mean"),
            avg_true_direct_l=("true_direct_water_l", "mean"),
            avg_imp_direct_l=("imputed_direct_water_l", "mean"),
            mean_signed_err_pct=("direct_water_error_pct", "mean"),
            mean_abs_err_pct=("direct_water_error_pct", lambda s: s.abs().mean()),
            avg_hourly_mae_l=("hourly_direct_mae_l", "mean"),
        )
        .reset_index()
    )
    print(agg.to_string(index=False, float_format=lambda x: f"{x:,.3f}"))

    print("\n=== PER-CITY RESULTS FOR 20% RANDOM MISSINGNESS ===")
    sub20 = summary_df[summary_df["scenario"] == "Random 20% Missing"][
        [
            "city",
            "country",
            "valid_hours_delta",
            "true_direct_water_l",
            "imputed_direct_water_l",
            "direct_water_error_pct",
            "hourly_direct_mae_l",
        ]
    ]
    print(sub20.to_string(index=False, float_format=lambda x: f"{x:,.2f}"))

    fig, (ax1, ax2) = plt.subplots(
        2, 1, figsize=(14, 7.5), sharex=True, gridspec_kw={"height_ratios": [2.5, 1.2]}
    )
    gt = frankfurt_daily_traces["Ground Truth (Complete)"].fillna(0.0)
    dates = pd.to_datetime(gt.index)

    imp_20 = frankfurt_daily_traces["Random 20% Missing"].reindex(gt.index).fillna(0.0)
    imp_blk = frankfurt_daily_traces["7-Day Sensor Outages (Feb & Jul)"].reindex(gt.index).fillna(0.0)

    ax1.plot(dates, gt.values, label="Ground Truth (Complete Weather)", color="#1f77b4", linewidth=1.3)
    ax1.plot(
        dates,
        imp_20.values,
        label="20% Random Missing (30-Day Mean Imputed)",
        color="#ff7f0e",
        linewidth=1.1,
        alpha=0.85,
    )
    ax1.plot(
        dates,
        imp_blk.values,
        label="7-Day Sensor Outages (Feb & Jul, 30-Day Mean)",
        color="#d62728",
        linewidth=1.2,
        alpha=0.9,
    )
    ax1.set_ylabel("Daily Direct Water (L/day)")
    ax1.set_title(
        "Effect of Missing Weather & 30-Day Rolling Mean Imputation on Direct Cooling Water (Frankfurt)",
        fontweight="bold",
    )
    ax1.legend(loc="upper right")
    ax1.grid(True, alpha=0.3)

    err_20 = imp_20 - gt
    err_blk = imp_blk - gt
    ax2.plot(dates, err_20.values, label="Daily Error: 20% Random Missing", color="#ff7f0e", linewidth=1.0, alpha=0.85)
    ax2.plot(dates, err_blk.values, label="Daily Error: 7-Day Outages", color="#d62728", linewidth=1.2)
    ax2.axhline(0, color="black", linestyle="--", linewidth=0.8)
    ax2.set_ylabel("Error vs. Truth (L/day)")
    ax2.set_xlabel("Date (2023 UTC)")
    ax2.xaxis.set_major_locator(mdates.MonthLocator())
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax2.legend(loc="upper right")
    ax2.grid(True, alpha=0.3)

    fig.tight_layout()
    plot_path = OUT_DIR / "missing_weather_30d_mean_frankfurt.png"
    fig.savefig(plot_path, dpi=200, bbox_inches="tight")
    plt.close(fig)

    print(f"\nSaved summary table: {summary_csv}")
    print(f"Saved comparison plot: {plot_path}")
    print(f"Saved 20%-missing WUE CSVs for water_pipeline.py: {DEGRADED_WUE_DIR}")


if __name__ == "__main__":
    main()
