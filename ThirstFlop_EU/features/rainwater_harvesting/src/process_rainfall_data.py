#!/usr/bin/env python3
"""Process 2023 ERA5-Land rainfall data for nine European cities.

IMPORTANT CALENDAR CONVENTION
-----------------------------
The Copernicus ERA5-Land hourly time-series product de-accumulates values.
The 00:00 sample represents the preceding hourly interval (23:00-00:00).
Therefore, a request covering 2023-01-01 00:00 through 2023-12-31 23:00
contains one interval from 2022 and omits the final 2023 interval.

This processor expects:
  1) The original 2023 files in data/raw/<city>/*.nc
  2) A boundary-day request for 2024-01-01 in
     data/raw/<city>/boundary_2024-01-01/*.nc

It drops the 2023 file's first 00:00 sample and appends the boundary file's
2024-01-01 00:00 sample. The resulting 8,760 values represent the complete
calendar year 2023 as hourly intervals from 2023-01-01 00:00 to
2024-01-01 00:00 UTC.

Original NetCDF files are read-only. Negative numerical artefacts are clipped
to zero in derived outputs only; converted raw values and flags are retained.
"""

from __future__ import annotations

import calendar
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr


# ============================================================================
# 1. CONFIGURATION
# ============================================================================

YEAR = 2023
EXPECTED_HOURS = 8760
EXPECTED_BASE_RECORDS = 8760
EXPECTED_BOUNDARY_RECORDS = 24
COORDINATE_TOLERANCE_DEGREES = 0.051
# Negative values this small are treated as de-accumulation/precision artefacts.
# Larger negatives stop processing and require investigation.
NEGATIVE_ARTIFACT_TOLERANCE_MM = 1e-4

FEATURE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = FEATURE_DIR / "data" / "raw"
PROCESSED_DIR = FEATURE_DIR / "data" / "processed"
HOURLY_DIR = PROCESSED_DIR / "hourly"
DAILY_DIR = PROCESSED_DIR / "daily"
MONTHLY_DIR = PROCESSED_DIR / "monthly"
REPORT_DIR = FEATURE_DIR / "results" / "tables"

CITY_GRID_POINTS: dict[str, tuple[float, float]] = {
    "amsterdam": (52.4, 4.9),
    "brussels": (50.9, 4.4),
    "dublin": (53.3, -6.3),
    "frankfurt": (50.1, 8.7),
    "helsinki": (60.2, 24.9),
    "milan": (45.5, 9.2),
    "paris": (48.9, 2.4),
    "sofia": (42.7, 23.3),
    "vienna": (48.2, 16.4),
}

TIME_COORDINATE_CANDIDATES = ("time", "valid_time", "datetime", "timestamp")
LATITUDE_COORDINATE_CANDIDATES = ("latitude", "lat")
LONGITUDE_COORDINATE_CANDIDATES = ("longitude", "lon")


def expected_base_times() -> pd.DatetimeIndex:
    return pd.date_range(
        f"{YEAR}-01-01 00:00:00", periods=EXPECTED_BASE_RECORDS,
        freq="h", tz="UTC",
    )


def expected_boundary_times() -> pd.DatetimeIndex:
    return pd.date_range(
        "2024-01-01 00:00:00", periods=EXPECTED_BOUNDARY_RECORDS,
        freq="h", tz="UTC",
    )


def expected_interval_end_times() -> pd.DatetimeIndex:
    # End labels: 2023-01-01 01:00 through 2024-01-01 00:00 UTC.
    return pd.date_range(
        "2023-01-01 01:00:00", periods=EXPECTED_HOURS,
        freq="h", tz="UTC",
    )


# ============================================================================
# 2. NETCDF IDENTIFICATION AND VALIDATION
# ============================================================================

