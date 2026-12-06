
#!/usr/bin/env python3
"""
Download 2023 hourly ERA5-Land precipitation and snowfall
for all nine European study locations.

Dataset:
    reanalysis-era5-land-timeseries

Variables:
    total_precipitation
    snowfall

Download strategy:
    - One API request per city.
    - Both variables requested together.
    - Requests executed sequentially.
    - 120-second pause between successive requests.
    - Original downloaded ZIP archives retained.
    - NetCDF files extracted into individual city folders.
    - Completed downloads skipped on subsequent runs.
    - Stop on the first API error; no automatic retries.
"""

from __future__ import annotations

import shutil
import sys
import time
import zipfile

from pathlib import Path, PurePosixPath

import cdsapi


# ============================================================
# 1. CONFIGURATION
# ============================================================

YEAR = 2023

DATASET = "reanalysis-era5-land-timeseries"

VARIABLES = [
    "total_precipitation",
    "snowfall",
]

REQUEST_INTERVAL_SECONDS = 120

# Feature directory
FEATURE_DIR = Path(__file__).resolve().parents[1]

# Raw data directory
RAW_DATA_DIR = FEATURE_DIR / "data" / "raw"

# Previously validated ERA5-Land grid coordinates.
# Format: (latitude, longitude)

CITY_GRID_POINTS = {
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


# ============================================================
# 2. OUTPUT AND EXTRACTION
# ============================================================

def get_archive_path(city: str) -> Path:
    """Return the expected ZIP path for a city."""

    return (
        RAW_DATA_DIR
        / city
        / f"{city}_era5land_precipitation_snowfall_{YEAR}.zip"
    )


def extract_netcdf_files(
    archive_path: Path,
    city_dir: Path,
) -> list[Path]:
    """
    Safely extract the NetCDF files from the CDS ZIP archive.

    Preserve the original filenames supplied by Copernicus.
    """

    if not zipfile.is_zipfile(archive_path):
        raise RuntimeError(
            f"Downloaded archive is not a valid ZIP file: {archive_path}"
        )

    extracted_files = []

    with zipfile.ZipFile(archive_path, "r") as archive:

        members = [
            item
            for item in archive.infolist()
            if not item.is_dir()
            and PurePosixPath(item.filename).suffix.lower() == ".nc"
        ]

        if len(members) < 2:
            raise RuntimeError(
                f"Expected two NetCDF group files for {city_dir.name}, "
                f"but found {len(members)}."
            )

        for member in members:

            relative_path = PurePosixPath(member.filename)

            # Prevent unsafe archive paths.
            if relative_path.is_absolute() or ".." in relative_path.parts:
                raise RuntimeError(
                    f"Unsafe path detected in archive: {member.filename}"
                )

            output_path = city_dir.joinpath(*relative_path.parts)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            with archive.open(member) as source:
                with output_path.open("wb") as destination:
                    shutil.copyfileobj(source, destination)

            if output_path.stat().st_size == 0:
                raise RuntimeError(
                    f"Extracted file is empty: {output_path}"
                )

            extracted_files.append(output_path)

    return extracted_files


# ============================================================
# 3. EXISTING DOWNLOAD CHECK
# ============================================================

def check_existing_download(city: str) -> bool:
    """
    Skip a city if its existing ZIP archive is valid.

    Re-extract its files if necessary.
    """

    archive_path = get_archive_path(city)
    city_dir = RAW_DATA_DIR / city

    if not archive_path.exists():
        return False

    if not zipfile.is_zipfile(archive_path):
        raise RuntimeError(
            f"Existing archive is invalid: {archive_path}. "
            "Inspect it before removing or replacing it."
        )

    files = extract_netcdf_files(archive_path, city_dir)

    print(f"SKIPPED: {city}")
    print(f"Existing archive: {archive_path}")

    for file in files:
        print(f"  Available: {file.name}")

    return True


# ============================================================
# 4. DOWNLOAD ONE CITY
# ============================================================

def download_city(
    client: cdsapi.Client,
    city: str,
    latitude: float,
    longitude: float,
) -> list[Path]:

    city_dir = RAW_DATA_DIR / city
    city_dir.mkdir(parents=True, exist_ok=True)

    archive_path = get_archive_path(city)

    temporary_path = archive_path.with_name(
        f".{archive_path.stem}.part.zip"
    )

    request = {
        "variable": VARIABLES,

        "location": {
            "longitude": longitude,
            "latitude": latitude,
        },

        "date": [
            f"{YEAR}-01-01/{YEAR}-12-31"
        ],

        "data_format": "netcdf",
    }

    print("\n" + "=" * 65)
    print(f"SUBMITTING REQUEST FOR: {city.upper()}")
    print("=" * 65)

    print(f"Latitude:  {latitude}")
    print(f"Longitude: {longitude}")
    print(f"Year:      {YEAR}")
    print(f"Variables: {', '.join(VARIABLES)}")

    if temporary_path.exists():
        temporary_path.unlink()

    try:

        # Submit one request and wait for its download to complete.
        client.retrieve(
            DATASET,
            request,
            str(temporary_path),
        )

        if not temporary_path.is_file():
            raise RuntimeError(
                f"CDS did not produce the expected archive for {city}."
            )

        if not zipfile.is_zipfile(temporary_path):
            raise RuntimeError(
                "Expected a ZIP archive containing the two NetCDF "
                f"group outputs, but received another format: "
                f"{temporary_path}"
            )

        # Preserve the successfully downloaded original archive.
        temporary_path.replace(archive_path)

        extracted_files = extract_netcdf_files(
            archive_path,
            city_dir,
        )

        print(f"\nSUCCESS: {city.upper()}")

        print(f"Archive: {archive_path}")

        for file in extracted_files:
            print(f"  Extracted: {file.name}")

        return extracted_files

    except Exception:
        if temporary_path.exists():
            temporary_path.unlink()

        raise


# ============================================================
# 5. MAIN DOWNLOAD SEQUENCE
# ============================================================

def main() -> None:

    print("\n" + "=" * 65)
    print("ERA5-LAND EUROPEAN RAINWATER DATA DOWNLOAD")
    print("=" * 65)

    print(f"Year: {YEAR}")
    print(f"Dataset: {DATASET}")
    print(f"Cities: {len(CITY_GRID_POINTS)}")
    print(f"Variables: {VARIABLES}")
    print(f"Request interval: {REQUEST_INTERVAL_SECONDS} seconds")

    print("\nRequests will be submitted sequentially.")
    print("No parallel downloads will be initiated.")

    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

    # Initialize the existing Copernicus credentials.
    client = cdsapi.Client()

    successful = []
    skipped = []
    failed_city = None

    requests_completed = 0

    cities = list(CITY_GRID_POINTS.items())

    for index, (city, coordinates) in enumerate(cities, start=1):

        latitude, longitude = coordinates

        print(
            f"\n[{index}/{len(cities)}] Processing {city.upper()}"
        )

        try:

            # Skip valid completed downloads.
            if check_existing_download(city):
                skipped.append(city)
                continue

            # Wait 120 seconds between actual API requests.
            if requests_completed > 0:

                print(
                    f"\nWaiting {REQUEST_INTERVAL_SECONDS} seconds "
                    "before submitting the next request..."
                )

                time.sleep(REQUEST_INTERVAL_SECONDS)

            download_city(
                client,
                city,
                latitude,
                longitude,
            )

            successful.append(city)
            requests_completed += 1

        except Exception as error:

            failed_city = city

            print("\n" + "!" * 65)
            print(f"DOWNLOAD FAILED: {city.upper()}")
            print(f"Error: {type(error).__name__}: {error}")
            print("!" * 65)

            print(
                "\nStopping to avoid repeatedly submitting a potentially "
                "invalid request. Review the error before restarting."
            )

            break

    # ========================================================
    # 6. FINAL SUMMARY
    # ========================================================

    print("\n" + "=" * 65)
    print("DOWNLOAD SUMMARY")
    print("=" * 65)

    print(f"Successfully downloaded: {len(successful)}")
    print(f"Already available:       {len(skipped)}")
    print(f"Failed city:             {failed_city or 'None'}")

    print("\nSuccessful cities:")
    for city in successful:
        print(f"  - {city}")

    print("\nSkipped cities:")
    for city in skipped:
        print(f"  - {city}")

    print(f"\nRaw data location: {RAW_DATA_DIR}")

    if failed_city:
        sys.exit(1)

    if len(successful) + len(skipped) == len(CITY_GRID_POINTS):
        print("\nALL NINE CITY DOWNLOADS ARE COMPLETE.")


if __name__ == "__main__":
    main()
