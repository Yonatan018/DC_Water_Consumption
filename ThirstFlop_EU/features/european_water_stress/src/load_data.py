from pathlib import Path
import sys

import pandas as pd

# Resolve the feature directory and load its configuration.
FEATURE_DIR = Path(__file__).resolve().parents[1]

if str(FEATURE_DIR) not in sys.path:
    sys.path.insert(0, str(FEATURE_DIR))

import config as cfg


ANNUAL_NUMERIC_COLUMNS = [
    "IT_energy_full_year_kwh",
    "direct_wue_valid_hours",
    "direct_wue_out_of_domain_hours",
    "direct_wue_hour_coverage_pct",
    "direct_water_supported_hours_l",
    "indirect_water_full_year_l",
    "indirect_water_supported_hours_l",
    "total_water_supported_hours_l",
    "PUE",
    "EWIF_l_per_kwh",
]

MONTHLY_NUMERIC_COLUMNS = [
    "month_number",
    "interval_count",
    "direct_wue_valid_hours",
    "direct_water_supported_hours_l",
    "indirect_water_full_month_l",
    "total_water_supported_hours_l",
    "direct_wue_coverage_pct",
]

WEI_NUMERIC_COLUMNS = [
    "annual_wei_2023_pct",
    "peak_seasonal_wei_2023_pct",
]


def validate_unique_keys(df, columns, label):
    duplicates = df[df.duplicated(subset=columns, keep=False)]

    if not duplicates.empty:
        raise ValueError(
            f"{label} contains duplicate keys:\n"
            f"{duplicates[columns].to_string(index=False)}"
        )


def convert_numeric_columns(df, columns, label):
    for column in columns:
        if column not in df.columns:
            raise ValueError(f"{label} is missing required column: {column}")

        df[column] = pd.to_numeric(df[column], errors="raise")

        if df[column].isna().any():
            raise ValueError(f"{label}.{column} contains missing values.")


def load_and_validate_inputs():
    print("Loading EWSCA input datasets...")

    annual = pd.read_csv(cfg.ANNUAL_INPUT)
    monthly = pd.read_csv(cfg.MONTHLY_INPUT)
    wei = pd.read_csv(cfg.WEI_INPUT)

    # Basic row-count checks.
    if len(annual) != len(cfg.EXPECTED_CITIES):
        raise ValueError(
            f"Expected {len(cfg.EXPECTED_CITIES)} annual records; "
            f"found {len(annual)}."
        )

    if len(monthly) != len(cfg.EXPECTED_CITIES) * 12:
        raise ValueError(
            f"Expected {len(cfg.EXPECTED_CITIES) * 12} monthly records; "
            f"found {len(monthly)}."
        )

    if len(wei) != len(cfg.EXPECTED_CITIES):
        raise ValueError(
            f"Expected {len(cfg.EXPECTED_CITIES)} WEI records; "
            f"found {len(wei)}."
        )

    # Validate the annual simulation year.
    annual["year"] = pd.to_numeric(annual["year"], errors="raise")

    if not (annual["year"] == cfg.TARGET_YEAR).all():
        raise ValueError(
            f"Annual results must all belong to {cfg.TARGET_YEAR}."
        )

    # Validate city coverage.
    expected_cities = set(cfg.EXPECTED_CITIES)

    if set(annual["location"]) != expected_cities:
        raise ValueError("Annual simulation city list does not match config.")

    if set(monthly["city"]) != expected_cities:
        raise ValueError("Monthly simulation city list does not match config.")

    if set(wei["city"]) != expected_cities:
        raise ValueError("WEI city list does not match config.")

    # Validate uniqueness before joining.
    validate_unique_keys(
        annual, ["location", "country"], "Annual dataset"
    )

    validate_unique_keys(
        monthly, ["city", "country", "month_number"], "Monthly dataset"
    )

    validate_unique_keys(
        wei, ["city", "country"], "WEI dataset"
    )

    # Convert numerical fields.
    convert_numeric_columns(
        annual, ANNUAL_NUMERIC_COLUMNS, "Annual dataset"
    )

    convert_numeric_columns(
        monthly, MONTHLY_NUMERIC_COLUMNS, "Monthly dataset"
    )

    convert_numeric_columns(
        wei, WEI_NUMERIC_COLUMNS, "WEI dataset"
    )

    # Validate WEI metadata.
    valid_statuses = {"Reported", "Estimated"}

    if not set(wei["annual_observation_status"]).issubset(valid_statuses):
        raise ValueError("Unexpected annual WEI observation status.")

    if not set(wei["peak_quarter"]).issubset({"Q1", "Q2", "Q3", "Q4"}):
        raise ValueError("Invalid peak seasonal quarter.")

    if not (wei["geographical_level"] == "Country").all():
        raise ValueError("Expected country-level WEI observations.")

    for column in WEI_NUMERIC_COLUMNS:
        if not wei[column].between(0, 100).all():
            raise ValueError(f"WEI values in {column} must be between 0 and 100.")

    return annual, monthly, wei


