#!/usr/bin/env python3
"""Download the 2024-01-01 boundary day for nine ERA5-Land city time series.

Why this is needed:
    In the Copernicus ERA5-Land time-series product, de-accumulated values
    timestamped 00:00 represent the preceding hour (23:00-00:00). The existing
    2023 request therefore needs the 2024-01-01 00:00 record to complete the
    final 2023 hourly interval. This script downloads that boundary day and
    preserves the resulting original ZIP/NetCDF files separately.

The processor will use only the 2024-01-01 00:00 record from each boundary
file, not the remaining 23 values.
"""

from __future__ import annotations

import shutil
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath

import cdsapi


YEAR_BOUNDARY = "2024-01-01"
DATASET = "reanalysis-era5-land-timeseries"
VARIABLES = ["total_precipitation", "snowfall"]
REQUEST_INTERVAL_SECONDS = 120

FEATURE_DIR = Path(__file__).resolve().parents[1]
RAW_DIR = FEATURE_DIR / "data" / "raw"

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


def extract_netcdf_files(archive_path: Path, destination_dir: Path) -> list[Path]:
    if not zipfile.is_zipfile(archive_path):
        raise RuntimeError(f"Not a valid ZIP archive: {archive_path}")

    extracted: list[Path] = []
    with zipfile.ZipFile(archive_path, "r") as archive:
        members = [
            info for info in archive.infolist()
            if not info.is_dir()
            and PurePosixPath(info.filename).suffix.lower() == ".nc"
        ]
        if len(members) < 2:
            raise RuntimeError(
                f"Expected at least two NetCDF group files, found {len(members)}"
            )

        for member in members:
            relative = PurePosixPath(member.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise RuntimeError(f"Unsafe path in ZIP archive: {member.filename}")

            output_path = destination_dir.joinpath(*relative.parts)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as source, output_path.open("wb") as target:
                shutil.copyfileobj(source, target)
            if output_path.stat().st_size == 0:
                raise RuntimeError(f"Extracted file is empty: {output_path}")
            extracted.append(output_path)

    return extracted


def download_city(client: cdsapi.Client, city: str, lat: float, lon: float) -> None:
    boundary_dir = RAW_DIR / city / "boundary_2024-01-01"
    boundary_dir.mkdir(parents=True, exist_ok=True)

    archive_path = boundary_dir / f"{city}_era5land_boundary_2024-01-01.zip"
    temporary_path = boundary_dir / f".{city}_era5land_boundary_2024-01-01.part.zip"

    if archive_path.exists():
        if not zipfile.is_zipfile(archive_path):
            raise RuntimeError(
                f"Existing boundary archive is invalid; inspect before replacing: {archive_path}"
            )
        extracted = extract_netcdf_files(archive_path, boundary_dir)
        print(f"SKIP {city}: boundary archive already exists ({len(extracted)} NetCDF files)")
        return

    request = {
        "variable": VARIABLES,
        "location": {"longitude": lon, "latitude": lat},
        "date": [f"{YEAR_BOUNDARY}/{YEAR_BOUNDARY}"],
        "data_format": "netcdf",
    }

    if temporary_path.exists():
        temporary_path.unlink()

    print(f"\nSubmitting boundary request: {city.upper()} ({lat}, {lon})")
    client.retrieve(DATASET, request, str(temporary_path))

    if not temporary_path.is_file() or not zipfile.is_zipfile(temporary_path):
        if temporary_path.exists():
            temporary_path.unlink()
        raise RuntimeError(f"CDS did not return a valid ZIP archive for {city}")

    temporary_path.replace(archive_path)
    extracted = extract_netcdf_files(archive_path, boundary_dir)

    print(f"SUCCESS {city}: {archive_path}")
    for path in extracted:
        print(f"  Extracted: {path.name}")


def main() -> None:
    print("\n" + "=" * 76)
    print("ERA5-LAND 2024 CALENDAR-BOUNDARY DOWNLOAD")
    print("=" * 76)
    print("One request per city; both variables; requests are sequential.")
    print(f"Pause between requests: {REQUEST_INTERVAL_SECONDS} seconds")
    print("The processor will use only the 2024-01-01 00:00 value.")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    client = cdsapi.Client()

    successful_or_skipped = 0
    failed: list[tuple[str, str]] = []
    requests_submitted = 0

    cities = list(CITY_GRID_POINTS.items())
    for index, (city, (lat, lon)) in enumerate(cities, start=1):
        print(f"\n[{index}/{len(cities)}] {city.upper()}")

        boundary_dir = RAW_DIR / city / "boundary_2024-01-01"
        archive_path = boundary_dir / f"{city}_era5land_boundary_2024-01-01.zip"
        if archive_path.exists():
            try:
                if not zipfile.is_zipfile(archive_path):
                    raise RuntimeError(f"Existing archive is invalid: {archive_path}")
                extracted = extract_netcdf_files(archive_path, boundary_dir)
                print(f"SKIP {city}: existing boundary archive ({len(extracted)} NetCDF files)")
                successful_or_skipped += 1
                continue
            except Exception as exc:
                failed.append((city, f"{type(exc).__name__}: {exc}"))
                print(f"FAIL {city}: {exc}")
                break

        if requests_submitted:
            print(f"Waiting {REQUEST_INTERVAL_SECONDS} seconds before next request...")
            time.sleep(REQUEST_INTERVAL_SECONDS)

        try:
            download_city(client, city, lat, lon)
            successful_or_skipped += 1
            requests_submitted += 1
        except Exception as exc:
            failed.append((city, f"{type(exc).__name__}: {exc}"))
            print(f"FAIL {city}: {exc}")
            print("Stopping. Review the error before restarting.")
            break

    print("\n" + "=" * 76)
    print("BOUNDARY DOWNLOAD SUMMARY")
    print("=" * 76)
    print(f"Cities available: {successful_or_skipped}/{len(CITY_GRID_POINTS)}")
    print(f"New API requests submitted: {requests_submitted}")
    print(f"Failures: {len(failed)}")
    for city, error in failed:
        print(f"  {city}: {error}")
    print(f"Boundary folders: {RAW_DIR}/<city>/boundary_2024-01-01/")

    if failed or successful_or_skipped != len(CITY_GRID_POINTS):
        sys.exit(1)
    print("\nALL NINE CALENDAR-BOUNDARY DOWNLOADS ARE AVAILABLE.")


if __name__ == "__main__":
    main()
