# European Rainwater Harvesting Simulation

A standalone feature in **ThirstFlop_EU** that estimates rooftop rainwater collection and simulates a storage tank for nine European locations using hourly ERA5-Land precipitation data for calendar year 2023.

> **Scope note:** This is a comparative, assumption-based simulation prototype. The rainfall series are derived from ERA5-Land and the building/tank parameters are illustrative inputs, not measured characteristics of real buildings. Results describe the selected 2023 weather year and should not be interpreted as long-term climate averages or as a site-specific engineering design.

---

## 1. Research objective

The feature investigates the following question:

**Given the historical precipitation pattern at each selected European location, how much non-potable water could a hypothetical building supply from rooftop rainwater harvesting, and how do roof area, collection efficiency, tank capacity and water demand affect system performance?**

The model represents a simple rooftop catchment connected to a finite-capacity storage tank. It calculates hourly inflow, overflow, rainwater supplied to demand, unmet demand and tank storage. It then aggregates performance by day, month and year.

The nine locations allow the same hypothetical system to be compared under different 2023 precipitation patterns.

## 2. Locations and weather-data source

### Dataset

- **Provider:** Copernicus Climate Change Service (CDS) / ECMWF
- **Dataset:** [ERA5-Land hourly time-series data from 1950 to present](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-timeseries)
- **CDS API dataset identifier:** `reanalysis-era5-land-timeseries`
- **Year modelled:** 2023
- **Temporal resolution:** hourly
- **Time standard:** UTC
- **Downloaded format:** NetCDF
- **Variables requested:**
  - `total_precipitation` (de-accumulated hourly value)
  - `snowfall` (de-accumulated hourly value, water equivalent)

