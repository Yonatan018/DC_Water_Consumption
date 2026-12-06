from pathlib import Path
import math
import sys

import pandas as pd

# Load the independent EWSCA configuration.
FEATURE_DIR = Path(__file__).resolve().parents[1]

if str(FEATURE_DIR) not in sys.path:
    sys.path.insert(0, str(FEATURE_DIR))

import config as cfg


def classify_wei(value):
    """
    Descriptive WEI+ context based on the EEA reference levels.
    These are contextual labels, not a water-consumption multiplier.
    """
    if value >= 40:
        return "Severe scarcity signal (>=40%)"
    if value > 20:
        return "Water scarcity signal (>20%)"
    return "Below 20% reference level"


def load_processed_data():
    annual_file = (
        cfg.PROCESSED_DIR / "annual_country_context_2023.csv"
    )
    monthly_file = (
        cfg.PROCESSED_DIR / "monthly_country_context_2023.csv"
    )

    if not annual_file.exists() or not monthly_file.exists():
        raise FileNotFoundError(
            "Processed datasets are missing. Run src/load_data.py first."
        )

    annual = pd.read_csv(annual_file)
    monthly = pd.read_csv(monthly_file)

    return annual, monthly


def validate_monthly_annual_reconciliation(annual, monthly):
    """
    Verify that monthly sums reproduce the corresponding annual
    water quantities. This does not mix full-period and
    supported-hour quantities.
    """
    monthly_sums = (
        monthly.groupby(["city", "country"], as_index=False)
        .agg(
            monthly_direct_water_l=(
                "direct_water_supported_hours_l", "sum"
            ),
            monthly_indirect_full_water_l=(
                "indirect_water_full_month_l", "sum"
            ),
            monthly_total_supported_water_l=(
                "total_water_supported_hours_l", "sum"
            ),
        )
    )

    check = annual.merge(
        monthly_sums,
        on=["city", "country"],
        how="left",
        validate="one_to_one",
    )

    comparisons = [
        (
            "direct_water_supported_hours_l",
            "monthly_direct_water_l",
        ),
        (
            "indirect_water_full_year_l",
            "monthly_indirect_full_water_l",
        ),
        (
            "total_water_supported_hours_l",
            "monthly_total_supported_water_l",
        ),
    ]

    for _, row in check.iterrows():
        for annual_col, monthly_col in comparisons:
            annual_value = float(row[annual_col])
            monthly_value = float(row[monthly_col])

            if not math.isclose(
                annual_value,
                monthly_value,
                rel_tol=1e-7,
                abs_tol=1e-5,
            ):
                raise ValueError(
                    f"Monthly/annual reconciliation failed for "
                    f"{row['city']} ({annual_col}): "
                    f"annual={annual_value}, monthly sum={monthly_value}"
                )

    print("Monthly-to-annual water reconciliation passed.")


def build_annual_analysis(annual):
    result = annual.copy()

    result["annual_wei_context"] = (
        result["annual_wei_2023_pct"].apply(classify_wei)
    )

    result["peak_seasonal_wei_context"] = (
        result["peak_seasonal_wei_2023_pct"].apply(classify_wei)
    )

    result = result.rename(
        columns={
            "direct_water_supported_hours_l":
                "direct_water_supported_annual_l",
            "indirect_water_full_year_l":
                "indirect_water_full_year_l",
            "indirect_water_supported_hours_l":
                "indirect_water_supported_hours_annual_l",
            "total_water_supported_hours_l":
                "total_water_supported_hours_annual_l",
            "direct_wue_hour_coverage_pct":
                "direct_wue_coverage_annual_pct",
        }
    )

    columns = [
        "city",
        "country",
        "year",
        "annual_wei_2023_pct",
        "annual_observation_status",
        "annual_wei_context",
        "peak_seasonal_wei_2023_pct",
        "peak_quarter",
        "peak_seasonal_wei_context",
        "IT_energy_full_year_kwh",
        "direct_water_supported_annual_l",
        "indirect_water_full_year_l",
        "indirect_water_supported_hours_annual_l",
        "total_water_supported_hours_annual_l",
        "direct_wue_coverage_annual_pct",
        "PUE",
        "EWIF_l_per_kwh",
    ]

    return result[columns].sort_values("city").reset_index(drop=True)


