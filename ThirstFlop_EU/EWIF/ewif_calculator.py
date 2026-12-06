"""Calculate annual country-level EWIF from Ember yearly generation data.

Method:
    EWIF(country, year) = sum_s(generation_s * EWF_s) / total_generation

The EWF coefficients are the values selected for the project:
    Nuclear 2.60, Wind 0.00, Hydro 17.00, Solar 0.06,
    Bioenergy 1.14, Gas 1.02, Coal 1.51,
    Other fossil 1.79, Other renewables 5.80 (all L/kWh).

Production-mix boundary:
    - Excludes net imports (and does not attribute imported electricity).
    - Uses Onshore wind + Offshore wind for Wind.
    - Uses Ember's aggregate "Coal" row ONCE for hard coal + lignite.
    - Does not add overlapping aggregates such as Wind, Renewables, Fossil,
      Clean, Total generation, Thermal, or Hard coal to the source numerator.
"""

from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pandas as pd

SOURCE_EWF = {
    "Nuclear": 2.60,
    "Wind": 0.00,
    "Hydro": 17.00,
    "Solar": 0.06,
    "Bioenergy": 1.14,
    "Gas": 1.02,
    "Coal": 1.51,
    "Other fossil": 1.79,
    "Other renewables": 5.80,
}

# All 14 countries covered by the project's EWIF dataset.
# The five additional countries are included in this EWIF calculation only;
# this does not add their cities to water_pipeline.py.
DEFAULT_COUNTRIES = [
    "Austria",
    "Belgium",
    "Bulgaria",
    "Finland",
    "France",
    "Germany",
    "Ireland",
    "Italy",
    "Netherlands",
    "Luxembourg",
    "Poland",
    "Portugal",
    "Spain",
    "Sweden",
]

INDIVIDUAL_SOURCE_NAMES = [
    "Solar",
    "Hydro",
    "Bioenergy",
    "Other renewables",
    "Nuclear",
    "Gas",
    "Other fossil",
]


def _as_bool(series: pd.Series) -> pd.Series:
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False)
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .isin({"true", "1", "yes", "y"})
    )