def identify_parameter(path: Path, ds: xr.Dataset) -> tuple[str | None, str | None]:
    """Identify a parameter from variable names/metadata, then filename fallback."""
    matches: list[tuple[str, str]] = []

    for variable_name, data_array in ds.data_vars.items():
        attrs = data_array.attrs
        metadata = " ".join(
            [
                str(variable_name),
                str(attrs.get("long_name", "")),
                str(attrs.get("standard_name", "")),
                str(attrs.get("GRIB_name", "")),
                str(attrs.get("GRIB_shortName", "")),
            ]
        ).lower().replace("-", "_").replace(" ", "_")

        if variable_name.lower() in {"total_precipitation", "tp"} or "total_precipitation" in metadata:
            matches.append(("total_precipitation", variable_name))
        elif variable_name.lower() in {"snowfall", "sf"} or "snowfall" in metadata:
            matches.append(("snowfall", variable_name))

    parameters = {parameter for parameter, _ in matches}
    if len(parameters) == 1:
        parameter = next(iter(parameters))
        names = [name for found, name in matches if found == parameter]
        if len(names) != 1:
            raise ValueError(f"Multiple {parameter} variables in {path.name}: {names}")
        return parameter, names[0]
    if len(parameters) > 1:
        raise ValueError(f"Ambiguous variables in {path.name}: {matches}")

    filename = path.name.lower()
    if "snow" in filename:
        parameter = "snowfall"
    elif "precipitation" in filename:
        parameter = "total_precipitation"
    else:
        return None, None

    if len(ds.data_vars) != 1:
        raise ValueError(
            f"Could not uniquely identify variable in {path.name}: {list(ds.data_vars)}"
        )
    return parameter, next(iter(ds.data_vars))


def identify_city_files(directory: Path) -> dict[str, Path]:
    if not directory.is_dir():
        raise FileNotFoundError(f"Input folder not found: {directory}")

    paths = sorted(directory.glob("*.nc"))
    if len(paths) != 2:
        raise ValueError(
            f"Expected exactly two extracted NetCDF files in {directory}; "
            f"found {len(paths)}"
        )

    found: dict[str, Path] = {}
    for path in paths:
        with xr.open_dataset(path) as ds:
            parameter, _ = identify_parameter(path, ds)
        if parameter is None:
            raise ValueError(f"Cannot identify precipitation/snowfall file: {path.name}")
        if parameter in found:
            raise ValueError(f"Duplicate {parameter} files in {directory}")
        found[parameter] = path

    required = {"total_precipitation", "snowfall"}
    if set(found) != required:
        raise ValueError(f"Expected {sorted(required)} in {directory}; found {sorted(found)}")
    return found


def find_coord(ds: xr.Dataset, choices: tuple[str, ...], label: str) -> str:
    for name in choices:
        if name in ds.coords:
            return name
    raise ValueError(f"Missing {label} coordinate; tried {choices}")


def scalar_coord(ds: xr.Dataset, choices: tuple[str, ...], label: str) -> float:
    name = find_coord(ds, choices, label)
    values = np.asarray(ds.coords[name].values)
    if values.size != 1:
        raise ValueError(f"Expected one selected {label}; found {values.size}")
    return float(values.reshape(-1)[0])


def to_mm_factor(units: str) -> float:
    normalized = " ".join(units.strip().lower().replace("_", " ").split())
    compact = normalized.replace(" ", "")
    metre_units = {
        "m", "metre", "metres", "meter", "meters",
        "mofwaterequivalent", "mwaterequivalent",
        "metreofwaterequivalent", "metresofwaterequivalent",
        "meterofwaterequivalent", "metersofwaterequivalent",
    }
    millimetre_units = {"mm", "millimetre", "millimetres", "millimeter", "millimeters"}
    if compact in metre_units:
        return 1000.0
    if compact in millimetre_units:
        return 1.0
    raise ValueError(f"Unsupported units '{units}'; expected m or mm depth units")