def build_quarterly_analysis(monthly):
    data = monthly.copy()

    data["month_number"] = data["month_number"].astype(int)
    data["quarter_number"] = ((data["month_number"] - 1) // 3) + 1
    data["quarter"] = "Q" + data["quarter_number"].astype(str)

    quarterly = (
        data.groupby(
            ["city", "country", "quarter_number", "quarter"],
            as_index=False,
        )
        .agg(
            interval_count=("interval_count", "sum"),
            direct_wue_valid_hours=("direct_wue_valid_hours", "sum"),
            direct_water_supported_quarter_l=(
                "direct_water_supported_hours_l", "sum"
            ),
            indirect_water_full_quarter_l=(
                "indirect_water_full_month_l", "sum"
            ),
            total_water_supported_hours_quarter_l=(
                "total_water_supported_hours_l", "sum"
            ),
        )
    )

    quarterly["direct_wue_coverage_quarter_pct"] = (
        quarterly["direct_wue_valid_hours"]
        / quarterly["interval_count"]
        * 100
    )

    return quarterly.sort_values(
        ["city", "quarter_number"]
    ).reset_index(drop=True)


def build_peak_season_analysis(annual, quarterly):
    peak_reference = annual[
        [
            "city",
            "country",
            "peak_quarter",
            "peak_seasonal_wei_2023_pct",
            "annual_wei_2023_pct",
            "annual_observation_status",
        ]
    ].copy()

    peak = peak_reference.merge(
        quarterly,
        left_on=["city", "country", "peak_quarter"],
        right_on=["city", "country", "quarter"],
        how="left",
        validate="one_to_one",
    )

    if peak["interval_count"].isna().any():
        raise ValueError(
            "Some countries could not be matched to their peak quarter."
        )

    peak["peak_seasonal_wei_context"] = (
        peak["peak_seasonal_wei_2023_pct"].apply(classify_wei)
    )

    columns = [
        "city",
        "country",
        "annual_wei_2023_pct",
        "annual_observation_status",
        "peak_quarter",
        "peak_seasonal_wei_2023_pct",
        "peak_seasonal_wei_context",
        "interval_count",
        "direct_wue_valid_hours",
        "direct_wue_coverage_quarter_pct",
        "direct_water_supported_quarter_l",
        "indirect_water_full_quarter_l",
        "total_water_supported_hours_quarter_l",
    ]

    return peak[columns].sort_values("city").reset_index(drop=True)


def build_monthly_analysis(monthly, annual):
    result = monthly.copy()

    result["month_number"] = result["month_number"].astype(int)
    result["quarter_number"] = ((result["month_number"] - 1) // 3) + 1
    result["quarter"] = "Q" + result["quarter_number"].astype(str)

    # peak_quarter is already present in the monthly dataset
    # from the WEI+ join performed in load_data.py.
    if "peak_quarter" not in result.columns:
        raise ValueError(
            "peak_quarter is missing from the monthly context dataset."
        )

    # Verify that the peak-quarter information agrees with
    # the annual country dataset.
    peak_reference = annual[
        ["city", "country", "peak_quarter"]
    ].drop_duplicates()

    result = result.merge(
        peak_reference,
        on=["city", "country"],
        how="left",
        validate="many_to_one",
        suffixes=("", "_annual"),
    )

    if result["peak_quarter_annual"].isna().any():
        raise ValueError("Some monthly records have no annual peak quarter.")

    if not (
        result["peak_quarter"] == result["peak_quarter_annual"]
    ).all():
        raise ValueError(
            "Peak-quarter values differ between monthly and annual datasets."
        )

    result = result.drop(columns=["peak_quarter_annual"])

    result["is_peak_wei_quarter"] = (
        result["quarter"] == result["peak_quarter"]
    )

    return result.sort_values(
        ["city", "month_number"]
    ).reset_index(drop=True)


def main():
    annual, monthly = load_processed_data()

    validate_monthly_annual_reconciliation(annual, monthly)

    annual_analysis = build_annual_analysis(annual)
    quarterly_analysis = build_quarterly_analysis(monthly)
    peak_analysis = build_peak_season_analysis(
        annual, quarterly_analysis
    )
    monthly_analysis = build_monthly_analysis(monthly, annual)

    # Save the analysis tables independently of the original pipeline.
    cfg.TABLES_DIR.mkdir(parents=True, exist_ok=True)
    cfg.PROCESSED_DIR.mkdir(parents=True, exist_ok=True)

    outputs = {
        cfg.TABLES_DIR / "annual_country_analysis_2023.csv":
            annual_analysis,
        cfg.TABLES_DIR / "peak_season_country_analysis_2023.csv":
            peak_analysis,
        cfg.TABLES_DIR / "quarterly_country_water_2023.csv":
            quarterly_analysis,
        cfg.PROCESSED_DIR / "monthly_country_analysis_2023.csv":
            monthly_analysis,
    }

    for output_path, dataframe in outputs.items():
        dataframe.to_csv(output_path, index=False)
        print(f"Saved: {output_path} ({len(dataframe)} rows)")

    print("\nEWSCA ANALYSIS PREPARATION PASSED")
    print("-----------------------------------")
    print(f"Annual country records: {len(annual_analysis)}")
    print(f"Peak-season records: {len(peak_analysis)}")
    print(f"Quarterly records: {len(quarterly_analysis)}")
    print(f"Monthly records: {len(monthly_analysis)}")

    print("\nANNUAL WEI+ AND WATER CONTEXT")
    print(
        annual_analysis[
            [
                "city",
                "annual_wei_2023_pct",
                "annual_wei_context",
                "direct_water_supported_annual_l",
                "indirect_water_full_year_l",
                "direct_wue_coverage_annual_pct",
            ]
        ].to_string(index=False)
    )

    print("\nPEAK-SEASON CONTEXT")
    print(
        peak_analysis[
            [
                "city",
                "peak_quarter",
                "peak_seasonal_wei_2023_pct",
                "direct_water_supported_quarter_l",
                "direct_wue_coverage_quarter_pct",
            ]
        ].to_string(index=False)
    )


if __name__ == "__main__":
    main()
