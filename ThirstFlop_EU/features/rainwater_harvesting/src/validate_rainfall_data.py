#!/usr/bin/env python3
"""Validate the nine 2023 ERA5-Land hourly precipitation/snowfall downloads.

Reads the original NetCDF files only; does not modify or rename them.
Writes a validation CSV to results/tables/.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xarray as xr

YEAR = 2023
EXPECTED_HOURS = 8760  # 2023 is not a leap year
COORDINATE_TOLERANCE_DEGREES = 0.051  # ERA5-Land time-series rounds to 0.1 degrees

FEATURE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = FEATURE_DIR / "data" / "raw"
REPORT_DIR = FEATURE_DIR / "results" / "tables"
REPORT_PATH = REPORT_DIR / f"rainfall_data_validation_{YEAR}.csv"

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

EXPECTED_PARAMETERS = ("total_precipitation", "snowfall")
PARAMETER_LABELS = {
    "total_precipitation": "Total precipitation",
    "snowfall": "Snowfall",
}


def expected_timestamps() -> pd.DatetimeIndex:
    """Expected hourly timestamps, interpreted as UTC by the CDS product."""
    return pd.date_range(
        start=f"{YEAR}-01-01 00:00:00",
        periods=EXPECTED_HOURS,
        freq="h",
    )


def classify_parameter(path: Path, ds: xr.Dataset) -> tuple[str | None, str]:
    """Identify the requested parameter from NetCDF variable names/metadata."""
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

        if (
            variable_name.lower() in {"total_precipitation", "tp"}
            or "total_precipitation" in metadata
        ):
            matches.append(("total_precipitation", variable_name))
        elif (
            variable_name.lower() in {"snowfall", "sf"}
            or "snowfall" in metadata
        ):
            matches.append(("snowfall", variable_name))

    # Prefer the NetCDF contents. Use the CDS group filename only as a fallback.
    unique_parameters = {parameter for parameter, _ in matches}
    if len(unique_parameters) == 1:
        parameter = next(iter(unique_parameters))
        variable_names = [name for found, name in matches if found == parameter]
        return parameter, ", ".join(variable_names)

    if len(unique_parameters) > 1:
        return None, ", ".join(name for _, name in matches)

    filename = path.name.lower()
    if "snow" in filename:
        return "snowfall", ", ".join(ds.data_vars)
    if "precipitation" in filename:
        return "total_precipitation", ", ".join(ds.data_vars)

    return None, ", ".join(ds.data_vars)


def get_time_coordinate(ds: xr.Dataset) -> str | None:
    """Find the single hourly time coordinate used by the downloaded file."""
    for name in ("time", "valid_time", "datetime", "timestamp"):
        if name in ds.coords:
            return name
    return None


def get_coordinate_value(ds: xr.Dataset, names: tuple[str, ...]) -> float | None:
    """Return a scalar/single-point latitude or longitude, if available."""
    for name in names:
        if name in ds.coords:
            values = np.asarray(ds.coords[name].values)
            if values.size == 1:
                return float(values.reshape(-1)[0])
    return None


def inspect_file(city: str, path: Path) -> dict[str, Any]:
    """Read and validate one NetCDF file, returning one report row."""
    expected_lat, expected_lon = CITY_GRID_POINTS[city]
    row: dict[str, Any] = {
        "city": city,
        "parameter": "unknown",
        "parameter_label": "Unknown",
        "filename": path.name,
        "data_variables": "",
        "units": "not specified",
        "records": 0,
        "expected_records": EXPECTED_HOURS,
        "first_timestamp_utc": "",
        "last_timestamp_utc": "",
        "duplicate_timestamps": "",
        "missing_expected_timestamps": "",
        "latitude": np.nan,
        "expected_latitude": expected_lat,
        "longitude": np.nan,
        "expected_longitude": expected_lon,
        "missing_values": "",
        "negative_values": "",
        "minimum": np.nan,
        "maximum": np.nan,
        "timestamp_check": "NOT_CHECKED",
        "coordinate_check": "NOT_CHECKED",
        "status": "FAIL",
        "details": "",
    }
    errors: list[str] = []
    warnings: list[str] = []

    try:
        with xr.open_dataset(path) as ds:
            parameter, variable_names = classify_parameter(path, ds)
            row["parameter"] = parameter or "unknown"
            row["parameter_label"] = PARAMETER_LABELS.get(parameter, "Unknown")
            row["data_variables"] = ", ".join(ds.data_vars)

            if parameter is None:
                errors.append(
                    "Could not identify precipitation/snowfall from NetCDF variables or metadata"
                )

            if not variable_names:
                errors.append("No data variables found in NetCDF file")
                data_array = None
            else:
                # The identified ERA5-Land group should contain one requested variable.
                first_variable = variable_names.split(", ")[0]
                data_array = ds[first_variable]
                row["units"] = str(data_array.attrs.get("units", "not specified"))

                units_normalized = row["units"].strip().lower().replace("_", " ")
                accepted_metre_units = {
                    "m",
                    "metre",
                    "metres",
                    "meter",
                    "meters",
                    "m of water equivalent",
                    "m water equivalent",
                }
                if units_normalized == "not specified":
                    warnings.append("Variable units are not present in the NetCDF attributes")
                elif units_normalized not in accepted_metre_units:
                    warnings.append(
                        f"Unexpected units '{row['units']}'; confirm before converting to mm"
                    )

            time_name = get_time_coordinate(ds)
            if time_name is None:
                errors.append("No time/valid_time coordinate found")
            else:
                if data_array is not None:
                    if time_name not in data_array.dims:
                        errors.append(
                            f"Data variable does not use the '{time_name}' time dimension"
                        )
                    elif data_array.sizes.get(time_name) != EXPECTED_HOURS:
                        errors.append(
                            "Data variable time dimension has "
                            f"{data_array.sizes.get(time_name)} records; expected {EXPECTED_HOURS}"
                        )
                raw_times = np.asarray(ds[time_name].values).reshape(-1)
                row["records"] = len(raw_times)
                try:
                    actual_times = pd.DatetimeIndex(pd.to_datetime(raw_times, errors="raise"))
                    if actual_times.tz is not None:
                        actual_times = actual_times.tz_convert("UTC").tz_localize(None)

                    if len(actual_times):
                        row["first_timestamp_utc"] = str(actual_times[0])
                        row["last_timestamp_utc"] = str(actual_times[-1])

                    duplicate_count = int(actual_times.duplicated().sum())
                    expected = expected_timestamps()
                    missing_count = len(expected.difference(actual_times))
                    extra_count = len(actual_times.difference(expected))
                    exact_match = actual_times.equals(expected)

                    row["duplicate_timestamps"] = duplicate_count
                    row["missing_expected_timestamps"] = missing_count
                    row["timestamp_check"] = "PASS" if exact_match else "FAIL"

                    if not exact_match:
                        errors.append(
                            "Hourly timestamps do not exactly match 2023 UTC: "
                            f"records={len(actual_times)}, missing={missing_count}, "
                            f"extra={extra_count}, duplicates={duplicate_count}"
                        )
                except Exception as exc:
                    row["timestamp_check"] = "FAIL"
                    errors.append(f"Could not parse time coordinate: {exc}")

            actual_lat = get_coordinate_value(ds, ("latitude", "lat"))
            actual_lon = get_coordinate_value(ds, ("longitude", "lon"))
            row["latitude"] = actual_lat if actual_lat is not None else np.nan
            row["longitude"] = actual_lon if actual_lon is not None else np.nan

            lat_ok = (
                actual_lat is not None
                and abs(actual_lat - expected_lat) <= COORDINATE_TOLERANCE_DEGREES
            )
            lon_ok = (
                actual_lon is not None
                and abs(actual_lon - expected_lon) <= COORDINATE_TOLERANCE_DEGREES
            )
            row["coordinate_check"] = "PASS" if lat_ok and lon_ok else "FAIL"

            if not lat_ok:
                errors.append(
                    f"Latitude missing or differs from expected point ({expected_lat})"
                )
            if not lon_ok:
                errors.append(
                    f"Longitude missing or differs from expected point ({expected_lon})"
                )

            if data_array is not None:
                values = np.asarray(data_array.values, dtype=np.float64)
                finite_values = values[np.isfinite(values)]
                missing_values = int(values.size - finite_values.size)
                negative_values = int(np.count_nonzero(finite_values < 0))

                row["missing_values"] = missing_values
                row["negative_values"] = negative_values

                if finite_values.size:
                    row["minimum"] = float(np.min(finite_values))
                    row["maximum"] = float(np.max(finite_values))
                else:
                    errors.append("Variable contains no finite numeric values")

                if missing_values:
                    errors.append(f"Variable contains {missing_values} missing/non-finite values")

                # Record small negative numerical values for review; do not silently clip.
                if negative_values:
                    warnings.append(
                        f"Found {negative_values} negative values; inspect before modelling"
                    )

    except Exception as exc:
        errors.append(f"Could not open/read NetCDF: {type(exc).__name__}: {exc}")

    if errors:
        row["status"] = "FAIL"
    elif warnings:
        row["status"] = "WARNING"
    else:
        row["status"] = "PASS"

    row["details"] = " | ".join(errors + warnings) if errors or warnings else "All checks passed"
    return row


def main() -> None:
    print("\n" + "=" * 76)
    print(f"ERA5-LAND RAINFALL DATA VALIDATION — {YEAR}")
    print("=" * 76)
    print(f"Raw data directory: {RAW_DIR}")

    if not RAW_DIR.is_dir():
        raise FileNotFoundError(f"Raw data directory not found: {RAW_DIR}")

    all_rows: list[dict[str, Any]] = []
    city_statuses: list[tuple[str, str]] = []

    for city in CITY_GRID_POINTS:
        city_dir = RAW_DIR / city
        print(f"\n[{city.upper()}]")

        netcdf_files = sorted(city_dir.glob("*.nc")) if city_dir.is_dir() else []
        if not netcdf_files:
            print("  FAIL: No extracted .nc files found")
            for parameter in EXPECTED_PARAMETERS:
                all_rows.append({
                    "city": city,
                    "parameter": parameter,
                    "parameter_label": PARAMETER_LABELS[parameter],
                    "filename": "",
                    "data_variables": "",
                    "units": "",
                    "records": 0,
                    "expected_records": EXPECTED_HOURS,
                    "first_timestamp_utc": "",
                    "last_timestamp_utc": "",
                    "duplicate_timestamps": "",
                    "missing_expected_timestamps": "",
                    "latitude": np.nan,
                    "expected_latitude": CITY_GRID_POINTS[city][0],
                    "longitude": np.nan,
                    "expected_longitude": CITY_GRID_POINTS[city][1],
                    "missing_values": "",
                    "negative_values": "",
                    "minimum": np.nan,
                    "maximum": np.nan,
                    "timestamp_check": "FAIL",
                    "coordinate_check": "FAIL",
                    "status": "FAIL",
                    "details": "No extracted NetCDF files found for this city",
                })
            city_statuses.append((city, "FAIL"))
            continue

        file_rows = [inspect_file(city, path) for path in netcdf_files]
        for row in file_rows:
            all_rows.append(row)
            print(
                f"  {row['parameter_label']}: {row['status']} | "
                f"{row['records']}/{EXPECTED_HOURS} records | "
                f"units={row['units']} | {row['filename']}"
            )
            if row["details"] != "All checks passed":
                print(f"    Details: {row['details']}")

        city_errors: list[str] = []
        if len(netcdf_files) != 2:
            city_errors.append(
                f"Expected exactly 2 extracted NetCDF files; found {len(netcdf_files)}"
            )
        if any(row["status"] == "FAIL" for row in file_rows):
            city_errors.append("At least one NetCDF file failed validation")
        for parameter in EXPECTED_PARAMETERS:
            matches = [r for r in file_rows if r["parameter"] == parameter]
            if len(matches) != 1:
                city_errors.append(
                    f"Expected exactly one {parameter} file; found {len(matches)}"
                )
            elif matches[0]["status"] == "FAIL":
                city_errors.append(f"{parameter} validation failed")

        if city_errors:
            city_status = "FAIL"
            print("  CITY RESULT: FAIL — " + "; ".join(city_errors))
        elif any(r["status"] == "WARNING" for r in file_rows):
            city_status = "WARNING"
            print("  CITY RESULT: WARNING — review warnings above")
        else:
            city_status = "PASS"
            print("  CITY RESULT: PASS")

        city_statuses.append((city, city_status))

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report = pd.DataFrame(all_rows)
    report.to_csv(REPORT_PATH, index=False)

    print("\n" + "=" * 76)
    print("OVERALL VALIDATION SUMMARY")
    print("=" * 76)
    for city, status in city_statuses:
        print(f"{city.title():12s} {status}")

    passed = sum(status == "PASS" for _, status in city_statuses)
    warnings = sum(status == "WARNING" for _, status in city_statuses)
    failed = sum(status == "FAIL" for _, status in city_statuses)

    print(f"\nCities passed:   {passed}/9")
    print(f"Cities warnings: {warnings}/9")
    print(f"Cities failed:   {failed}/9")
    print(f"\nDetailed report: {REPORT_PATH}")

    if failed:
        raise SystemExit(1)

    print("\nAll nine cities passed the required file, timestamp and coordinate checks.")


if __name__ == "__main__":
    main()
