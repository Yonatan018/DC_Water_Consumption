#!/usr/bin/env python3
"""Read-only diagnostics for negative ERA5-Land precipitation/snowfall values."""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd
import xarray as xr

YEAR = 2023
FEATURE_DIR = Path(__file__).resolve().parents[1]
# This file is intended to be copied into features/rainwater_harvesting/src.
RAW_DIR = FEATURE_DIR / "data" / "raw"
REPORT_DIR = FEATURE_DIR / "results" / "tables"
REPORT_PATH = REPORT_DIR / f"negative_value_diagnostics_{YEAR}.csv"

CITIES = [
    "amsterdam", "brussels", "dublin", "frankfurt", "helsinki",
    "milan", "paris", "sofia", "vienna",
]
TIME_NAMES = ("time", "valid_time", "datetime", "timestamp")


def find_time_name(ds: xr.Dataset) -> str | None:
    for name in TIME_NAMES:
        if name in ds.coords:
            return name
    return None


def classify_file(path: Path) -> str:
    name = path.name.lower()
    if "snow" in name:
        return "snowfall"
    if "precipitation" in name:
        return "total_precipitation"
    return "unknown"


def analyse_file(city: str, path: Path) -> dict:
    parameter = classify_file(path)
    row = {
        "city": city,
        "parameter": parameter,
        "filename": path.name,
        "variable_name": "",
        "units": "",
        "record_count": 0,
        "negative_count": 0,
        "negative_percent": np.nan,
        "minimum_all_values_m": np.nan,
        "most_negative_mm": np.nan,
        "median_negative_magnitude_mm": np.nan,
        "p95_negative_magnitude_mm": np.nan,
        "largest_negative_magnitude_mm": np.nan,
        "most_negative_timestamp_utc": "",
        "sample_negative_values_mm_and_utc": "",
        "status": "NOT_CHECKED",
        "details": "",
    }

    try:
        with xr.open_dataset(path) as ds:
            if not ds.data_vars:
                raise ValueError("No data variables found")
            variable_name = next(iter(ds.data_vars))
            da = ds[variable_name]
            units = str(da.attrs.get("units", "not specified"))
            row["variable_name"] = variable_name
            row["units"] = units

            values = np.asarray(da.values, dtype=np.float64).reshape(-1)
            finite_mask = np.isfinite(values)
            finite = values[finite_mask]
            row["record_count"] = int(values.size)
            if finite.size == 0:
                raise ValueError("No finite values found")
            row["minimum_all_values_m"] = float(np.min(finite))

            # Both downloaded variables are expected in metres of water equivalent.
            normalized_units = units.strip().lower().replace("_", " ")
            accepted = {"m", "metre", "metres", "meter", "meters",
                        "m of water equivalent", "m water equivalent"}
            if normalized_units not in accepted:
                raise ValueError(f"Cannot convert units '{units}' to mm safely")

            negative_mask = finite < 0
            negatives_m = finite[negative_mask]
            row["negative_count"] = int(negatives_m.size)
            row["negative_percent"] = (
                100.0 * negatives_m.size / finite.size if finite.size else np.nan
            )

            if negatives_m.size:
                # Negative depths are converted to mm for easier interpretation.
                negative_magnitudes_mm = np.abs(negatives_m) * 1000.0
                row["most_negative_mm"] = float(np.min(negatives_m) * 1000.0)
                row["median_negative_magnitude_mm"] = float(np.median(negative_magnitudes_mm))
                row["p95_negative_magnitude_mm"] = float(np.percentile(negative_magnitudes_mm, 95))
                row["largest_negative_magnitude_mm"] = float(np.max(negative_magnitudes_mm))

                time_name = find_time_name(ds)
                if time_name and ds[time_name].size == values.size:
                    times = pd.to_datetime(np.asarray(ds[time_name].values).reshape(-1), errors="coerce", utc=True)
                    valid_indices = np.flatnonzero(finite_mask)
                    neg_indices = valid_indices[values[valid_indices] < 0]
                    most_negative_index = int(neg_indices[np.argmin(values[neg_indices])])
                    row["most_negative_timestamp_utc"] = str(times[most_negative_index])
                    # Show up to five most negative values with their timestamps.
                    worst_indices = neg_indices[np.argsort(values[neg_indices])[:5]]
                    samples = [
                        f"{times[int(i)]}: {values[int(i)] * 1000.0:.8g} mm"
                        for i in worst_indices
                    ]
                    row["sample_negative_values_mm_and_utc"] = " | ".join(samples)

            row["status"] = "OK" if negatives_m.size == 0 else "NEGATIVES_FOUND"
            row["details"] = "Read-only inspection; no values were clipped or changed."
    except Exception as exc:
        row["status"] = "ERROR"
        row["details"] = f"{type(exc).__name__}: {exc}"

    return row


def main() -> None:
    if not RAW_DIR.is_dir():
        raise FileNotFoundError(f"Raw data folder not found: {RAW_DIR}")

    rows = []
    print("\n" + "=" * 78)
    print(f"NEGATIVE VALUE DIAGNOSTICS — ERA5-LAND {YEAR}")
    print("=" * 78)
    print("This script only reads source NetCDF files. It does not modify them.\n")

    for city in CITIES:
        city_dir = RAW_DIR / city
        files = sorted(city_dir.glob("*.nc")) if city_dir.is_dir() else []
        if not files:
            print(f"{city.title():12s} ERROR: no NetCDF files found")
            continue

        for path in files:
            row = analyse_file(city, path)
            rows.append(row)
            print(f"{city.title():12s} {row['parameter']:20s} "
                  f"negative={row['negative_count']:4d}/{row['record_count']} "
                  f"({row['negative_percent']:.3f}%) "
                  f"most_negative={row['most_negative_mm']:.8g} mm "
                  f"median_magnitude={row['median_negative_magnitude_mm']:.8g} mm "
                  f"p95_magnitude={row['p95_negative_magnitude_mm']:.8g} mm "
                  f"status={row['status']}")
            if row["sample_negative_values_mm_and_utc"]:
                print("    Worst samples: " + row["sample_negative_values_mm_and_utc"])
            if row["details"].startswith(("ValueError", "OSError", "KeyError")):
                print("    Details: " + row["details"])

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(REPORT_PATH, index=False)
    print("\nDetailed diagnostic report:")
    print(REPORT_PATH)
    print("\nNo input NetCDF files were changed.")

    if any(row["status"] == "ERROR" for row in rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
