# European 2023 Water-Stress Contextual Analysis (EWSCA)

## 1. Purpose

EWSCA is an independent analysis feature in `ThirstFlop_EU` that places the project's 2023 operational data-centre water-consumption estimates for nine European locations alongside regional water-stress context from Eurostat and the European Environment Agency (EEA).

The feature is intended to answer two complementary questions:

1. How does the modelled operational water consumption vary across the nine data-centre locations and throughout 2023?
2. What was the corresponding annual and peak-season water-stress context in each location's country during 2023?

**EWSCA is a contextual analysis, not a water-scarcity-weighted consumption model.** It does not multiply the project's direct or indirect water estimates by WEI+ and does not calculate the ThirstyFLOPS WSI multiplier. WEI+ values are presented alongside physical water-consumption estimates, not applied as a conversion factor.

## 2. Scope and geographical coverage

The analysis covers the following city-country pairs:

| Data-centre / weather location | Country     |
| ------------------------------ | ----------- |
| Amsterdam                      | Netherlands |
| Brussels                       | Belgium     |
| Dublin                         | Ireland     |
| Frankfurt                      | Germany     |
| Helsinki                       | Finland     |
| Milan                          | Italy       |
| Paris                          | France      |
| Sofia                          | Bulgaria    |
| Vienna                         | Austria     |

The water-consumption results are associated with the project's city-level simulation/weather locations. The WEI+ observations used here are **country-level** observations. The city-country pairing provides contextual comparison; it does not mean that a national WEI+ value is a measurement of water stress at the data-centre site or its local river basin.

## 3. Water-stress indicator and input sources

### 3.1 WEI+

The Water Exploitation Index Plus (WEI+) expresses net freshwater consumption as a percentage of renewable freshwater resources for a territory and period:

\[
\mathrm{WEI+}=\frac{\text{water abstractions}-\text{water returns}}{\text{renewable freshwater resources}}\times100
\]

The EEA describes WEI+ values above 20% as indicating water stress and values above 40% as indicating severe water stress. These are commonly used reference levels; the EEA also notes that there is no formally agreed EU-wide threshold for identifying water-scarce areas. EWSCA therefore uses the 20% and 40% lines as **contextual reference markers**, not as legal or regulatory classifications.

### 3.2 Annual WEI+ — Eurostat

- Dataset: **Water exploitation index, plus (WEI+)**
- Eurostat online data code: `sdg_06_60`
- Reference year: `2023`
- Measure used: the actual annual value (`VAL_A`) from the supplied Eurostat extract.
- The four-year average (`AVG_4Y`) is not used as the 2023 annual observation.
- The supplied input retains the observation status. Paris is marked `Estimated`; the other eight annual observations are marked `Reported`.

### 3.3 Peak seasonal WEI+ — EEA

The feature also uses the 2023 peak-seasonal WEI+ value and its quarter for each country, taken from the EEA's 2023 country-level worst-season indicator material and recorded in the curated input CSV. These values identify the peak quarter used for the peak-season comparisons and country monthly-chart annotations.

The peak-season observations are not city- or data-centre-specific. They represent country-level water-stress context. The EEA's indicator material explains that seasonal and river-basin patterns can reveal water scarcity that annual national values may mask.

### 3.4 Curated WEI+ input

The source values used by the scripts are stored in:

`data/input/wei_2023_country_stress.csv`

Important fields:

| Field                        | Meaning                                                           |
| ---------------------------- | ----------------------------------------------------------------- |
| `city`, `country`            | City-country join key used by this project                        |
| `annual_wei_2023_pct`        | 2023 annual country-level WEI+ percentage                         |
| `annual_source`              | Annual data source (`Eurostat`)                                   |
| `annual_observation_status`  | `Reported` or `Estimated` status retained from the source extract |
| `peak_seasonal_wei_2023_pct` | Country-level 2023 peak seasonal WEI+ percentage                  |
| `peak_quarter`               | Quarter associated with the peak seasonal observation (`Q1`–`Q4`) |
| `seasonal_source`            | Seasonal data source (`EEA`)                                      |
| `geographical_level`         | Spatial level of the WEI+ observation (`Country`)                 |

The CSV is a curated input for reproducibility. If the underlying Eurostat or EEA data are refreshed, update this file and retain the new source version, extraction date, and any observation flags.

## 4. Water-consumption inputs and interpretation

EWSCA reads the existing **No-Failure Baseline, Scenario 0, 2023** results from the main `ThirstFlop_EU` pipeline. It does not rerun OpenDC or recalculate the water model.

Input files:

- `results/No_Failure/AnnualCSV/Baseline/annual_water_summary_scenario_0_baseline.csv`
- `results/No_Failure/MonthlyCSV/Baseline/monthly_water_summary_scenario_0_baseline.csv`

The annual and monthly simulation inputs are joined to the curated WEI+ data using the city and country fields. The loader checks row counts, city coverage, unique keys, numeric fields, the year, valid WEI+ ranges, quarter labels, geographical level, and the completeness of each city's 12 monthly records and 8,760 hourly intervals.

### 4.1 Direct and indirect water are kept distinct

The main pipeline's water outputs are consumed as provided:

- **Direct water** is reported for hours in which the direct WUE model is supported by its input conditions. Hours outside the model's valid domain are not extrapolated in this feature.
- **Indirect water** is associated with electricity use and is available for the full annual or monthly period in the source results.

The following fields must not be conflated:

| Field                                                        | Interpretation                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------------- |
| `direct_water_supported_hours_l`                             | Direct water for WUE-supported hours only                                 |
| `indirect_water_full_year_l` / `indirect_water_full_month_l` | Indirect water for the complete year or month                             |
| `indirect_water_supported_hours_l`                           | Indirect water restricted to the same WUE-supported hours as direct water |
| `total_water_supported_hours_l`                              | Direct plus indirect water over the WUE-supported hours only              |

Consequently, EWSCA does **not** create a full-year total by adding `direct_water_supported_hours_l` to `indirect_water_full_year_l`. Those two quantities cover different time support. Monthly charts display direct supported-hour water and full-month indirect water as separate, unstacked series. The coverage line shows the proportion of hours for which direct WUE is supported.

PUE and EWIF values retained in the annual simulation data are inherited from the main pipeline. EWSCA does not derive new PUE or EWIF benchmarks.

## 5. Analysis performed

The analysis script produces four analytical views:

1. **Annual country context:** annual WEI+, observation status, peak seasonal WEI+ and quarter, IT energy, direct and indirect water quantities, WUE coverage, PUE and EWIF.
2. **Quarterly water summary:** direct supported-hour water, full-quarter indirect water, supported-hour combined water, valid WUE hours and WUE coverage for Q1–Q4.
3. **Peak-season comparison:** each country's quarterly water results for the quarter identified by its peak seasonal WEI+ observation.
4. **Monthly context:** each monthly record annotated with its quarter and a Boolean flag indicating whether it falls in the country's peak WEI+ quarter.

Peak-quarter water results are water estimates for the quarter associated with the EEA peak-season WEI+ observation. They are not a recalculation of WEI+ and do not imply that the data centre caused the country's water stress.

## 6. Visualisations

The feature generates **13 PNG charts**:

### Nine city-level monthly charts

One chart for each city. Each chart includes:

- monthly direct water for WUE-supported hours;
- monthly indirect water for the full month;
- monthly direct-WUE coverage on a secondary percentage axis;
- shading for the country's peak WEI+ quarter; and
- annual and peak-seasonal WEI+ values in the subtitle.

### Four comparative charts

1. Annual WEI+ across the nine countries.
2. Peak seasonal WEI+ across the nine countries, with peak quarter shown in the labels.
3. Annual WEI+ versus annual direct water for WUE-supported hours.
4. Peak seasonal WEI+ versus direct water in the corresponding peak quarter.

The two scatter plots are exploratory visual comparisons of nine city-country pairs. They are not inferential statistical tests and do not establish correlation, causation, or a predictive relationship. Marker size represents direct-WUE coverage. The underlying spatial levels differ: WEI+ is country-level, while water estimates are for the corresponding city-level scenario.

## 7. Current 2023 WEI+ values used

| City      | Annual WEI+ | Annual status | Peak seasonal WEI+ | Peak quarter |
| --------- | ----------: | ------------- | -----------------: | ------------ |
| Amsterdam |       2.75% | Reported      |               4.1% | Q3           |
| Brussels  |       3.42% | Reported      |               5.3% | Q3           |
| Dublin    |       0.99% | Reported      |               1.3% | Q2           |
| Frankfurt |       3.35% | Reported      |               4.1% | Q3           |
| Helsinki  |       0.50% | Reported      |               0.8% | Q1           |
| Milan     |      10.02% | Reported      |              27.2% | Q3           |
| Paris     |       3.19% | Estimated     |               9.0% | Q3           |
| Sofia     |       0.85% | Reported      |               2.3% | Q3           |
| Vienna    |       1.71% | Reported      |               2.8% | Q1           |

For this nine-country sample, all annual WEI+ values are below the 20% reference line. Milan's peak seasonal value (27.2% in Q3) is above the 20% reference line; the other eight peak seasonal values are below it. These are observations from the selected 2023 inputs, not a general conclusion about all European locations or other years.