The ERA5-Land time-series product de-accumulates accumulated variables to hourly increments. See the [ERA5-Land time-series Product User Guide](https://confluence.ecmwf.int/pages/viewpage.action?pageId=690470575) for the product methodology and de-accumulation explanation.

### Locations and selected coordinates

The feature uses the grid coordinates already selected for the wider European study. Coordinates are stored as `(latitude, longitude)` in `config.py` and in the processing scripts.

| City | Latitude | Longitude |
|---|---:|---:|
| Amsterdam | 52.4 | 4.9 |
| Brussels | 50.9 | 4.4 |
| Dublin | 53.3 | -6.3 |
| Frankfurt | 50.1 | 8.7 |
| Helsinki | 60.2 | 24.9 |
| Milan | 45.5 | 9.2 |
| Paris | 48.9 | 2.4 |
| Sofia | 42.7 | 23.3 |
| Vienna | 48.2 | 16.4 |

These are the selected extraction/grid coordinates used in the project, not a claim that each coordinate is the exact geographic centre of its city.

### Hourly calendar-boundary handling

The processor accounts for the time-label convention of the de-accumulated time-series product. A value labelled `00:00` represents the preceding hourly interval. Therefore, the original 2023 request includes a boundary value for the hour before the start of 2023 and does not by itself provide the final hour ending at `2024-01-01 00:00 UTC`.

To assemble a complete calendar year, the workflow:

1. Drops the first `2023-01-01 00:00` sample from each 2023 series.
2. Downloads the boundary day `2024-01-01` for both variables at each location.
3. Uses the `2024-01-01 00:00` boundary sample to complete the final 2023 hourly interval.
4. Represents the resulting intervals as start/end pairs from `2023-01-01 00:00 UTC` through `2024-01-01 00:00 UTC`.

The resulting processed hourly series contains **8,760 one-hour intervals per city**, covering the complete 2023 UTC calendar year. The remaining 23 values in each downloaded boundary-day file are not used in the 2023 feature.

## 3. Project structure

The feature is kept separate from `european_water_stress` and from the existing data-centre water-consumption pipeline.

```text
ThirstFlop_EU/
└── features/
    └── rainwater_harvesting/
        ├── config.py
        ├── README.md
        ├── data/
        │   ├── raw/
        │   │   ├── amsterdam/
        │   │   │   ├── *.zip
        │   │   │   ├── *.nc
        │   │   │   └── boundary_2024-01-01/
        │   │   │       ├── *.zip
        │   │   │       └── *.nc
        │   │   ├── brussels/
        │   │   ├── dublin/
        │   │   ├── frankfurt/
        │   │   ├── helsinki/
        │   │   ├── milan/
        │   │   ├── paris/
        │   │   ├── sofia/
        │   │   └── vienna/
        │   └── processed/
        │       ├── hourly/
        │       ├── daily/
        │       └── monthly/
        ├── src/
        │   ├── download_era5land_all_cities.py
        │   ├── download_era5land_2024_boundary.py
        │   ├── validate_rainfall_data.py
        │   ├── diagnose_negative_values.py
        │   ├── process_rainfall_data.py
        │   ├── tank_simulation.py
        │   ├── sensitivity_analysis.py
        │   ├── optimize_tank_configurations.py
        │   └── visualize_results.py
        └── results/
            ├── simulations/
            │   ├── hourly/
            │   ├── daily/
            │   └── monthly/
            ├── tables/
            └── charts/
```

The raw Copernicus ZIP and NetCDF files are retained. The processing and simulation scripts read those sources and write derived files to separate folders.

## 4. Data processing methodology

### 4.1 Unit conversion

The downloaded precipitation and snowfall values are in metres of water depth / water equivalent. The processor reads the NetCDF unit metadata and converts supported metre-based units to millimetres:

\[
P_{mm}=P_m\times 1000
\]

The same conversion is applied to snowfall water equivalent.

### 4.2 Small negative numerical values

The diagnostics found small negative values in the de-accumulated source series. For the 2023 data, the most negative observed values were approximately:

- Total precipitation: `-0.0000385 mm` (Milan)
- Snowfall: `-0.00000745 mm` (Helsinki)

The processor uses a documented tolerance of **0.0001 mm**:

- Values in `[-0.0001 mm, 0)` are clipped to zero in derived/processed data.
- Values more negative than `-0.0001 mm` cause processing to fail and require investigation.
- Converted raw values and clipping flags are retained in the hourly processed CSV for auditability.
- Original NetCDF files are not changed.

### 4.3 Estimated liquid/non-snow precipitation

Total precipitation includes liquid and frozen precipitation. Snowfall is provided separately as water equivalent. The feature estimates liquid/non-snow precipitation as:

\[
P_{liquid,proxy}=\max(P_{total,clean}-P_{snow,clean},0)
\]

This is named **`estimated_liquid_precipitation_mm`** in the processed hourly data and **`rainfall_proxy_mm`** in the tank simulation outputs.

**It is a derived proxy, not a directly observed rain-only variable.** It assumes that the de-accumulated total-precipitation and snowfall water-equivalent series are comparable at the hourly interval. The processor records the number of hours when snowfall exceeds total precipitation and the maximum excess. In the 2023 reports, the largest excess was below `0.00005 mm`, so these cases are numerically negligible at the model's reporting scale; the `max(..., 0)` expression prevents negative liquid precipitation.

Snowpack accumulation, delayed snowmelt and snowmelt runoff are **not** modelled. Snowfall is excluded from immediately available rooftop rainwater in this first version.

### 4.4 Aggregation

The processor creates:

- Hourly values: 8,760 records per city.
- Daily totals: 365 records per city.
- Monthly totals: 12 records per city.

Daily and monthly precipitation depths are sums of the corresponding hourly increments. The annual summary is generated from the processed hourly values.

## 5. Rainwater tank model

### 5.1 Baseline scenario assumptions

The baseline building is identical across the nine cities. These values are **illustrative model inputs**, not surveyed building characteristics.

| Parameter | Baseline value |
|---|---:|
| Roof catchment area | 100 m² |
| Tank capacity | 5,000 L |
| Collection efficiency | 80% |
| Daily non-potable water demand | 100 L/day |
| Initial tank storage | 0 L |
| Hourly demand profile | Uniform across 24 hours |

The annual modelled demand is:

\[
D_{annual}=100\;L/day\times365\;days=36,500\;L
\]

The baseline values are configured in `config.py` and can be changed without editing the simulation engine.

### 5.2 Harvested inflow

One millimetre of precipitation over one square metre corresponds to one litre of water. For hourly rainfall depth \(P_t\), roof area \(A\), and collection efficiency \(C\):

\[
Q_t=P_t\times A\times C
\]

where:

- \(Q_t\): potential harvested inflow during hour \(t\), in litres;
- \(P_t\): estimated liquid/non-snow precipitation during hour \(t\), in mm;
- \(A\): roof area, in m²;
- \(C\): collection efficiency as a fraction.

The baseline model distributes daily demand evenly across the 24 hourly intervals:

\[
D_t=\frac{D_{daily}}{24}
\]

### 5.3 Hourly tank balance

The model processes each hourly interval in the following order: add rainfall inflow, spill overflow if the tank exceeds capacity, and then withdraw water to meet that hour's demand.

\[
V_t=S_t+Q_t
\]

\[
O_t=\max(V_t-K,0)
\]

\[
S_t^{pre}=\min(V_t,K)
\]

\[
W_t=\min(S_t^{pre},D_t)
\]

\[
U_t=D_t-W_t
\]

\[
S_{t+1}=S_t^{pre}-W_t
\]

where:

- \(S_t\): storage at the start of the hour;
- \(Q_t\): harvested inflow;
- \(K\): tank capacity;
- \(O_t\): overflow;
- \(S_t^{pre}\): storage after inflow and overflow, before demand withdrawal;
- \(W_t\): rainwater supplied to demand;
- \(U_t\): unmet demand supplied by an alternative source;
- \(S_{t+1}\): storage at the end of the hour.

The interval water-balance identity is:

\[
S_t+Q_t=O_t+W_t+S_{t+1}
\]

The simulation checks this identity at each hourly step and stops if the absolute interval error exceeds its numerical tolerance. Storage is constrained to the physical range from zero to tank capacity.

### 5.4 Reported performance metrics

The simulation reports, among other fields:

- Annual harvested inflow (L).
- Annual water demand (L).
- Annual rainwater supplied (L).
- Annual overflow (L).
- Annual unmet demand (L).
- Annual demand satisfaction (%).
- Days with unmet demand.
- Days and hours with overflow.
- Hours the tank reaches capacity before demand withdrawal.
- Hours the tank is empty or full at the end of an interval.
- Maximum and final tank storage (L).
- Maximum absolute hourly mass-balance error (L).

Annual demand satisfaction is:

\[
\text{Demand met (\%)}=100\times\frac{\sum_t W_t}{\sum_t D_t}
\]

## 6. Sensitivity analysis

The sensitivity experiment evaluates a full-factorial design of 576 scenarios per city and 5,184 city-scenario runs in total.

| Parameter | Tested values |
|---|---|
| Roof area | 50, 100, 150, 200 m² |
| Tank capacity | 1,000, 2,500, 5,000, 10,000 L |
| Collection efficiency | 70%, 80%, 90% |
| Daily non-potable demand | 50, 100, 150, 200 L/day |
| Initial storage fraction | 0%, 50%, 100% of tank capacity |

\[
4\times4\times3\times4\times3=576\text{ scenarios per city}
\]

The initial-storage fraction is varied to measure sensitivity to the January 1 boundary condition. It is **not** a meteorological warm-up and does not represent a simulated 2022 tank history.

The sensitivity outputs include annual demand satisfaction, supplied water, unmet demand, overflow, overflow as a percentage of harvested inflow, days/hours with overflow, tank storage metrics and mass-balance diagnostics.

## 7. Tank configuration optimization

`optimize_tank_configurations.py` reads the existing full-factorial sensitivity results; it does not rerun the hourly simulation.

For the design comparison, the optimizer selects the reference operating conditions:

- Daily demand: 100 L/day.
- Collection efficiency: 80%.
- Initial tank storage: 0%.
- Year: 2023.

It evaluates demand-satisfaction targets of **90%, 95% and 99%** among the 16 roof/tank combinations available for each city under those fixed operating conditions.

Because roof area and tank capacity have different units, the script reports both:

- **Roof-first selection:** prioritises the smallest tested roof area, then tank capacity.
- **Tank-first selection:** prioritises the smallest tested tank capacity, then roof area.

It also reports a Pareto frontier of non-dominated roof-area/tank-capacity options. These are engineering trade-offs within the tested parameter grid, **not economic optima**. No equipment, installation, maintenance, land-use or lifecycle costs are included.

### 95% target: roof-first selections from the 2023 run

| City | Roof area | Tank capacity | Achieved demand met |
|---|---:|---:|---:|
| Amsterdam | 100 m² | 2,500 L | 97.75% |
| Brussels | 100 m² | 2,500 L | 95.78% |
| Dublin | 100 m² | 2,500 L | 96.55% |
| Frankfurt | 100 m² | 5,000 L | 99.76% |
| Helsinki | 200 m² | 5,000 L | 97.38% |
| Milan | 150 m² | 2,500 L | 97.55% |
| Paris | 100 m² | 2,500 L | 95.16% |
| Sofia | 150 m² | 2,500 L | 96.08% |
| Vienna | 150 m² | 2,500 L | 99.22% |

All nine cities reached the 95% target within the tested configurations under the specified reference operating conditions.

## 8. Selected 2023 results

### Annual estimated liquid/non-snow precipitation

| City | Estimated liquid/non-snow precipitation |
|---|---:|
| Amsterdam | 1,115.12 mm |
| Brussels | 1,015.91 mm |
| Dublin | 1,061.81 mm |
| Frankfurt | 873.15 mm |
| Helsinki | 642.70 mm |
| Milan | 1,247.63 mm |
| Paris | 883.22 mm |
| Sofia | 682.33 mm |
| Vienna | 729.20 mm |

### Baseline tank simulation performance

These results use the 100 m² roof, 5,000 L tank, 80% collection efficiency, 100 L/day demand and empty initial tank.

| City | Demand met | Rainwater supplied | Overflow | Unmet demand |
|---|---:|---:|---:|---:|
| Amsterdam | 99.99% | 36,497 L | 47,717 L | 3 L |
| Brussels | 99.93% | 36,475 L | 39,847 L | 25 L |
| Dublin | 96.72% | 35,302 L | 44,745 L | 1,198 L |
| Frankfurt | 99.76% | 36,414 L | 28,694 L | 86 L |
| Helsinki | 79.79% | 29,122 L | 20,992 L | 7,378 L |
| Milan | 92.60% | 33,799 L | 62,166 L | 2,701 L |
| Paris | 99.30% | 36,245 L | 30,161 L | 255 L |
| Sofia | 92.34% | 33,706 L | 17,177 L | 2,794 L |
| Vienna | 93.87% | 34,264 L | 19,674 L | 2,236 L |

Values are rounded to the nearest litre and are outputs of the illustrative baseline scenario, not measured building performance.

## 9. Visual analytics

`visualize_results.py` reads existing hourly/monthly tank outputs and the optimization summary. It validates the inputs and generates the following charts in `results/charts/`:

| Chart | Contents |
|---|---|
| `annual_city_performance.png` | Annual demand satisfaction and supplied versus unmet demand |
| `monthly_rainfall_vs_demand.png` | Monthly rainfall depth, harvested inflow and demand for the nine cities |
| `tank_storage_curves.png` | Hourly end-of-interval tank storage throughout 2023 |
| `monthly_overflow.png` | Monthly overflow by city |
| `optimization_95pct_comparison.png` | Roof/tank configurations selected for the 95% target |

It also writes `results/tables/visualization_annual_summary_2023.csv`. The visualization script reads existing simulation outputs; it does not rerun the tank simulations.

## 10. Installation and setup

The project was run in a Python virtual environment on Windows. The main third-party packages used by the feature are:

- `cdsapi` — Copernicus CDS API downloads.
- `numpy` — numerical operations.
- `pandas` — time-series processing and CSV outputs.
- `xarray` — NetCDF reading.
- `netCDF4` — NetCDF backend for xarray.
- `matplotlib` — chart generation.

From the repository root, activate the existing virtual environment and install dependencies if needed:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install "cdsapi>=0.7.7" numpy pandas xarray netCDF4 matplotlib
```

The download scripts use the existing CDS API credentials configured for the Windows user account. Keep the CDS credentials file outside the repository and **never commit or share the personal access token**. Follow the [official CDS API setup instructions](https://cds.climate.copernicus.eu/en/how-to-api). The dataset terms of use must be accepted in the CDS web interface before API retrieval.

## 11. Reproducing the workflow

Run commands from the **repository root** (the folder containing `ThirstFlop_EU`). The data-download steps have already been completed for this 2023 run; do not repeat them unless rebuilding or repairing the raw dataset.

### A. Download raw 2023 data (already completed)

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\download_era5land_all_cities.py
```

This submits one sequential request per city, requesting both variables. The script uses a 120-second pause between requests and preserves the downloaded archives and extracted NetCDF files.

### B. Download the 2024 calendar-boundary day (already completed)

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\download_era5land_2024_boundary.py
```

This downloads `2024-01-01` for both variables at each city so the final 2023 hourly interval can be assembled correctly. It also submits requests sequentially with a 120-second pause.

### C. Validate raw files

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\validate_rainfall_data.py
python .\ThirstFlop_EU\features\rainwater_harvesting\src\diagnose_negative_values.py
```

The validation and diagnostic scripts are read-only with respect to the source NetCDF files.

### D. Process the weather data

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\process_rainfall_data.py
```

### E. Run the baseline tank simulation

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\tank_simulation.py
```

### F. Run sensitivity analysis

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\sensitivity_analysis.py
```

### G. Optimize tested tank/roof configurations

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\optimize_tank_configurations.py
```

### H. Generate visualizations

```powershell
python .\ThirstFlop_EU\features\rainwater_harvesting\src\visualize_results.py
```

The required order is: weather download (if needed) → validation → processing → baseline simulation → sensitivity analysis → configuration optimization → visualization.

## 12. Main output files

### Processed weather

```text
data/processed/hourly/<city>_rainfall_hourly_2023.csv
data/processed/daily/<city>_rainfall_daily_2023.csv
data/processed/monthly/<city>_rainfall_monthly_2023.csv
```

### Validation and processing reports

```text
results/tables/rainfall_data_validation_2023.csv
results/tables/negative_value_diagnostics_2023.csv
results/tables/rainfall_processing_report_2023.csv
results/tables/rainfall_annual_city_summary_2023.csv
```

### Baseline tank simulation

```text
results/simulations/hourly/<city>_tank_simulation_hourly_2023.csv
results/simulations/daily/<city>_tank_simulation_daily_2023.csv
results/simulations/monthly/<city>_tank_simulation_monthly_2023.csv
results/tables/tank_simulation_annual_summary_2023.csv
results/tables/tank_simulation_run_report_2023.csv
```

### Sensitivity analysis

```text
results/tables/tank_sensitivity_all_scenarios_2023.csv
results/tables/tank_sensitivity_city_summary_2023.csv
results/tables/tank_sensitivity_reference_baseline_2023.csv
results/tables/tank_sensitivity_failures_2023.csv
```

### Configuration optimization

```text
results/tables/tank_configuration_optimization_2023.csv
results/tables/tank_configuration_feasible_options_2023.csv
results/tables/tank_configuration_pareto_frontier_2023.csv
results/tables/tank_configuration_95pct_city_summary_2023.csv
```

### Visual analytics

```text
results/charts/*.png
results/tables/visualization_annual_summary_2023.csv
```

## 13. Assumptions and limitations

1. **Single historical year:** Results use 2023 only. They are not long-term climatological reliability estimates. Multi-year analysis would be needed to assess interannual variability and drought sequences.
2. **Grid-point weather:** ERA5-Land is gridded reanalysis data. A selected grid point is not a roof-level rain gauge measurement and may not represent every part of a city.
3. **Derived liquid precipitation:** `max(total precipitation - snowfall water equivalent, 0)` is a liquid/non-snow proxy, not a directly observed rain-only field.
4. **No snowmelt model:** Snow is excluded from immediate rainwater inflow. Snow accumulation on roofs, snow storage, melt timing, and meltwater capture are not represented.
5. **Illustrative building inputs:** Roof area, collection efficiency, tank capacity and water demand are hypothetical. They are configurable but not calibrated to a real building.
6. **Uniform demand:** Daily demand is spread evenly over 24 hours. Real non-potable demand may vary by hour, weekday, season and occupancy.
7. **Simplified catchment:** Collection efficiency represents aggregate catchment/collection losses. The model does not explicitly represent roof material, first-flush diversion, gutter losses, filtration, evaporation, leakage, pump energy or water-quality constraints.
8. **Initial storage condition:** Baseline and optimization comparisons begin with an empty tank unless otherwise specified. The sensitivity experiment also tests half-full and full initial states, but these are prescribed boundary conditions, not states generated by a preceding-year warm-up simulation.
9. **No economics:** The configuration optimizer selects among tested roof/tank combinations using roof-first and tank-first rules. It does not calculate financial payback or a cost-optimal design.
10. **Potable-water substitution:** Unmet demand is treated as demand that must be met by another water source. Rainwater supplied is a potential displacement of that alternative supply; no potable-water network or water-quality model is simulated.

## 14. Interpretation

The baseline run shows why annual rainfall depth alone is insufficient to evaluate a rainwater-harvesting system. The timing of rainfall, tank capacity, roof catchment area, collection efficiency and demand pattern determine how much rainfall can actually be stored and supplied.

For example, Milan has the highest 2023 estimated liquid/non-snow precipitation in this dataset, but also has substantial baseline overflow and unmet demand. Helsinki has the lowest estimated liquid/non-snow precipitation and the lowest baseline demand satisfaction. The sensitivity analysis shows that changing the building design can materially change demand satisfaction in every city.

These findings are specific to the 2023 input series and the stated illustrative assumptions. The next steps for a more realistic study would be to use multiple weather years, introduce location-appropriate demand profiles and measured building parameters, represent snowmelt where relevant, and include cost and lifecycle analysis.

---

## References

1. Copernicus Climate Change Service. **ERA5-Land hourly time-series data from 1950 to present.** [CDS dataset page](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land-timeseries).
2. ECMWF / Copernicus Knowledge Base. **ERA5-Land hourly time-series data: Product User Guide.** [Product methodology and de-accumulation](https://confluence.ecmwf.int/pages/viewpage.action?pageId=690470575).
3. Copernicus Climate Data Store. **CDS API setup.** [API installation and authentication instructions](https://cds.climate.copernicus.eu/en/how-to-api).

