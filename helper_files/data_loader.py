"""Data ingestion, validation, and OpenDC interval extraction helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from helper_files.constants import (
    COOLING_TOWER_EFFICIENCY_LAMBDA,
    EXPECTED_HOST_COUNT,
    FIXED_APPROACH_MIN_TW_F,
    HOST_DC_ENERGY_REL_TOL,
    HOURS_PER_YEAR,
    JOULES_PER_KWH,
    MS_PER_HOUR,
    SCENARIO_LABELS,
    WATTS_PER_KW,
    WEATHER_NUMERIC_COLUMNS,
    WEATHER_REQUIRED_COLUMNS,
    WEATHER_SELECTED_COLUMNS,
    YEAR,
)

def require_file(path: Path, description: str) -> None:
    """Raise FileNotFoundError if the expected input file is missing."""
    if not path.is_file():
        raise FileNotFoundError(f"Missing {description}: {path}")


def read_start_time_utc(base_dir: Path) -> pd.Timestamp:
    """Read the authoritative simulation start time from OpenDC metadata."""
    metadata_file = base_dir / "meta" / "simulation.parquet"
    require_file(metadata_file, "OpenDC simulation metadata")

    metadata = pd.read_parquet(metadata_file)
    if metadata.empty or "start_time" not in metadata.columns:
        raise ValueError(f"Invalid simulation metadata: {metadata_file}")

    start_ms = int(metadata["start_time"].iloc[0])
    return pd.to_datetime(start_ms, unit="ms", utc=True)


def read_scenario_name(base_dir: Path, scenario: int) -> str:
    """Use metadata name when available, otherwise the known scenario label."""
    metadata_file = base_dir / "meta" / "dataCenter.parquet"
    if metadata_file.is_file():
        try:
            metadata = pd.read_parquet(metadata_file)
            if not metadata.empty and "data_center_name" in metadata.columns:
                value = metadata["data_center_name"].iloc[0]
                if pd.notna(value) and str(value).strip():
                    return str(value)
        except Exception:
            pass

    return SCENARIO_LABELS.get(scenario, f"Scenario {scenario}")


def parse_bool_column(series: pd.Series) -> pd.Series:
    """Read a Boolean CSV column robustly across pandas versions."""
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False).astype(bool)
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .isin({"true", "1", "yes", "y"})
    )


def load_weather_wue(location_name: str, config: dict[str, Any]) -> pd.DataFrame:
    """Load and validate hourly weather-derived WUE for one location."""
    weather_file = Path(config["weather_file"])
    require_file(weather_file, f"{location_name} processed weather/WUE CSV")

    weather = pd.read_csv(weather_file)

    missing = WEATHER_REQUIRED_COLUMNS.difference(weather.columns)
    if missing:
        raise ValueError(
            f"{location_name} weather/WUE file is missing columns: {sorted(missing)}"
        )

    for column in WEATHER_NUMERIC_COLUMNS:
        weather[column] = pd.to_numeric(weather[column], errors="coerce")
        if weather[column].isna().any():
            raise ValueError(
                f"{location_name} has missing/non-numeric values in {column}."
            )

    for coordinate in ("latitude", "longitude"):
        if weather[coordinate].nunique(dropna=False) != 1:
            raise ValueError(
                f"{location_name} WUE file contains multiple {coordinate} values."
            )
        expected_coordinate = float(config[coordinate])
        actual_coordinate = float(weather[coordinate].iloc[0])
        if not np.isclose(actual_coordinate, expected_coordinate, atol=1e-6):
            raise ValueError(
                f"{location_name} {coordinate} mismatch: expected "
                f"{expected_coordinate}, found {actual_coordinate}."
            )

    weather["timestamp_utc"] = pd.to_datetime(
        weather["timestamp_utc"], utc=True, errors="raise"
    )

    if weather["timestamp_utc"].isna().any():
        raise ValueError(f"{location_name} weather has missing timestamps.")
    if weather["timestamp_utc"].duplicated().any():
        raise ValueError(f"{location_name} weather has duplicate timestamps.")

    expected_times = pd.date_range(
        start=f"{YEAR}-01-01 00:00:00",
        periods=HOURS_PER_YEAR,
        freq="h",
        tz="UTC",
    )
    actual_times = pd.DatetimeIndex(weather["timestamp_utc"])
    if not actual_times.equals(expected_times):
        raise ValueError(
            f"{location_name} weather timestamps do not exactly cover "
            f"the {HOURS_PER_YEAR:,} expected hourly UTC timestamps in {YEAR}."
        )

    weather["fixed_approach_domain_valid"] = parse_bool_column(
        weather["fixed_approach_domain_valid"]
    )
    weather["fixed_approach_wue_l_per_kwh"] = pd.to_numeric(
        weather["fixed_approach_wue_l_per_kwh"], errors="coerce"
    )

    lambda_values = (
        pd.to_numeric(weather["cooling_tower_efficiency_lambda"], errors="coerce")
        .dropna()
        .unique()
    )
    if len(lambda_values) != 1 or not np.isclose(
        float(lambda_values[0]), COOLING_TOWER_EFFICIENCY_LAMBDA
    ):
        raise ValueError(
            "Unexpected cooling-tower lambda in processed WUE file. "
            f"Expected {COOLING_TOWER_EFFICIENCY_LAMBDA}; found {lambda_values}."
        )

    domain_mask = weather["fixed_approach_domain_valid"]
    wue_values = weather["fixed_approach_wue_l_per_kwh"]

    if wue_values.loc[domain_mask].isna().any():
        raise ValueError("Missing WUE values inside the Fixed Approach domain.")
    if wue_values.loc[domain_mask].le(0).any():
        raise ValueError("Non-positive WUE found inside the model domain.")
    if wue_values.loc[~domain_mask].notna().any():
        raise ValueError(
            "Out-of-domain WUE values must remain missing (NaN), not imputed."
        )

    wet_bulb_f = pd.to_numeric(weather["wet_bulb_temperature_f"], errors="coerce")
    expected_domain = wet_bulb_f >= FIXED_APPROACH_MIN_TW_F
    if not expected_domain.equals(domain_mask):
        raise ValueError(
            f"WUE domain flags do not agree with the {FIXED_APPROACH_MIN_TW_F} F Fixed Approach limit."
        )

    return weather[WEATHER_SELECTED_COLUMNS].copy()


def load_completed_tasks(base_dir: Path) -> float:
    """Read completed task count when the service output exposes it."""
    service_file = base_dir / "service.parquet"
    if not service_file.is_file():
        return float("nan")

    service = pd.read_parquet(service_file)
    if service.empty or "tasks_completed" not in service.columns:
        return float("nan")

    if "timestamp" in service.columns:
        service = service.sort_values("timestamp")

    value = pd.to_numeric(service["tasks_completed"], errors="coerce").dropna()
    return float(value.iloc[-1]) if not value.empty else float("nan")


def build_opendc_energy_intervals(
        base_dir: Path,
        scenario: int,
        expected_hosts: int | None = EXPECTED_HOST_COUNT,
        strict_host_count: bool = False,
        seed: int | None = None,
) -> tuple[pd.DataFrame, str, float]:
    """Aggregate host energy, cross-check with datacenter, and form intervals."""
    host_file = base_dir / "host.parquet"
    dc_file = base_dir / "dataCenter.parquet"
    require_file(host_file, "OpenDC host.parquet")
    require_file(dc_file, "OpenDC dataCenter.parquet")

    host = pd.read_parquet(host_file)
    dc = pd.read_parquet(dc_file)

    if seed is not None:
        if "seed" in host.columns:
            host = host[host["seed"] == seed].copy()
        if "seed" in dc.columns:
            dc = dc[dc["seed"] == seed].copy()

    required_host = {"timestamp", "host_id", "energy_usage", "power_draw"}
    required_dc = {"timestamp", "energy_usage"}
    if not required_host.issubset(host.columns):
        raise ValueError(
            f"host.parquet missing columns: {sorted(required_host - set(host.columns))}"
        )
    if not required_dc.issubset(dc.columns):
        raise ValueError(
            f"dataCenter.parquet missing columns: {sorted(required_dc - set(dc.columns))}"
        )
    if host.empty or dc.empty:
        raise ValueError(f"Scenario {scenario} has empty energy output.")
    if "data_center_id" not in dc.columns:
        raise ValueError("dataCenter.parquet is missing data_center_id.")

    host_keys = ["host_id", "timestamp"]
    dc_keys = ["data_center_id", "timestamp"]

    for label, frame, keys in [
        ("host", host, host_keys),
        ("datacenter", dc, dc_keys),
    ]:
        duplicate_mask = frame.duplicated(subset=keys, keep=False)
        duplicate_energy_counts = (
            frame.loc[duplicate_mask]
            .groupby(keys)["energy_usage"]
            .nunique(dropna=False)
        )
        if duplicate_energy_counts.gt(1).any():
            raise ValueError(
                f"Duplicate {label} snapshots have different cumulative "
                f"energy values in scenario {scenario}."
            )

    host_duplicates_removed = int(host.duplicated(subset=host_keys).sum())
    dc_duplicates_removed = int(dc.duplicated(subset=dc_keys).sum())

    host = (
        host.sort_values(["timestamp", "host_id"], kind="stable")
        .drop_duplicates(subset=host_keys, keep="last")
        .reset_index(drop=True)
    )
    dc = (
        dc.sort_values(["data_center_id", "timestamp"], kind="stable")
        .drop_duplicates(subset=dc_keys, keep="last")
        .reset_index(drop=True)
    )

    print("\nDUPLICATE SNAPSHOT HANDLING")
    print(f"Host snapshots removed:       {host_duplicates_removed}")
    print(f"Datacenter snapshots removed: {dc_duplicates_removed}")

    host_counts = host.groupby("timestamp")["host_id"].nunique()
    actual_host_count = int(host["host_id"].nunique())
    if expected_hosts is not None and actual_host_count != expected_hosts:
        msg = (
            f"Host count mismatch in scenario {scenario}: expected {expected_hosts}, "
            f"found {actual_host_count}."
        )
        if strict_host_count:
            raise ValueError(msg)
        print(f"WARNING: {msg}")

    if not host_counts.eq(actual_host_count).all():
        raise ValueError(
            f"Not all scenario {scenario} timestamps contain all hosts."
        )

    host_agg = (
        host.groupby("timestamp", as_index=False)
        .agg(
            host_cumulative_energy_j=("energy_usage", "sum"),
            host_power_draw_w=("power_draw", "sum"),
        )
        .sort_values("timestamp")
        .reset_index(drop=True)
    )

    dc_agg = (
        dc.groupby("timestamp", as_index=False)
        .agg(datacenter_cumulative_energy_j=("energy_usage", "sum"))
        .sort_values("timestamp")
        .reset_index(drop=True)
    )

    comparison = host_agg[["timestamp", "host_cumulative_energy_j"]].merge(
        dc_agg,
        on="timestamp",
        how="outer",
        validate="one_to_one",
        indicator=True,
    )

    if not comparison["_merge"].eq("both").all():
        raise ValueError(
            f"Host/datacenter timestamp sets differ in scenario {scenario}."
        )

    comparison = comparison.drop(columns="_merge")
    comparison["absolute_difference_j"] = (
            comparison["host_cumulative_energy_j"]
            - comparison["datacenter_cumulative_energy_j"]
    ).abs()

    reference_energy = max(
        float(comparison["datacenter_cumulative_energy_j"].abs().max()), 1.0
    )
    max_abs_difference_j = float(comparison["absolute_difference_j"].max())
    relative_difference = max_abs_difference_j / reference_energy

    print("\nENERGY CONSISTENCY CHECK")
    print(f"Final host energy:       {host_agg['host_cumulative_energy_j'].iloc[-1]:,.2f} J")
    print(f"Final datacenter energy: {dc_agg['datacenter_cumulative_energy_j'].iloc[-1]:,.2f} J")
    print(f"Maximum absolute difference: {max_abs_difference_j:,.2f} J")
    print(f"Maximum relative difference: {relative_difference:.3e}")

    if relative_difference > HOST_DC_ENERGY_REL_TOL:
        raise ValueError(
            f"Host/datacenter energy mismatch is too large in scenario {scenario}: "
            f"relative difference {relative_difference:.3e}."
        )

    intervals = host_agg.rename(
        columns={
            "host_cumulative_energy_j": "cumulative_energy_j",
            "host_power_draw_w": "power_draw_w_at_interval_end",
        }
    ).copy()

    timestamps_ms = pd.to_numeric(intervals["timestamp"], errors="raise")
    if timestamps_ms.duplicated().any() or not timestamps_ms.is_monotonic_increasing:
        raise ValueError(
            f"OpenDC timestamps are duplicated or unordered in scenario {scenario}."
        )

    intervals["interval_start_ms"] = timestamps_ms.shift(1).fillna(0)
    intervals["interval_end_ms"] = timestamps_ms
    intervals["interval_duration_ms"] = (
            intervals["interval_end_ms"] - intervals["interval_start_ms"]
    )

    intervals["interval_energy_j"] = intervals["cumulative_energy_j"].diff()
    intervals.loc[intervals.index[0], "interval_energy_j"] = (
        intervals["cumulative_energy_j"].iloc[0]
    )

    if intervals["interval_duration_ms"].le(0).any():
        raise ValueError(f"Non-positive interval duration in scenario {scenario}.")
    if intervals["interval_energy_j"].isna().any():
        raise ValueError(f"Missing interval energy in scenario {scenario}.")
    if intervals["interval_energy_j"].lt(0).any():
        raise ValueError(f"Negative interval energy in scenario {scenario}.")

    intervals["interval_duration_hours"] = (
            intervals["interval_duration_ms"] / MS_PER_HOUR
    )
    intervals["E_IT_kwh"] = intervals["interval_energy_j"] / JOULES_PER_KWH
    intervals["P_IT_kw"] = intervals["power_draw_w_at_interval_end"] / WATTS_PER_KW
    intervals["average_interval_power_kw"] = (
            intervals["E_IT_kwh"] / intervals["interval_duration_hours"]
    )

    start_time_utc = read_start_time_utc(base_dir)
    intervals["interval_start_utc"] = start_time_utc + pd.to_timedelta(
        intervals["interval_start_ms"], unit="ms"
    )
    intervals["interval_end_utc"] = start_time_utc + pd.to_timedelta(
        intervals["interval_end_ms"], unit="ms"
    )

    # Exclude post-year task-drain intervals while keeping the interval ending
    # at YYYY+1-01-01 00:00 UTC (the final hour of YEAR).
    year_end_utc = pd.Timestamp(year=YEAR + 1, month=1, day=1, tz="UTC")
    post_year_mask = intervals["interval_end_utc"] > year_end_utc
    post_year_intervals_removed = int(post_year_mask.sum())
    intervals = intervals.loc[~post_year_mask].copy()

    print(
        f"Post-{YEAR} task-drain intervals excluded: {post_year_intervals_removed}"
    )

    intervals["datetime"] = intervals["interval_start_utc"]
    intervals["date_utc"] = intervals["interval_start_utc"].dt.date

    if len(intervals) != HOURS_PER_YEAR:
        raise ValueError(
            f"Expected {HOURS_PER_YEAR:,} energy intervals in scenario {scenario}, "
            f"found {len(intervals)}."
        )

    expected_interval_starts = pd.date_range(
        start=f"{YEAR}-01-01 00:00:00",
        periods=HOURS_PER_YEAR,
        freq="h",
        tz="UTC",
    )
    if not pd.DatetimeIndex(intervals["interval_start_utc"]).equals(
            expected_interval_starts
    ):
        raise ValueError(
            f"Scenario {scenario} interval starts do not exactly match the "
            f"expected {YEAR} hourly UTC grid."
        )

    return intervals, start_time_utc.isoformat(), max_abs_difference_j