def load_parameter_file(
    city: str,
    path: Path,
    expected_parameter: str,
    expected_times: pd.DatetimeIndex,
) -> tuple[pd.DatetimeIndex, np.ndarray, dict[str, Any]]:
    """Read and validate one single-point time series; return values in mm."""
    expected_lat, expected_lon = CITY_GRID_POINTS[city]

    with xr.open_dataset(path) as ds:
        parameter, variable_name = identify_parameter(path, ds)
        if parameter != expected_parameter or variable_name is None:
            raise ValueError(
                f"Expected {expected_parameter}, identified {parameter} in {path.name}"
            )

        data_array = ds[variable_name]
        source_units = str(data_array.attrs.get("units", ""))
        factor = to_mm_factor(source_units)

        time_name = find_coord(ds, TIME_COORDINATE_CANDIDATES, "time")
        times = pd.DatetimeIndex(
            pd.to_datetime(np.asarray(ds[time_name].values).reshape(-1), errors="raise", utc=True)
        )
        if not times.equals(expected_times):
            raise ValueError(
                f"Unexpected timestamps in {path.name}: expected {len(expected_times)} "
                f"records from {expected_times[0]} to {expected_times[-1]}, "
                f"found {len(times)} from {times[0] if len(times) else 'none'} "
                f"to {times[-1] if len(times) else 'none'}"
            )

        latitude = scalar_coord(ds, LATITUDE_COORDINATE_CANDIDATES, "latitude")
        longitude = scalar_coord(ds, LONGITUDE_COORDINATE_CANDIDATES, "longitude")
        if abs(latitude - expected_lat) > COORDINATE_TOLERANCE_DEGREES:
            raise ValueError(f"Latitude mismatch in {path.name}: {latitude} vs {expected_lat}")
        if abs(longitude - expected_lon) > COORDINATE_TOLERANCE_DEGREES:
            raise ValueError(f"Longitude mismatch in {path.name}: {longitude} vs {expected_lon}")

        squeezed = data_array.squeeze(drop=True)
        if squeezed.ndim != 1 or time_name not in squeezed.dims:
            raise ValueError(
                f"Expected a single time dimension in {path.name}; got {squeezed.dims}"
            )
        native_values = np.asarray(squeezed.transpose(time_name).values, dtype=np.float64).reshape(-1)
        if native_values.size != len(expected_times):
            raise ValueError(
                f"Expected {len(expected_times)} data values in {path.name}; got {native_values.size}"
            )
        if not np.isfinite(native_values).all():
            count = int((~np.isfinite(native_values)).sum())
            raise ValueError(f"{path.name} contains {count} missing/non-finite values")

        values_mm = native_values * factor
        metadata = {
            "filename": path.name,
            "variable_name": variable_name,
            "source_units": source_units,
            "latitude": latitude,
            "longitude": longitude,
            "negative_count": int(np.count_nonzero(values_mm < 0.0)),
            "most_negative_mm": float(np.min(values_mm)) if np.min(values_mm) < 0 else 0.0,
            "min_raw_mm": float(np.min(values_mm)),
            "max_raw_mm": float(np.max(values_mm)),
        }

    return times, values_mm, metadata


# ============================================================================
# 3. OUTPUT BUILDING
# ============================================================================

def aggregate_daily(hourly: pd.DataFrame) -> pd.DataFrame:
    return (
        hourly.groupby("date_utc", sort=True)
        .agg(
            city=("city", "first"),
            latitude=("latitude", "first"),
            longitude=("longitude", "first"),
            total_precipitation_mm=("total_precipitation_mm", "sum"),
            snowfall_mm_water_equivalent=("snowfall_mm_water_equivalent", "sum"),
            estimated_liquid_precipitation_mm=("estimated_liquid_precipitation_mm", "sum"),
            hours_with_total_precipitation=("total_precipitation_mm", lambda s: int((s > 0).sum())),
            hours_with_snowfall=("snowfall_mm_water_equivalent", lambda s: int((s > 0).sum())),
            hours_with_estimated_liquid_precipitation=("estimated_liquid_precipitation_mm", lambda s: int((s > 0).sum())),
            hours_snowfall_exceeded_total=("snowfall_exceeds_total_precipitation", "sum"),
        )
        .reset_index()
    )


def aggregate_monthly(hourly: pd.DataFrame) -> pd.DataFrame:
    month_source = hourly.copy()
    starts = pd.to_datetime(month_source["interval_start_utc"], utc=True)
    month_source["year"] = starts.dt.year
    month_source["month"] = starts.dt.month

    monthly = (
        month_source.groupby(["year", "month"], sort=True)
        .agg(
            city=("city", "first"),
            latitude=("latitude", "first"),
            longitude=("longitude", "first"),
            total_precipitation_mm=("total_precipitation_mm", "sum"),
            snowfall_mm_water_equivalent=("snowfall_mm_water_equivalent", "sum"),
            estimated_liquid_precipitation_mm=("estimated_liquid_precipitation_mm", "sum"),
            hours_with_total_precipitation=("total_precipitation_mm", lambda s: int((s > 0).sum())),
            hours_with_snowfall=("snowfall_mm_water_equivalent", lambda s: int((s > 0).sum())),
            hours_with_estimated_liquid_precipitation=("estimated_liquid_precipitation_mm", lambda s: int((s > 0).sum())),
            hours_snowfall_exceeded_total=("snowfall_exceeds_total_precipitation", "sum"),
        )
        .reset_index()
    )
    monthly.insert(2, "month_name", monthly["month"].map(lambda m: calendar.month_name[int(m)]))
    return monthly