def build_context_datasets(annual, monthly, wei):
    # Standardise the annual location column for joining.
    annual = annual.rename(columns={"location": "city"})

    # Annual one-to-one country context join.
    annual_context = annual.merge(
        wei,
        on=["city", "country"],
        how="left",
        validate="one_to_one",
        indicator=True,
    )

    if not (annual_context["_merge"] == "both").all():
        raise ValueError("Some annual records have no matching WEI record.")

    annual_context = annual_context.drop(columns=["_merge"])

    # Monthly many-to-one context join.
    wei_context_columns = [
        "city",
        "country",
        "annual_wei_2023_pct",
        "annual_source",
        "annual_observation_status",
        "peak_seasonal_wei_2023_pct",
        "peak_quarter",
        "seasonal_source",
        "geographical_level",
    ]

    monthly_context = monthly.merge(
        wei[wei_context_columns],
        on=["city", "country"],
        how="left",
        validate="many_to_one",
        indicator=True,
    )

    if not (monthly_context["_merge"] == "both").all():
        raise ValueError("Some monthly records have no matching WEI record.")

    monthly_context = monthly_context.drop(columns=["_merge"])

    # Check that every city has all 12 months and 8,760 intervals.
    for city in cfg.EXPECTED_CITIES:
        city_data = monthly_context[
            monthly_context["city"] == city
        ]

        months = sorted(city_data["month_number"].astype(int).tolist())

        if months != list(range(1, 13)):
            raise ValueError(f"{city} does not have exactly months 1-12.")

        if city_data["interval_count"].sum() != 8760:
            raise ValueError(f"{city} does not have 8,760 hourly intervals.")

    return annual_context, monthly_context


def main():
    annual, monthly, wei = load_and_validate_inputs()

    annual_context, monthly_context = build_context_datasets(
        annual, monthly, wei
    )

    # Create output directory.
    cfg.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    annual_output = (
        cfg.PROCESSED_DIR / "annual_country_context_2023.csv"
    )

    monthly_output = (
        cfg.PROCESSED_DIR / "monthly_country_context_2023.csv"
    )

    annual_context.to_csv(annual_output, index=False)
    monthly_context.to_csv(monthly_output, index=False)

    print("\nEWSCA DATA PREPARATION PASSED")
    print("--------------------------------")
    print(f"Annual context records: {len(annual_context)}")
    print(f"Monthly context records: {len(monthly_context)}")
    print(f"Countries: {annual_context['country'].nunique()}")
    print(f"Annual output: {annual_output}")
    print(f"Monthly output: {monthly_output}")

    print("\nANNUAL COUNTRY CONTEXT")
    print(
        annual_context[
            [
                "city",
                "country",
                "annual_wei_2023_pct",
                "annual_observation_status",
                "peak_seasonal_wei_2023_pct",
                "peak_quarter",
                "direct_wue_hour_coverage_pct",
            ]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