def calculate_country_ewif(
    generation_csv: str | Path,
    year: int = 2023,
    countries: Iterable[str] = DEFAULT_COUNTRIES,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (country_summary, source_detail) for a selected year."""
    generation_csv = Path(generation_csv)
    if not generation_csv.is_file():
        raise FileNotFoundError(f"Electricity-generation CSV not found: {generation_csv}")

    raw = pd.read_csv(generation_csv)
    required = {
        "Area",
        "Year",
        "Electricity source",
        "Is aggregated source",
        "Generation (TWh)",
    }
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError(f"CSV is missing required columns: {sorted(missing)}")

    raw["Year"] = pd.to_numeric(raw["Year"], errors="coerce")
    raw["Generation (TWh)"] = pd.to_numeric(raw["Generation (TWh)"], errors="coerce")
    if raw["Generation (TWh)"].isna().any():
        raise ValueError("Generation (TWh) contains missing or non-numeric values.")
    raw["Is aggregated source"] = _as_bool(raw["Is aggregated source"])

    selected = raw.loc[raw["Year"].eq(year)].copy()
    if selected.empty:
        raise ValueError(f"No electricity-generation records found for year {year}.")

    summaries: list[dict] = []
    details: list[dict] = []

    for country in countries:
        country_rows = selected.loc[selected["Area"].eq(country)].copy()
        if country_rows.empty:
            raise ValueError(f"No {year} records found for country: {country}")

        individual = country_rows.loc[~country_rows["Is aggregated source"]]
        aggregated = country_rows.loc[country_rows["Is aggregated source"]]

        source_generation: dict[str, float] = {}

        # Fuel categories that are already at the required level of detail.
        for source in INDIVIDUAL_SOURCE_NAMES:
            values = individual.loc[
                individual["Electricity source"].eq(source), "Generation (TWh)"
            ]
            if len(values) != 1:
                raise ValueError(
                    f"Expected exactly one non-aggregated '{source}' row for "
                    f"{country} in {year}; found {len(values)}."
                )
            source_generation[source] = float(values.iloc[0])

        # Combine onshore and offshore wind; do not also use the aggregate Wind row.
        wind_rows = individual.loc[
            individual["Electricity source"].isin(["Onshore wind", "Offshore wind"])
        ]
        if wind_rows.empty:
            raise ValueError(f"No onshore/offshore wind rows found for {country} in {year}.")
        source_generation["Wind"] = float(wind_rows["Generation (TWh)"].sum())

        # Ember's aggregate Coal row represents hard coal + lignite. Use it once;
        # do not add the separate Lignite or Hard coal rows as well.
        coal_rows = aggregated.loc[aggregated["Electricity source"].eq("Coal"), "Generation (TWh)"]
        if len(coal_rows) != 1:
            raise ValueError(
                f"Expected exactly one aggregate 'Coal' row for {country} in {year}; "
                f"found {len(coal_rows)}."
            )
        source_generation["Coal"] = float(coal_rows.iloc[0])

        total_rows = aggregated.loc[
            aggregated["Electricity source"].eq("Total generation"), "Generation (TWh)"
        ]
        if len(total_rows) != 1:
            raise ValueError(
                f"Expected exactly one 'Total generation' row for {country} in {year}; "
                f"found {len(total_rows)}."
            )
        total_generation = float(total_rows.iloc[0])

        mapped_generation = sum(source_generation.values())
        if total_generation <= 0:
            raise ValueError(f"Non-positive total generation for {country} in {year}.")
        if abs(mapped_generation - total_generation) > 0.01:
            raise ValueError(
                f"Mapped source generation does not reconcile for {country} in {year}: "
                f"mapped={mapped_generation:.6f} TWh, "
                f"total={total_generation:.6f} TWh."
            )

        weighted_contributions = {
            source: (generation / total_generation) * SOURCE_EWF[source]
            for source, generation in source_generation.items()
        }
        ewif = sum(weighted_contributions.values())

        summaries.append(
            {
                "country": country,
                "year": year,
                "total_generation_twh": total_generation,
                "mapped_generation_twh": mapped_generation,
                "generation_coverage_pct": mapped_generation / total_generation * 100.0,
                "ewif_l_per_kwh": ewif,
                "mix_boundary": "domestic production mix; net imports excluded",
                "coefficient_set": "project-selected ThirstyFLOPS-based coefficients",
            }
        )

        for source, generation in source_generation.items():
            share = generation / total_generation
            details.append(
                {
                    "country": country,
                    "year": year,
                    "electricity_source": source,
                    "generation_twh": generation,
                    "generation_share_pct": share * 100.0,
                    "ewf_coefficient_l_per_kwh": SOURCE_EWF[source],
                    "weighted_contribution_l_per_kwh": weighted_contributions[source],
                }
            )

    summary_df = pd.DataFrame(summaries)
    detail_df = pd.DataFrame(details)
    return summary_df, detail_df


if __name__ == "__main__":
    import argparse

    # Default output location when this script is stored in ThirstFlop_EU/EWIF/:
    # ThirstFlop_EU/results/EWIF/
    project_root = Path(__file__).resolve().parent.parent
    default_output_dir = project_root / "results" / "EWIF"

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generation_csv", help="Path to Ember release_generation_yearly_lower.csv")
    parser.add_argument("--year", type=int, default=2023)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=default_output_dir,
        help="Directory for summary and detailed CSV outputs (default: project results/EWIF/).",
    )
    args = parser.parse_args()

    args.output_dir.mkdir(parents=True, exist_ok=True)
    summary, detail = calculate_country_ewif(args.generation_csv, args.year)
    summary_path = args.output_dir / f"country_ewif_summary_{args.year}.csv"
    detail_path = args.output_dir / f"country_ewif_detail_{args.year}.csv"
    summary.to_csv(summary_path, index=False)
    detail.to_csv(detail_path, index=False)
    print(summary[["country", "total_generation_twh", "ewif_l_per_kwh"]].to_string(index=False))
    print(f"\nSaved: {summary_path}")
    print(f"Saved: {detail_path}")