## 8. Data-quality checks

The current input run passed the following checks:

- 9 annual simulation records and 108 monthly simulation records;
- 9 unique city-country WEI+ records;
- 108 unique city-country-month records;
- 12 monthly records per city;
- 8,760 hourly intervals per city for 2023;
- valid year, numeric values, WEI+ percentage ranges, quarter labels and country-level WEI+ geography;
- one-to-one annual and many-to-one monthly joins to WEI+; and
- monthly-to-annual reconciliation for direct supported-hour water, full-period indirect water, and supported-hour combined water.

Reconciliation is performed measure by measure. It does not combine direct and indirect quantities with different time support.

## 9. Folder structure

```text
ThirstFlop_EU/
└── features/
    └── european_water_stress/
        ├── config.py
        ├── README.md
        ├── data/
        │   ├── input/
        │   │   └── wei_2023_country_stress.csv
        │   └── processed/
        │       ├── annual_country_context_2023.csv
        │       ├── monthly_country_context_2023.csv
        │       └── monthly_country_analysis_2023.csv
        ├── src/
        │   ├── load_data.py
        │   ├── analyse_data.py
        │   └── visualize.py
        └── results/
            ├── tables/
            │   ├── annual_country_analysis_2023.csv
            │   ├── peak_season_country_analysis_2023.csv
            │   └── quarterly_country_water_2023.csv
            └── charts/
                ├── countries/       # 9 monthly charts
                └── comparative/     # 4 comparison charts
```

Optional contact sheets may also be generated directly under `results/charts/` for visual inspection. They are review aids, not additional analytical outputs.

## 10. How to run

Run commands from the repository root with the project's Python virtual environment activated.

```powershell
# 1. Load, validate and join simulation and WEI+ inputs
python .\ThirstFlop_EU\features\european_water_stress\src\load_data.py

# 2. Reconcile monthly and annual water results; create analysis tables
python .\ThirstFlop_EU\features\european_water_stress\src\analyse_data.py

# 3. Generate nine country charts and four comparative charts
python .\ThirstFlop_EU\features\european_water_stress\src\visualize.py
```

Python packages used by the feature: `pandas`, `numpy`, and `matplotlib`. `pathlib` and `sys` are part of the Python standard library. The feature uses the existing project environment and does not require changes to `water_pipeline.py`, `experiment_config.py`, or the existing simulation result files.

## 11. Limitations and interpretation cautions

1. **Spatial mismatch:** WEI+ is country-level, while the operational water estimates are attached to city-level simulation/weather locations. Country values cannot be interpreted as site-specific or basin-specific data-centre stress.
2. **Temporal support:** annual WEI+ is annual; peak seasonal WEI+ represents a peak quarter. Direct water is only calculated for WUE-supported hours, while indirect water is available for the full period. Coverage must be read alongside direct-water values.
3. **Model-domain coverage:** unsupported direct-WUE hours are not extrapolated. Helsinki's annual direct-WUE coverage is about 71.16%; the peak-quarter coverage is about 39.26%. Vienna's peak-quarter coverage is about 78.66%. These differences affect the completeness of direct-water estimates.
4. **Estimated annual observation:** Paris's annual WEI+ value is marked as estimated in the supplied Eurostat extract and should not be presented as a reported observation.
5. **Small comparison set:** each scatter plot contains only nine observations. Visual patterns are descriptive and should not be presented as statistically significant relationships.
6. **No scarcity weighting:** WEI+ is not a characterization factor applied to data-centre water consumption. The feature does not estimate scarcity-weighted water consumption, water footprint, or a ThirstyFLOPS WSI result.
7. **2023 only:** conclusions apply to the selected 2023 data and the No-Failure Baseline scenario. They should not be generalized to other years, workloads, failure models, sites, or operating conditions without repeating the analysis with corresponding inputs.
8. **Source-data uncertainty:** the EEA notes that WEI+ computation uses reported and modelled inputs and gap-filling methods, and that data/aggregation uncertainties remain. Refer to the source indicator documentation when interpreting individual values.

## 12. Sources

Source: https://www.eea.europa.eu/en/datahub/datahubitem-view/bf73da3d-40dc-4f18-9ff0-2ccc7acb53ed [Quarterly WEI+]
Source: https://ec.europa.eu/eurostat/databrowser/view/sdg_06_60/default/table?lang=en [Annual WEI]

---

**Feature name:** European 2023 Water-Stress Contextual Analysis (EWSCA)  
**Reference year:** 2023  
**Simulation input:** No-Failure Baseline, Scenario 0  
**Coverage:** 9 city-country pairs  
**Outputs:** 4 analysis tables and 13 charts