def write_csv_safely(frame: pd.DataFrame, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(output_path.suffix + ".tmp")
    frame.to_csv(temporary, index=False, float_format="%.10f")
    temporary.replace(output_path)


def process_city(city: str) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    city_dir = RAW_DIR / city
    boundary_dir = city_dir / "boundary_2024-01-01"

    base_files = identify_city_files(city_dir)
    boundary_files = identify_city_files(boundary_dir)

    base_times = expected_base_times()
    boundary_times = expected_boundary_times()

    tp_base_times, tp_base_mm, tp_base_meta = load_parameter_file(
        city, base_files["total_precipitation"], "total_precipitation", base_times
    )
    sf_base_times, sf_base_mm, sf_base_meta = load_parameter_file(
        city, base_files["snowfall"], "snowfall", base_times
    )
    tp_boundary_times, tp_boundary_mm, tp_boundary_meta = load_parameter_file(
        city, boundary_files["total_precipitation"], "total_precipitation", boundary_times
    )
    sf_boundary_times, sf_boundary_mm, sf_boundary_meta = load_parameter_file(
        city, boundary_files["snowfall"], "snowfall", boundary_times
    )

    if not tp_base_times.equals(sf_base_times):
        raise ValueError("2023 precipitation and snowfall timestamps do not align")
    if not tp_boundary_times.equals(sf_boundary_times):
        raise ValueError("Boundary precipitation and snowfall timestamps do not align")

    coordinate_pairs = [
        (meta["latitude"], meta["longitude"])
        for meta in (tp_base_meta, sf_base_meta, tp_boundary_meta, sf_boundary_meta)
    ]
    if any(not np.allclose(pair, coordinate_pairs[0], atol=1e-8, rtol=0) for pair in coordinate_pairs[1:]):
        raise ValueError("One or more 2023/boundary files use different grid coordinates")

    # Drop the 2023 00:00 sample (the previous day's 23:00-00:00 hour),
    # then append the 2024-01-01 00:00 sample to complete Dec 31 23:00-24:00.
    tp_raw_mm = np.concatenate([tp_base_mm[1:], tp_boundary_mm[:1]])
    sf_raw_mm = np.concatenate([sf_base_mm[1:], sf_boundary_mm[:1]])
    interval_end_times = expected_interval_end_times()
    if tp_raw_mm.size != EXPECTED_HOURS or sf_raw_mm.size != EXPECTED_HOURS:
        raise ValueError("Calendar-boundary assembly did not produce 8,760 hourly values")

    # Clip only tiny, documented-scale negative numerical artefacts.
    # The 2023 diagnostic found worst magnitudes of about 3.85e-5 mm for TP
    # and 7.45e-6 mm for snowfall. Use a conservative 1e-4 mm ceiling.
    # Any more-negative value is not silently repaired: stop and investigate.
    tp_material_negative = tp_raw_mm < -NEGATIVE_ARTIFACT_TOLERANCE_MM
    sf_material_negative = sf_raw_mm < -NEGATIVE_ARTIFACT_TOLERANCE_MM
    if np.any(tp_material_negative):
        worst = float(np.min(tp_raw_mm))
        raise ValueError(
            f"Total precipitation contains {int(tp_material_negative.sum())} "
            f"values below the negative-artifact tolerance "
            f"(-{NEGATIVE_ARTIFACT_TOLERANCE_MM:g} mm); most negative={worst:.10g} mm"
        )
    if np.any(sf_material_negative):
        worst = float(np.min(sf_raw_mm))
        raise ValueError(
            f"Snowfall contains {int(sf_material_negative.sum())} values below "
            f"the negative-artifact tolerance "
            f"(-{NEGATIVE_ARTIFACT_TOLERANCE_MM:g} mm); most negative={worst:.10g} mm"
        )

    # Correct only tiny negative numerical artefacts to zero in derived data.
    tp_clean_mm = np.maximum(tp_raw_mm, 0.0)
    sf_clean_mm = np.maximum(sf_raw_mm, 0.0)

    # Total precipitation contains liquid and frozen precipitation; snowfall is
    # snowfall water equivalent. This difference is an estimated liquid/non-snow
    # precipitation proxy, not a separately observed rain-only variable.
    liquid_estimate_mm = np.maximum(tp_clean_mm - sf_clean_mm, 0.0)
    snowfall_exceeds_tp = sf_clean_mm > tp_clean_mm

    interval_start_times = interval_end_times - pd.Timedelta(hours=1)
    expected_starts = pd.date_range(
        "2023-01-01 00:00:00", periods=EXPECTED_HOURS, freq="h", tz="UTC"
    )
    if not interval_start_times.equals(expected_starts):
        raise ValueError("Assembled interval starts do not cover the full 2023 UTC calendar year")

    lat, lon = coordinate_pairs[0]
    hourly = pd.DataFrame(
        {
            "city": city,
            "interval_start_utc": interval_start_times.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "interval_end_utc": interval_end_times.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "date_utc": interval_start_times.strftime("%Y-%m-%d"),
            "latitude": lat,
            "longitude": lon,
            "total_precipitation_raw_mm": tp_raw_mm,
            "snowfall_raw_mm_water_equivalent": sf_raw_mm,
            "total_precipitation_mm": tp_clean_mm,
            "snowfall_mm_water_equivalent": sf_clean_mm,
            "estimated_liquid_precipitation_mm": liquid_estimate_mm,
            "total_precipitation_negative_clipped": tp_raw_mm < 0.0,
            "snowfall_negative_clipped": sf_raw_mm < 0.0,
            "snowfall_exceeds_total_precipitation": snowfall_exceeds_tp,
        }
    )

    daily = aggregate_daily(hourly)
    monthly = aggregate_monthly(hourly)

    if len(hourly) != 8760 or len(daily) != 365 or len(monthly) != 12:
        raise ValueError(
            f"Unexpected coverage: hourly={len(hourly)}, daily={len(daily)}, monthly={len(monthly)}"
        )

    report = {
        "city": city,
        "status": "PASS",
        "year": YEAR,
        "hourly_intervals": len(hourly),
        "daily_records": len(daily),
        "monthly_records": len(monthly),
        "interval_start_first_utc": hourly["interval_start_utc"].iloc[0],
        "interval_end_last_utc": hourly["interval_end_utc"].iloc[-1],
        "latitude": lat,
        "longitude": lon,
        "precipitation_2023_file": tp_base_meta["filename"],
        "snowfall_2023_file": sf_base_meta["filename"],
        "precipitation_boundary_file": tp_boundary_meta["filename"],
        "snowfall_boundary_file": sf_boundary_meta["filename"],
        "precipitation_source_units": tp_base_meta["source_units"],
        "snowfall_source_units": sf_base_meta["source_units"],
        "precipitation_negative_values_clipped": int(np.count_nonzero(tp_raw_mm < 0.0)),
        "snowfall_negative_values_clipped": int(np.count_nonzero(sf_raw_mm < 0.0)),
        "precipitation_most_negative_mm": float(np.min(tp_raw_mm)) if np.min(tp_raw_mm) < 0 else 0.0,
        "snowfall_most_negative_mm": float(np.min(sf_raw_mm)) if np.min(sf_raw_mm) < 0 else 0.0,
        "annual_total_precipitation_mm": float(tp_clean_mm.sum()),
        "annual_snowfall_mm_water_equivalent": float(sf_clean_mm.sum()),
        "annual_estimated_liquid_precipitation_mm": float(liquid_estimate_mm.sum()),
        "hours_with_estimated_liquid_precipitation": int(np.count_nonzero(liquid_estimate_mm > 0.0)),
        "hours_snowfall_exceeded_total": int(np.count_nonzero(snowfall_exceeds_tp)),
        "maximum_snowfall_excess_mm": float(np.max(sf_clean_mm - tp_clean_mm)) if np.any(snowfall_exceeds_tp) else 0.0,
        "negative_value_policy": (
            f"values in [-{NEGATIVE_ARTIFACT_TOLERANCE_MM:g}, 0) mm clipped to zero "
            "in processed values; more-negative values fail processing; raw converted values retained"
        ),
        "negative_artifact_tolerance_mm": NEGATIVE_ARTIFACT_TOLERANCE_MM,
        "rainfall_definition": "estimated liquid/non-snow precipitation = max(clean total precipitation - clean snowfall water equivalent, 0)",
        "details": "Full calendar-year interval coverage and input checks passed",
    }

    return hourly, daily, monthly, report


# ============================================================================
# 4. MAIN
# ============================================================================

def main() -> None:
    print("\n" + "=" * 82)
    print(f"ERA5-LAND RAINFALL PROCESSING — {YEAR}")
    print("=" * 82)
    print(f"Raw directory: {RAW_DIR}")
    print(f"Processed directory: {PROCESSED_DIR}")
    print("Calendar boundary: uses 2024-01-01 00:00 to complete 2023-12-31 23:00-24:00 UTC.")
    print("Original NetCDF files are read-only.\n")

    if not RAW_DIR.is_dir():
        raise FileNotFoundError(f"Raw data folder not found: {RAW_DIR}")

    for folder in (HOURLY_DIR, DAILY_DIR, MONTHLY_DIR, REPORT_DIR):
        folder.mkdir(parents=True, exist_ok=True)

    report_rows: list[dict[str, Any]] = []
    annual_rows: list[dict[str, Any]] = []
    failures: list[tuple[str, str]] = []

    for city in CITY_GRID_POINTS:
        print(f"[{city.upper()}]")
        try:
            hourly, daily, monthly, report = process_city(city)

            write_csv_safely(hourly, HOURLY_DIR / f"{city}_rainfall_hourly_{YEAR}.csv")
            write_csv_safely(daily, DAILY_DIR / f"{city}_rainfall_daily_{YEAR}.csv")
            write_csv_safely(monthly, MONTHLY_DIR / f"{city}_rainfall_monthly_{YEAR}.csv")

            report_rows.append(report)
            annual_rows.append(
                {
                    "city": city,
                    "year": YEAR,
                    "annual_total_precipitation_mm": report["annual_total_precipitation_mm"],
                    "annual_snowfall_mm_water_equivalent": report["annual_snowfall_mm_water_equivalent"],
                    "annual_estimated_liquid_precipitation_mm": report["annual_estimated_liquid_precipitation_mm"],
                    "hours_with_estimated_liquid_precipitation": report["hours_with_estimated_liquid_precipitation"],
                    "precipitation_negative_values_clipped": report["precipitation_negative_values_clipped"],
                    "snowfall_negative_values_clipped": report["snowfall_negative_values_clipped"],
                    "hours_snowfall_exceeded_total": report["hours_snowfall_exceeded_total"],
                }
            )

            print(f"  PASS | {len(hourly)} hourly intervals | {len(daily)} daily | {len(monthly)} monthly")
            print(f"  Calendar coverage: {hourly['interval_start_utc'].iloc[0]} to {hourly['interval_end_utc'].iloc[-1]}")
            print(f"  Estimated liquid/non-snow precipitation: {report['annual_estimated_liquid_precipitation_mm']:.2f} mm/year")
            print(f"  Negative values clipped (TP/SF): {report['precipitation_negative_values_clipped']}/{report['snowfall_negative_values_clipped']}")
            print(f"  Hours snowfall > total precipitation: {report['hours_snowfall_exceeded_total']}")

        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            failures.append((city, message))
            report_rows.append({"city": city, "status": "FAIL", "year": YEAR, "details": message})
            print(f"  FAIL | {message}")

    report_path = REPORT_DIR / f"rainfall_processing_report_{YEAR}.csv"
    annual_path = REPORT_DIR / f"rainfall_annual_city_summary_{YEAR}.csv"
    write_csv_safely(pd.DataFrame(report_rows), report_path)
    write_csv_safely(pd.DataFrame(annual_rows), annual_path)

    print("\n" + "=" * 82)
    print("PROCESSING SUMMARY")
    print("=" * 82)
    print(f"Cities processed successfully: {len(annual_rows)}/{len(CITY_GRID_POINTS)}")
    print(f"Cities failed: {len(failures)}")
    print(f"Processing report: {report_path}")
    print(f"Annual city summary: {annual_path}")
    print(f"Hourly CSVs: {HOURLY_DIR}")
    print(f"Daily CSVs: {DAILY_DIR}")
    print(f"Monthly CSVs: {MONTHLY_DIR}")

    if failures:
        print("\nFailures:")
        for city, message in failures:
            print(f"  {city}: {message}")
        sys.exit(1)

    print("\nALL NINE CITIES PROCESSED SUCCESSFULLY.")
    print("Note: estimated_liquid_precipitation_mm is a derived proxy, not a direct rain-only observation.")


if __name__ == "__main__":
    main()
