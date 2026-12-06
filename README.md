<<<<<<< HEAD
# ThirstFlop_EU — European Data-Centre Operational Water Consumption

> **Course:** Distributed Computing Systems (X 400130) — Large Lab Exercise  
> **Assignment:** *Exploring Data Center Water Consumption*  
> **Project supervision:** Joshua Kenyon  
> **Assignment brief cover:** Joshua Kenyon and Dante Niewenhuis  
> **Research platform:** OpenDC 3  
> **Reference year for the main analysis:** 2023

`ThirstFlop_EU` is the water-modelling and analysis component of an OpenDC-based Distributed Systems Lab project. It takes IT energy measurements from OpenDC simulations and estimates the operational water consumption associated with data-centre cooling and electricity generation for nine European locations. The main model combines hourly, location-specific weather-derived direct WUE with country-level PUE and electricity water-footprint (EWIF) benchmarks.

The folder also contains two separate research extensions:

1. **European Water-Stress Contextual Analysis (EWSCA)** — compares the modelled water-consumption results with annual and peak-seasonal country-level WEI+ indicators.
2. **Rainwater Harvesting** — processes precipitation and snowfall data and simulates a hypothetical roof, storage tank and non-potable water demand for the same nine locations.

This repository is the implementation and experiment snapshot described below. The results are model estimates, not metered water use from real data-centre facilities.

---

## 1. Project context and objectives

The project was completed as the large lab exercise *Exploring Data Center Water Consumption* for **Distributed Computing Systems (X 400130)**. The assignment brief describes three central learning objectives: model data-centre water consumption, design and implement a water-consumption model, and use OpenDC to analyse how different workloads affect water consumption.

The project follows those objectives by connecting a datacentre simulator to a post-processing water model:

- OpenDC simulates a fixed data-centre topology executing generated synthetic workloads.
- The resulting IT energy measurements are converted into hourly energy intervals.
- Weather observations are used to estimate direct cooling WUE at nine representative European city locations.
- PUE and EWIF benchmarks are used to estimate indirect water associated with electricity generation.
- The results are stored at hourly, daily, monthly and annual resolutions.
- Failure scenarios are introduced to investigate how server failures change task execution, energy consumption and the resulting water estimates.
- EWSCA and Rainwater Harvesting provide two additional analyses beyond the central water-consumption pipeline.

The project is an **OpenDC post-processing workflow**. The water model is not embedded into the OpenDC simulation engine itself. OpenDC produces the energy and task outputs; `ThirstFlop_EU` reads those outputs and performs the water calculations afterwards.

### 1.1 Model boundary

The main model estimates **operational water consumption**:

- **Direct operational water:** water consumed at the data centre for cooling.
- **Indirect operational water:** water consumed away from the data centre during electricity generation.

**Embodied water** associated with manufacturing servers, GPUs, buildings and other equipment is outside the current model boundary. The main results also do not apply a water-scarcity multiplier. Regional water stress is examined separately by EWSCA.

### 1.2 Main geographical coverage

The main operational water pipeline uses these nine representative city locations:

| City used by the pipeline | Country |
|---|---|
| Amsterdam | Netherlands |
| Brussels | Belgium |
| Dublin | Ireland |
| Frankfurt | Germany |
| Helsinki | Finland |
| Milan | Italy |
| Paris | France |
| Sofia | Bulgaria |
| Vienna | Austria |

Each city is a representative weather location for its country in this study. The same OpenDC workload and energy series is evaluated against each location's weather and national benchmark factors. These nine cities are **not nine separate data centres in the OpenDC topology**.

The separate EWIF calculation covers 14 countries. Luxembourg, Poland, Portugal, Spain and Sweden are included in the EWIF dataset but do not add locations to the main nine-location water pipeline.

---

## 2. Entire project repository structure

The tree below shows the project-specific files and directories supplied in the project snapshot. It starts at the **OpenDC repository root**, which is the parent of `ThirstFlop_EU/`.

The upstream OpenDC source/build tree is also present in the cloned OpenDC repository. Its exact contents depend on the OpenDC commit used; the project-specific additions below are the folders and files that form this water-consumption study.

```text
opendc-repository-root/
│
├── [OpenDC upstream source and build files]
│   ├── .github/
│   ├── buildSrc/
│   ├── docs/
│   ├── gradle/
│   ├── opendc-cli/
│   ├── opendc-common/
│   ├── opendc-sdk/
│   ├── opendc-simulator/
│   ├── opendc-trace/
│   ├── opendc-web/
│   ├── build.gradle.kts
│   ├── settings.gradle.kts
│   ├── gradlew
│   ├── gradlew.bat
│   └── README.md
│
├── generate_year_trace.py
├── experiment.json
│
├── experiments/
│   ├── No_Failure/
│   │   ├── experiment-baseline.json
│   │   ├── experiment-low.json
│   │   ├── experiment-high.json
│   │   ├── experiment-extreme.json
│   │   ├── experiment-bursty.json
│   │   ├── experiment-cpu-intensive.json
│   │   └── experiment-gpu-intensive.json
│   │
│   └── Failure/
│       ├── Facebook/
│       │   ├── experiment-baseline-facebook.json
│       │   ├── experiment-low-facebook.json
│       │   ├── experiment-high-facebook.json
│       │   ├── experiment-extreme-facebook.json
│       │   ├── experiment-bursty-facebook.json
│       │   ├── experiment-cpu-intensive-facebook.json
│       │   └── experiment-gpu-intensive-facebook.json
│       │
│       ├── Instagram/                 # Empty placeholder in this snapshot
│       │
│       ├── Netflix/
│       │   └── experiment-baseline-netflix.json
│       │
│       └── Prefab/
│           └── experiment-baseline-prefab.json
│
├── failure_traces/
│   ├── Facebook_user_reported.parquet
│   └── Netflix_user_reported.parquet
│
├── traces/
│   ├── baseline-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   ├── low-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   ├── high-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   ├── extreme-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   ├── bursty-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   ├── cpu_intensive-workload/
│   │   ├── tasks.parquet
│   │   ├── fragments.parquet
│   │   └── task_metadata.csv
│   └── gpu_intensive-workload/
│       ├── tasks.parquet
│       ├── fragments.parquet
│       └── task_metadata.csv
│
├── output-generator-test/
│   ├── No_Failure/
│   │   ├── dc-water-365d-baseline/
│   │   ├── dc-water-365d-low/
│   │   ├── dc-water-365d-high/
│   │   ├── dc-water-365d-extreme/
│   │   ├── dc-water-365d-bursty/
│   │   ├── dc-water-365d-cpu_intensive/
│   │   └── dc-water-365d-gpu_intensive/
│   │
│   └── Failure/
│       ├── Facebook/
│       │   ├── dc-water-365d-baseline-failure-facebook/
│       │   ├── dc-water-365d-low-failure-facebook/
│       │   ├── dc-water-365d-high-failure-facebook/
│       │   ├── dc-water-365d-extreme-failure-facebook/
│       │   ├── dc-water-365d-bursty-failure-facebook/
│       │   ├── dc-water-365d-cpu_intensive-failure-facebook/
│       │   └── dc-water-365d-gpu_intensive-failure-facebook/
│       ├── Instagram/                 # Empty placeholder in this snapshot
│       ├── Netflix/
│       │   └── dc-water-365d-baseline-failure-netflix/
│       └── Prefab/
│           └── dc-water-365d-baseline-failure-prefab/
│
└── ThirstFlop_EU/
    ├── README.md
    ├── experiment_config.py
    ├── water_pipeline.py
    ├── monthly_visualizations.py
    │
    ├── EWIF/
    │   ├── ewif_calculator.py
    │   └── release_generation_yearly_lower.csv
    │
    ├── weather_data/
    │   └── 2023/
    │       ├── raw/
    │       │   ├── amsterdam/amsterdam_era5_2023.nc
    │       │   ├── brussels/brussels_era5_2023.nc
    │       │   ├── dublin/dublin_era5_2023.nc
    │       │   ├── frankfurt/frankfurt_era5_2023.nc
    │       │   ├── helsinki/helsinki_era5_2023.nc
    │       │   ├── milan/milan_era5_2023.nc
    │       │   ├── paris/paris_era5_2023.nc
    │       │   ├── sofia/sofia_era5_2023.nc
    │       │   └── vienna/vienna_era5_2023.nc
    │       ├── processed/
    │       │   ├── amsterdam_2023_hourly_weather.csv
    │       │   ├── brussels_2023_hourly_weather.csv
    │       │   ├── dublin_2023_hourly_weather.csv
    │       │   ├── frankfurt_2023_hourly_weather.csv
    │       │   ├── helsinki_2023_hourly_weather.csv
    │       │   ├── milan_2023_hourly_weather.csv
    │       │   ├── paris_2023_hourly_weather.csv
    │       │   ├── sofia_2023_hourly_weather.csv
    │       │   └── vienna_2023_hourly_weather.csv
    │       └── WUE_Values/
    │           ├── amsterdam_2023_fixed_approach_wue.csv
    │           ├── brussels_2023_fixed_approach_wue.csv
    │           ├── dublin_2023_fixed_approach_wue.csv
    │           ├── frankfurt_2023_fixed_approach_wue.csv
    │           ├── helsinki_2023_fixed_approach_wue.csv
    │           ├── milan_2023_fixed_approach_wue.csv
    │           ├── paris_2023_fixed_approach_wue.csv
    │           ├── sofia_2023_fixed_approach_wue.csv
    │           └── vienna_2023_fixed_approach_wue.csv
    │
    ├── features/
    │   ├── european_water_stress/
    │   │   ├── EWSCA_README.md
    │   │   ├── config.py
    │   │   ├── src/
    │   │   │   ├── load_data.py
    │   │   │   ├── analyse_data.py
    │   │   │   └── visualize.py
    │   │   ├── data/
    │   │   │   ├── input/wei_2023_country_stress.csv
    │   │   │   └── processed/
    │   │   │       ├── annual_country_context_2023.csv
    │   │   │       ├── monthly_country_analysis_2023.csv
    │   │   │       └── monthly_country_context_2023.csv
    │   │   └── results/
    │   │       ├── charts/
    │   │       │   ├── countries/       # Nine city monthly charts
    │   │       │   ├── comparative/     # Four comparative charts
    │   │       │   ├── country_charts_contact_sheet.png
    │   │       │   └── comparative_charts_contact_sheet.png
    │   │       └── tables/
    │   │           ├── annual_country_analysis_2023.csv
    │   │           ├── peak_season_country_analysis_2023.csv
    │   │           └── quarterly_country_water_2023.csv
    │   │
    │   └── rainwater_harvesting/
    │       ├── README.md
    │       ├── config.py
    │       ├── src/
    │       │   ├── download_era5land_all_cities.py
    │       │   ├── download_era5land_2024_boundary.py
    │       │   ├── validate_rainfall_data.py
    │       │   ├── diagnose_negative_values.py
    │       │   ├── process_rainfall_data.py
    │       │   ├── tank_simulation.py
    │       │   ├── sensitivity_analysis.py
    │       │   ├── optimize_tank_configurations.py
    │       │   └── visualize_results.py
    │       ├── data/
    │       │   ├── raw/<city>/...                # ZIP + NetCDF inputs; see Section 4.7
    │       │   └── processed/
    │       │       ├── hourly/                    # Nine city CSVs
    │       │       ├── daily/                     # Nine city CSVs
    │       │       └── monthly/                   # Nine city CSVs
    │       └── results/
    │           ├── charts/                       # Five PNG charts
    │           ├── simulations/
    │           │   ├── hourly/                    # Nine city CSVs
    │           │   ├── daily/                     # Nine city CSVs
    │           │   └── monthly/                   # Nine city CSVs
    │           └── tables/                       # Fifteen analysis/validation CSVs
    │
    └── results/
        ├── EWIF/
        │   ├── country_ewif_detail_2023.csv
        │   └── country_ewif_summary_2023.csv
        ├── No_Failure/
        │   ├── HourlyCSV/<Workload>/
        │   ├── DailyCSV/<Workload>/
        │   ├── MonthlyCSV/<Workload>/
        │   ├── AnnualCSV/<Workload>/
        │   └── Charts/<Workload>/
        └── Failure/
            ├── Facebook/  # Same five output categories; seven workloads
            ├── Netflix/   # Same five output categories; Baseline only
            ├── Prefab/    # Same five output categories; Baseline only
            └── Instagram/ # Empty placeholder in this snapshot
```

### 2.1 OpenDC output folder contents

Every experiment under `output-generator-test/` writes its files below:

```text
<experiment-name>/
└── raw-output/
    └── 0/                         # Scenario index 0
        └── seed=0/
            ├── cluster.parquet
            ├── dataCenter.parquet
            ├── host.parquet
            ├── powerSource.parquet
            ├── service.parquet
            └── meta/
                ├── battery.parquet
                ├── cluster.parquet
                ├── dataCenter.parquet
                ├── host.parquet
                ├── powerSource.parquet
                ├── simulation.parquet
                └── trackr.json
```

For **failure runs**, the exported run directory additionally contains `task.parquet`, and `meta/` additionally contains `task.parquet`. The archived No-Failure runs do not have those two task exports. This difference is intentional in the supplied experiment configurations: the failure configs export task-level failure/error information in addition to the normal host, cluster, data-centre, service and power-source outputs.

The `0/seed=0/` path means that the archived outputs represent scenario index 0 with initial seed 0. Each archived experiment configuration has one run; there are no multi-seed replications in this snapshot.

### 2.2 How to read the directory tree

Some folders contain repeated files for every city or workload. To keep the tree readable, the detailed file lists below use `<city>`, `<Workload>` and `<slug>` as explicit filename patterns rather than printing the same nine-city list repeatedly.

- `<city>` expands to: `amsterdam`, `brussels`, `dublin`, `frankfurt`, `helsinki`, `milan`, `paris`, `sofia`, `vienna`.
- `<Workload>` expands to: `Baseline`, `Low`, `High`, `Extreme`, `Bursty`, `CPU_Intensive`, `GPU_Intensive` where the corresponding run group contains that workload.
- `<slug>` expands to: `baseline`, `low`, `high`, `extreme`, `bursty`, `cpu_intensive`, `gpu_intensive`.

These are filename patterns for all files in the relevant directories, not omitted output categories.

### 2.3 Generated Python cache directories

The supplied `ThirstFlop_EU` archive also contains interpreter-generated bytecode caches. They are included here so the tree reflects the uploaded snapshot, but they are **not source files or required inputs**; Python recreates them when the modules are imported. They can safely be deleted and should generally be excluded from version control:

```text
ThirstFlop_EU/
├── __pycache__/
│   ├── experiment_config.cpython-314.pyc
│   ├── monthly_visualizations.cpython-314.pyc
│   └── water_pipeline.cpython-314.pyc
└── features/
    ├── european_water_stress/
    │   └── __pycache__/
    │       └── config.cpython-314.pyc
    └── rainwater_harvesting/
        ├── __pycache__/
        │   └── config.cpython-314.pyc
        └── src/
            └── __pycache__/
                └── tank_simulation.cpython-314.pyc
=======
# Data Center Water Consumption Evaluation Pipeline (OpenDC 3)

A trace-driven simulation and post-processing pipeline for evaluating multi-year (2020–2025) operational water footprints of cloud and HPC/AI data centers at daily granularity. **OpenDC 3** simulates IT compute execution, power draw, and fault recovery, while **`water_pipeline.py`** applies *ThirstyFLOPS* and *WaterSplit* mathematical models to compute direct cooling water, indirect grid water, scarcity-weighted impact, task completion rates, and liters per completed task.

---

## Repository Structure

```text
DC_Water_Consumption/
├── experiment.json                 # Baseline: DC-linear vs. DC-sqrt (2020–2025 daily)
├── exp_workloads.json              # Sweep: workload intensity, OOM/overload, DAGs, scaling
├── exp_failures.json               # Sweep: multi-scale outages, checkpointing, retry limits
├── topologies/                     # Server/cluster hardware & power models (linear, sqrt)
├── workloads/                      # Modular OpenDC trace workload definitions
├── failures/                       # Inline-trace failure timelines (minor to 36h rare outages)
├── exports/                        # Daily (24-hour) Parquet export configuration
├── generate_five_year_trace.py     # Generates baseline 5-year trace (traces/5yr-workload-2020-2025)
├── generate_workloads.py           # Generates 5 multi-phase, DAG, and overload traces
├── water_pipeline.py               # Post-processes all OpenDC outputs into water footprint CSVs
├── test_water_pipeline.py          # Unit tests for water model math & unit consistency
├── inspect_output.py               # Quick Parquet inspection utility
├── traces/                         # (Generated) Input Parquet traces for OpenDC
├── output/                         # (Generated) Raw OpenDC simulation outputs & trackr.json
└── results/                        # (Generated) Summary & daily water footprint CSV reports
>>>>>>> 3720159b3bf6c22d3eb3ac874da50e8793533f78
```

---

<<<<<<< HEAD
## 3. How the complete pipeline works

The main data path is a dependency chain. Each stage consumes files from the previous stage and creates files required by the next stage.

```text
experiment_config.py
       │
       ├── generate_year_trace.py
       │        └── traces/<workload>-workload/
       │              ├── tasks.parquet
       │              ├── fragments.parquet
       │              └── task_metadata.csv
       │
       ├── experiments/<condition>/<failure>/<workload>.json
       │        └── OpenDC run
       │              └── output-generator-test/<run-group>/<experiment>/raw-output/0/seed=0/
       │                    ├── host.parquet
       │                    ├── dataCenter.parquet
       │                    ├── service.parquet
       │                    ├── cluster.parquet
       │                    ├── powerSource.parquet
       │                    └── task.parquet (failure runs)
       │
       └── experiment_config.py selects the matching run
                │
                ├── weather_data/2023/WUE_Values/<city>_...csv
                ├── PUE values in water_pipeline.py
                ├── EWIF values in water_pipeline.py
                └── water_pipeline.py
                       └── results/<run-group>/
                             ├── HourlyCSV/<Workload>/
                             ├── DailyCSV/<Workload>/
                             └── AnnualCSV/<Workload>/
                                      │
                                      └── monthly_visualizations.py
                                             ├── MonthlyCSV/<Workload>/
                                             └── Charts/<Workload>/

Independent / downstream analyses:

EWIF source CSV -> ewif_calculator.py -> results/EWIF/*.csv

No_Failure Baseline AnnualCSV + MonthlyCSV + WEI+ input
    -> EWSCA load_data.py -> analyse_data.py -> visualize.py

ERA5-Land precipitation/snowfall -> Rainwater validation/processing
    -> hourly/daily/monthly rainfall -> tank simulation
    -> sensitivity + optimization -> charts/tables
```

### 3.1 Stage 1 — configure the experiment

`ThirstFlop_EU/experiment_config.py` is the shared selection file used by the generator and the water scripts. It contains:

- `WORKLOAD_NAME` and `WORKLOAD_SLUG` — the workload being generated or analysed;
- `STRESS_LEVEL` — the task-arrival intensity used by the generator;
- `FAILURE_MODEL` — `none`, `trace` or `prefab` in the project setup;
- `FAILURE_LABEL` — `Facebook`, `Netflix` or `Prefab` when failure injection is active;
- `RUN_GROUP` — dynamically resolves to `No_Failure` or `Failure/<label>`;
- `EXPERIMENT_NAME` — the folder name expected beneath `output-generator-test/`;
- `SCENARIOS` — currently `[0]` for the main water calculations.

The saved configuration in the supplied snapshot is:

```python
WORKLOAD_NAME = "Baseline"
WORKLOAD_SLUG = "baseline"
STRESS_LEVEL = "moderate"
FAILURE_MODEL = "prefab"
FAILURE_LABEL = "Prefab"
SCENARIOS = [0]
```

That selects **Baseline + Prefab + Scenario 0**. It is not a universal setting for every run. Before processing any other OpenDC output, change the values so the selected workload and failure condition match the exact experiment that was run.

### 3.2 Stage 2 — generate a workload trace

`generate_year_trace.py` reads `WORKLOAD_NAME`, `WORKLOAD_SLUG` and `STRESS_LEVEL` from `ThirstFlop_EU/experiment_config.py`. It creates a 365-day synthetic trace for 2023 and writes the three trace files under the repository-root `traces/` directory.

The generator is deterministic for the same code and settings because it uses random seed `42`. It creates resource-demand fragments at 15-minute resolution. Section 5 explains the workload design and all seven workload variants in detail.

### 3.3 Stage 3 — run OpenDC

The selected JSON file under `experiments/` points OpenDC to the appropriate workload trace and describes the topology, resource allocation, power models, exports and (where applicable) failure model.

OpenDC executes the experiment and writes raw Parquet results to:

```text
output-generator-test/<RunGroup>/<ExperimentName>/raw-output/0/seed=0/
```

These Parquet files are the source for energy extraction and task-completion metadata in the water pipeline. They are **not** the final water-consumption outputs.

### 3.4 Stage 4 — convert OpenDC energy into interval IT energy

`water_pipeline.py` reads `host.parquet` and `dataCenter.parquet` from the selected OpenDC run.

1. Host records contain cumulative energy counters. The pipeline validates repeated host snapshots, deduplicates them and aggregates the four hosts once per timestamp.
2. The difference between successive cumulative host-energy measurements gives the energy consumed during an interval.
3. Joules are converted into kWh using `1 kWh = 3,600,000 J`.
4. Data-centre cumulative energy is aggregated independently and compared against the host total as a consistency check. It is **not added** to host energy again.
5. The pipeline expects the four configured hosts and checks that the 2023 interval series contains 8,760 hourly interval starts.
6. The final interval may be shorter than a full hour. Its actual duration and measured energy are retained.
7. Intervals associated with post-year task drain are excluded from the 2023 reporting period.

Weather/WUE data is joined to each energy interval using the interval's **start timestamp in UTC**. The pipeline records this alignment convention in the annual output.

### 3.5 Stage 5 — calculate direct and indirect water

For each of the nine locations, the pipeline combines:

- interval IT energy from OpenDC;
- hourly direct WUE from `weather_data/2023/WUE_Values/`;
- a fixed national PUE benchmark;
- a fixed national EWIF benchmark.

The direct and indirect calculations are described in Section 7. The result is one set of hourly, daily and annual estimates for each city, for the selected OpenDC workload and failure condition.

### 3.6 Stage 6 — aggregate monthly results and create animations

`monthly_visualizations.py` reads the daily CSV files produced by `water_pipeline.py`. It aggregates the daily values by country/city and month, writes one monthly summary CSV for the selected workload and scenario, and produces three GIF animations:

- direct water for hours where the direct WUE model is supported;
- indirect water for the complete month;
- total water for the same WUE-supported hours as the direct calculation.

It does not read raw OpenDC Parquet files and does not recalculate IT energy or WUE.

### 3.7 Stage 7 — optional analysis features

- **EWIF calculator:** independently reproduces country-level annual EWIF values from the Ember generation dataset. Its outputs are saved under `results/EWIF/`.
- **EWSCA:** consumes the No-Failure Baseline annual and monthly water results plus the curated WEI+ source table. It does not rerun OpenDC or the water model.
- **Rainwater Harvesting:** uses a separate precipitation/snowfall dataset and does not depend on OpenDC or the main operational water results.

---

## 4. Detailed directory and file guide

This section explains the purpose of each project file and each data/output area.

### 4.1 Repository-root files

| Path | Role in the project |
|---|---|
| `generate_year_trace.py` | Creates the synthetic 2023 workload traces. Reads the selected workload and stress settings from `ThirstFlop_EU/experiment_config.py`. |
| `experiment.json` | Additional root-level OpenDC experiment definition with both `DC-linear` and `DC-sqrt` topologies. It is separate from the 16 workload/failure JSON configurations. Its trace reference must be checked, as described in Section 6. |
| `experiments/` | The 16 workload/failure experiment JSON files used in the archived experiment matrix. |
| `failure_traces/` | The two trace-based failure input datasets: Facebook and Netflix. |
| `traces/` | The seven generated workload trace sets consumed by OpenDC. |
| `output-generator-test/` | Raw OpenDC simulation outputs for the 16 archived runs. |
| `ThirstFlop_EU/` | Water modelling, weather data, EWIF, derived results and the two additional analysis features. |

The OpenDC framework itself supplies the simulator, CLI, Gradle build files and related libraries. The project-specific files above extend that repository; they are not a replacement for the OpenDC source tree.

### 4.2 `traces/` — contents of every workload folder

Each of the seven folders contains the same three file types:

| File | What it contains | Used by |
|---|---|---|
| `tasks.parquet` | Task-level workload records, including IDs, submission times, durations and requested resource capacity. | OpenDC trace workload input. |
| `fragments.parquet` | Time-fragmented resource-demand profiles for tasks, including CPU and GPU usage values. | OpenDC task execution and resource-demand simulation. |
| `task_metadata.csv` | Additional descriptive fields such as application class, task duration, resource-use profile and whether a spike was active when the task arrived. | Workload validation, profiling and analysis; it is supplementary to the two Parquet trace files. |

The workload folders are `baseline-workload`, `low-workload`, `high-workload`, `extreme-workload`, `bursty-workload`, `cpu_intensive-workload` and `gpu_intensive-workload`.

### 4.3 `experiments/` — experiment JSONs

Each JSON file is a configuration for a particular workload and run condition. It defines the selected workload trace, topology, allocation policy, power source, export settings and failure model if one is enabled.

- `experiments/No_Failure/` contains seven JSONs, one per workload.
- `experiments/Failure/Facebook/` contains seven JSONs, one per workload.
- `experiments/Failure/Netflix/` contains the Baseline JSON only.
- `experiments/Failure/Prefab/` contains the Baseline JSON only.
- `experiments/Failure/Instagram/` is empty in the supplied snapshot; there is no Instagram experiment JSON here.

Do not treat the folder names as a complete list of built-in OpenDC failure capabilities. They describe the experiment inputs actually included in this repository snapshot.

### 4.4 `failure_traces/` — failure input Parquet files

| File | Contents |
|---|---|
| `Facebook_user_reported.parquet` | Facebook trace-based failure records. The supplied file contains 4,069 rows. |
| `Netflix_user_reported.parquet` | Netflix trace-based failure records. The supplied file contains 3,388 rows. |

Both files contain `failure_interval`, `failure_duration` and `failure_intensity`. The project files do not declare a human-readable unit in the column names, so units should not be inferred from the field names alone. The trace-based experiment JSONs configure the trace to start at its beginning, not repeat, and specify a maximum of 10 failures for the experiment.

### 4.5 `output-generator-test/` — raw OpenDC results

Each of the 16 configured experiment runs has its own output folder. The `raw-output/0/seed=0/` layout and its Parquet files are described in Section 2.1.

The principal files are:

| File | Purpose in this study |
|---|---|
| `host.parquet` | Host-level cumulative energy and operational measurements. The water pipeline uses the host energy counters to derive IT energy. |
| `dataCenter.parquet` | Data-centre-level measurements; used as an independent energy consistency check. |
| `cluster.parquet` | Cluster-level simulation measurements. |
| `powerSource.parquet` | Power-source simulation output. |
| `service.parquet` | Service-level task/service measurements. |
| `task.parquet` | Task-level output exported for failure experiments in this snapshot. |
| `meta/host.parquet` | Host metadata associated with the IDs in the output data. |
| `meta/dataCenter.parquet` | Data-centre metadata. |
| `meta/cluster.parquet` | Cluster metadata. |
| `meta/powerSource.parquet` | Power-source metadata. |
| `meta/battery.parquet` | Battery metadata. |
| `meta/simulation.parquet` | Simulation metadata. |
| `meta/task.parquet` | Task metadata for failure experiments. |
| `meta/trackr.json` | OpenDC run-tracking information. |

In the current model, host energy is the IT-energy source. The data-centre counter is a validation comparison, not another energy quantity to add. The raw Parquet outputs remain under `output-generator-test/`; derived water CSVs are written separately under `ThirstFlop_EU/results/`.

### 4.6 `ThirstFlop_EU/` — primary source files

| File | Detailed responsibility and dependency |
|---|---|
| `experiment_config.py` | Central run selector. Determines workload, stress level, failure model/label, output group, experiment folder name and scenario list. It must match the OpenDC output intended for post-processing. |
| `water_pipeline.py` | Main calculation pipeline. Reads OpenDC Parquet output and city WUE CSVs, reconstructs hourly energy intervals, checks host/data-centre energy consistency, calculates direct and indirect water, and writes hourly, daily and annual CSVs. It contains the nine location configurations and their PUE/EWIF constants. |
| `monthly_visualizations.py` | Reads the daily output CSVs, groups them by month, writes monthly summary CSVs and creates the three GIF animations. It reads the shared experiment configuration to locate the correct result group and workload. |
| `README.md` | This document: full project architecture, methodology, run instructions, assumptions and file guide. |

### 4.7 `ThirstFlop_EU/EWIF/`

| File | Role |
|---|---|
| `ewif_calculator.py` | Filters the Ember yearly generation data for the requested year, maps source rows to the project coefficient set, computes a generation-weighted EWIF for each country and writes summary/detail CSVs. It validates required columns, source rows and the reconciliation between mapped generation and total generation. |
| `release_generation_yearly_lower.csv` | Ember Yearly Electricity Data extract used as the electricity-generation mix input. The supplied CSV covers multiple years; the calculator selects 2023 for the current study. |

The calculator covers Austria, Belgium, Bulgaria, Finland, France, Germany, Ireland, Italy, Netherlands, Luxembourg, Poland, Portugal, Spain and Sweden. The five countries beyond the main nine are EWIF-only locations in this project snapshot.

**Important dependency detail:** the current `water_pipeline.py` location configuration contains the nine EWIF values as constants. The calculator writes independent CSV outputs in `results/EWIF/`, but the main pipeline does not automatically load those CSVs. If the EWIF calculator is rerun and values change, update the corresponding constants and source notes in `water_pipeline.py` before rerunning the main water model.

### 4.8 `ThirstFlop_EU/weather_data/2023/`

There are three stages of weather data for each of the nine cities:

| Directory | Files | Purpose |
|---|---|---|
| `raw/<city>/` | `<city>_era5_2023.nc` | Raw ERA5-Land NetCDF weather input retained for the city. |
| `processed/` | `<city>_2023_hourly_weather.csv` | Hourly city weather series, including air temperature, dew-point temperature, relative humidity and wet-bulb fields. |
| `WUE_Values/` | `<city>_2023_fixed_approach_wue.csv` | Weather series augmented with the Sen Gupta Fixed Approach WUE value and model-domain metadata; this is what `water_pipeline.py` reads. |

The supplied processed weather CSVs include fields such as `air_temperature_c`, `dewpoint_temperature_c`, `relative_humidity_pct`, `relative_humidity_for_stull_pct`, `wet_bulb_temperature_c`, `wet_bulb_temperature_f`, `stull_within_published_domain` and `stull_rh_clipped`. The WUE CSVs additionally include `fixed_approach_wue_l_per_kwh`, `fixed_approach_domain_valid`, `cooling_tower_efficiency_lambda` and `direct_wue_model`.

**Reproducibility note:** the supplied archive contains the raw NetCDF files and the processed weather/WUE CSVs, but it does not contain a standalone script that rebuilds the `processed/` and `WUE_Values/` CSVs from the raw NetCDF files. The current water pipeline consumes the already-derived WUE CSVs. A user who wants to regenerate that preprocessing stage from raw weather must preserve or recreate the missing weather-preparation/WUE-generation step; the exact dew-point-to-relative-humidity implementation is not recoverable from `water_pipeline.py` alone.

### 4.9 `ThirstFlop_EU/results/` — main water model outputs

The output hierarchy separates the run condition from the workload:

```text
results/
├── EWIF/
│   ├── country_ewif_detail_2023.csv
│   └── country_ewif_summary_2023.csv
│
├── No_Failure/
│   ├── HourlyCSV/<Workload>/
│   ├── DailyCSV/<Workload>/
│   ├── MonthlyCSV/<Workload>/
│   ├── AnnualCSV/<Workload>/
│   └── Charts/<Workload>/
│
└── Failure/
    ├── Facebook/
    │   ├── HourlyCSV/<Workload>/
    │   ├── DailyCSV/<Workload>/
    │   ├── MonthlyCSV/<Workload>/
    │   ├── AnnualCSV/<Workload>/
    │   └── Charts/<Workload>/
    ├── Netflix/   # Baseline only
    ├── Prefab/    # Baseline only
    └── Instagram/ # Empty in this snapshot
```

For each available workload:

- **HourlyCSV:** nine files named `hourly_water_scenario_0_<slug>_<city>.csv`, one per city. These retain interval timestamps, energy, weather, WUE/domain flags and the direct/indirect water fields used in the calculation.
- **DailyCSV:** nine files named `daily_water_scenario_0_<slug>_<city>.csv`, one per city. These aggregate the hourly intervals by UTC day while retaining supported-hour coverage and the distinct direct/indirect accounting fields.
- **MonthlyCSV:** one file named `monthly_water_summary_scenario_0_<slug>.csv`. It contains nine locations across 12 months (108 city-month rows in the archived outputs).
- **AnnualCSV:** one file named `annual_water_summary_scenario_0_<slug>.csv`. It contains one row per city (nine rows in the archived outputs), with annual energy, completed tasks, WUE coverage, direct supported-hour water, indirect full-year water, supported-hour indirect water, supported-hour total water, PUE, EWIF and source/assumption metadata.
- **Charts:** three GIFs named `direct_scenario_0_<slug>.gif`, `indirect_scenario_0_<slug>.gif` and `total_scenario_0_<slug>.gif`.

The No-Failure and Facebook groups contain all seven workloads. Netflix and Prefab each contain Baseline only. Instagram has no results. The monthly CSVs and GIFs are created by `monthly_visualizations.py`; hourly, daily and annual CSVs are created by `water_pipeline.py`.

---

## 5. Synthetic workload design and workload experiments

The experiment strategy was to **keep the data-centre infrastructure fixed and vary the workload first**. This isolates the effect of workload characteristics on resource usage, energy consumption and the water model. Architecture/power-model comparisons were kept as a separate experiment axis rather than mixed into the 16-run workload/failure matrix.

### 5.1 How the normal synthetic workload works

`generate_year_trace.py` does not create a flat, constant load. It generates a synthetic year with several independent time and application patterns:

- **Year and interval:** 1 January 2023 through the end of 2023, with 15-minute resource-demand fragments.
- **Random seed:** 42, so the same settings produce a repeatable synthetic trace.
- **Arrivals:** Poisson arrivals are generated in each 15-minute slot. Arrival times are jittered within their slot rather than all occurring exactly on the quarter-hour.
- **Application mix:** five application classes are sampled using configured probabilities: web (35%), batch (20%), AI training (15%), AI inference (20%) and HPC (10%) for the general mixed profile.
- **Task durations and demand:** each application type has its own duration range and CPU/GPU utilisation range. Task fragments contain resource demand during execution, with small random changes between fragments.
- **Daily cycle:** demand has a sinusoidal day/night pattern, with a multiplier ranging approximately from 0.70 to 1.30 and higher demand around the middle of the day.
- **Weekly cycle:** weekdays use multiplier 1.0, Saturday 0.65 and Sunday 0.55.
- **Seasonal workload cycle:** a smooth annual multiplier varies approximately from 0.88 to 1.12. This is a synthetic workload-demand pattern; it is **not** derived from outdoor temperature and is not the cooling-weather input.
- **Random spikes:** normal workload generation can introduce occasional random bursts. The default configuration gives a 0.15 probability per day of a spike, multiplies arrivals by 3 during the spike and increases resource utilisation of arriving tasks by 1.20. Normal spike durations range from 15 to 60 minutes.
- **Year boundary markers:** two small marker tasks anchor the beginning and end of the calendar-year trace without shifting the original workload timestamps. The generator validates task IDs, fragment durations, positive durations, resource bounds and ordering.

The generator's workload resource reference values are 32 CPU cores at 2,500 MHz each (80,000 MHz aggregate CPU capacity), 65,536 MiB memory and 2,560 GPU units at 1,500 MHz each (3,840,000 MHz aggregate GPU capacity). These are trace-generation resource values; they should not be confused with the physical per-host specifications in the OpenDC topology.

### 5.2 Arrival-rate settings

The base arrival-rate setting is applied before the daily, weekly, seasonal and random-spike multipliers:

| Stress setting | Base task arrivals per hour |
|---|---:|
| `low` | 0.75 |
| `moderate` | 2.0 |
| `high` | 5.0 |
| `extreme` | 8.0 |

`Baseline` uses the moderate setting in the saved project configuration. The Low, High and Extreme traces use the corresponding stress settings when they are generated. `STRESS_LEVEL` is a separate setting from `WORKLOAD_NAME`; the generator does not automatically infer every stress setting just from the workload name. When regenerating those traces, set both values correctly in `experiment_config.py`.

### 5.3 The seven workload variants

The archived experiment matrix contains the following workload variants. The normal arrival-intensity profiles are introduced first, followed by specialised profiles.

| Workload | What changes from the general baseline | What the experiment investigates |
|---|---|---|
| **Baseline** | Moderate base arrival intensity and the general mixed application mix. | Reference workload for water and energy comparison. |
| **Low** | Base arrival intensity is reduced to 0.75 arrivals/hour before temporal multipliers. | Effect of a lighter task load. |
| **High** | Base arrival intensity is increased to 5 arrivals/hour. | Effect of heavier task arrivals and utilisation. |
| **Extreme** | Base arrival intensity is increased to 8 arrivals/hour. | Behaviour under the highest configured arrival intensity. |
| **Bursty** | Uses its own base rate (1.82 arrivals/hour) and much stronger, longer spikes. | Effect of workload concentration in time, not just average load. |
| **CPU_Intensive** | Overrides the application CPU utilisation profiles upwards and disables GPU use for the workload tasks. | Effect of CPU-heavy work with little or no GPU demand. |
| **GPU_Intensive** | Changes the application weights and CPU/GPU profiles to favour AI training, AI inference and HPC GPU demand. | Effect of accelerator-heavy workloads. |

#### General mixed application profiles

| Application | Sampling weight | Duration range | CPU utilisation range | GPU utilisation range |
|---|---:|---:|---:|---:|
| Web | 35% | 15–60 min | 20–45% | 0–2% (not a GPU task) |
| Batch | 20% | 30–180 min | 55–85% | 0% |
| AI training | 15% | 60–360 min | 35–60% | 65–95% |
| AI inference | 20% | 15–60 min | 25–50% | 35–70% |
| HPC | 10% | 60–240 min | 70–95% | 25–60% |

#### CPU-intensive profile

The CPU-intensive setting raises CPU utilisation ranges across the application types. It also sets GPU utilisation to zero and marks the applications as not requesting GPU resources. The objective is to change the CPU/GPU composition of demand while retaining the same simulated infrastructure.

#### GPU-intensive profile

The GPU-intensive setting changes both application selection weights and resource ranges:

| Application | Sampling weight | CPU utilisation range | GPU utilisation range |
|---|---:|---:|---:|
| Web | 10% | 20–40% | 0% |
| Batch | 10% | 40–60% | 0% |
| AI training | 35% | 25–45% | 80–95% |
| AI inference | 30% | 20–40% | 70–90% |
| HPC | 15% | 40–60% | 65–85% |

#### Bursty profile

The Bursty variant uses a base rate of 1.82 task arrivals/hour, increases the per-day spike probability to 0.25, multiplies arrivals by 6 during an active spike and extends spike durations to 60–180 minutes. It is designed to create longer and stronger workload bursts than the normal stochastic spikes present in the other profiles.

### 5.4 What was varied and what was held constant

For the primary workload comparisons:

**Varied:**

- task-arrival intensity (Low, Baseline/Moderate, High, Extreme);
- timing concentration (Bursty);
- the CPU/GPU composition and application demand profiles (CPU_Intensive, GPU_Intensive);
- failure condition in the separate failure experiment matrix.

**Held constant:**

- the OpenDC DC-linear infrastructure;
- the number of hosts and per-host hardware;
- the allocation policy;
- the export interval and simulation year;
- the power-model family (Scenario 0, linear CPU/GPU model) in the 16 archived workload/failure experiment configurations.

This makes the comparison a workload/failure study on a fixed simulated platform, not a simultaneous architecture optimisation study.

---

## 6. OpenDC topology, power scenarios and experiment matrix

### 6.1 Fixed infrastructure used by the archived workload/failure runs

The 16 workload/failure JSON files under `experiments/` use the same `DC-linear` topology:

| Component | Configuration |
|---|---|
| Data centre | One data centre |
| Cluster | One cluster, `C01` |
| Hosts | Four compute hosts |
| CPU per host | 96 cores at 2.5 GHz |
| Memory per host | 384 GiB |
| GPUs per host | Two GPUs |
| GPU configuration | 5,120 GPU cores at 1.5 GHz, 32 GiB GPU memory and 900 GB/s bandwidth per GPU |
| CPU power model | Linear; 120 W idle and 400 W maximum per host CPU |
| GPU power model | Linear; 50 W idle and 300 W maximum per GPU |
| Resource distribution | `maxMinFairness` for CPU and GPU |
| Allocation policy | `ProvisionedCpuGpuCores` |
| Power source | Regional grid |
| OpenDC export cadence | One-hour interval |

The key control is that the topology and power model are the same across the archived workload/failure JSON files. Differences in the outputs can therefore be examined in relation to the selected workload or failure injection, subject to the model's other fixed assumptions.

### 6.2 Scenario 0 and Scenario 1

The project notes describe two power-model scenarios for a separate controlled comparison:

| Property | Scenario 0: `DC-linear` | Scenario 1: `DC-sqrt` |
|---|---|---|
| Data-centre topology | Same | Same |
| Clusters / hosts | 1 cluster / 4 hosts | 1 cluster / 4 hosts |
| CPU, GPUs and memory | Same hardware | Same hardware |
| Allocation policy | Same | Same |
| Workload trace | Same | Same |
| CPU power model | Linear | Square-root |
| GPU power model | Linear | Square-root |
| Idle / maximum power values | Same configured endpoints | Same configured endpoints |

The intention is to isolate the effect of the CPU/GPU power-model curve while leaving the hardware and workload unchanged.

**Important distinction:** the 16 archived workload/failure experiment JSON files use Scenario 0 (`DC-linear`). The separately supplied root-level `experiment.json` defines both `DC-linear` and `DC-sqrt`, but it is not the same configuration set as the 16 workload/failure runs. The current water configuration has `SCENARIOS = [0]`, so the main water pipeline processes Scenario 0 only.

**Trace-path warning:** the reviewed root-level `experiment.json` points to `traces/year-workload`, while the supplied trace archive contains the seven named `*-workload` folders (for example `traces/baseline-workload`). The workload-specific JSON files under `experiments/` point to the named workload folders. Before running the root-level `experiment.json`, correct or verify its trace path.

### 6.3 Archived experiment matrix

The supplied configuration and output snapshot contains 16 runs:

| Run group | Workloads | Failure mechanism/input | Number of runs |
|---|---|---|---:|
| No Failure | Baseline, Low, High, Extreme, Bursty, CPU_Intensive, GPU_Intensive | No failure model | 7 |
| Facebook | Baseline, Low, High, Extreme, Bursty, CPU_Intensive, GPU_Intensive | Trace-based; `Facebook_user_reported.parquet` | 7 |
| Netflix | Baseline | Trace-based; `Netflix_user_reported.parquet` | 1 |
| Prefab | Baseline | OpenDC prefab model `G5k06Exp` | 1 |
| **Total** |  |  | **16** |

Every archived experiment uses one run with initial seed 0. The failure configurations specify a maximum of 10 failures. Facebook and Netflix trace configurations start at the beginning of their supplied trace and do not repeat it.

### 6.4 Why the failure matrix is asymmetric

The repository records a broad **Facebook × workload** sweep: all seven workload profiles are paired with the Facebook trace. Netflix and Prefab have Baseline-only configurations. The practical experimental interpretation is:

- Facebook is the trace-based failure condition used to study how the full workload set behaves under one common failure trace.
- Netflix provides a second trace-based failure condition for a baseline comparison.
- Prefab provides a built-in OpenDC failure-model comparison for a baseline workload.

The supplied lab notes and JSON files document the implemented matrix, but they do not record a formal historical explanation for why Netflix and Prefab were not expanded to all seven workloads. The following is therefore an **experimental-design interpretation**, not a claim that the notes explicitly state this rationale:

- **Facebook as the broad trace-based sweep:** pairing Facebook with all seven workload profiles allows the team to study how changing the workload changes the outcome under one fixed trace-based failure source. It gives the main workload-by-failure comparison while keeping the failure input constant across those seven runs.
- **Netflix as a second trace-based reference:** running Netflix with Baseline adds a different trace-based failure profile without multiplying the entire workload matrix. It gives a reference comparison against Facebook under the same general Baseline workload, while not testing whether every workload responds similarly to Netflix failures.
- **Prefab as a different-mechanism reference:** Prefab uses OpenDC's built-in failure model rather than the supplied Facebook/Netflix trace files. Keeping the workload at Baseline allows the team to compare a built-in model with the trace-driven cases without also changing the workload profile.
- **Scope control:** a full matrix of seven workloads across No-Failure, Facebook, Netflix and Prefab would require 28 runs. The archived design contains 16 runs. It is a deliberate-looking reduction in experiment count, but its exact historical motivation is not written in the supplied notes.

Consequently, the strongest workload comparison is No-Failure versus Facebook across the seven workload variants. Netflix and Prefab support Baseline comparisons across failure inputs. The results should not be presented as a complete workload-by-all-failure-types factorial experiment.

### 6.5 Failure mechanisms and available trace sources

The failure setup distinguishes two OpenDC injection mechanisms and several trace sources:

1. **Prefab (`type: prefab`)** — OpenDC uses a predefined failure model. The project uses prefab name `G5k06Exp` for the Baseline Prefab run.
2. **Trace-based failures (`type: trace`)** — OpenDC reads an input failure trace. The lab setup refers to named trace sources such as Facebook, Instagram and Netflix, and can also use a custom user-supplied trace file.

The distinction is between the *mechanism* (prefab or trace) and the *trace dataset* (Facebook, Instagram, Netflix or a custom trace). The project snapshot includes only the Facebook and Netflix trace files and has actual runs for Facebook, Netflix and Prefab. `experiments/Failure/Instagram/` and corresponding output/results placeholders are empty; no Instagram configuration, trace file or simulation result is included in this archive. There is also no separate custom-trace experiment in the 16-run matrix. Those are available choices/possible extensions in the failure setup, not completed experiments in this snapshot.

The Facebook and Netflix failure Parquet files each contain the fields `failure_interval`, `failure_duration` and `failure_intensity`. The experiment JSON files also configure a maximum failure count, trace start at index zero and no trace repetition.

---

## 7. Operational water model: inputs, equations and implementation choices

The model is **ThirstyFLOPS-inspired**: it retains the direct-versus-indirect operational water accounting framework, but makes the direct cooling WUE component explicit and weather-driven using the Sen Gupta et al. Fixed Approach model.

### 7.1 Overall accounting framework

The operational water estimate is separated into:

\[
W_{operational} = W_{direct} + W_{indirect}
\]

The direct component represents cooling water consumed at the data centre. The indirect component represents water consumed in the electricity-generation process for the data-centre electricity supply.

The project does not add embodied water to this equation, and it does not apply the ThirstyFLOPS Water Scarcity Index (WSI) multiplier in the main model.

### 7.2 Hourly weather input: why city-level data is used

For direct cooling WUE, temperature and humidity are needed at hourly resolution. A national average temperature/humidity series would hide local climate conditions. The study therefore uses a representative city for each of the nine countries, chosen as a data-centre or emerging data-centre hub.

The source is **ERA5-Land hourly reanalysis** from the Copernicus Climate Data Store. The project notes describe downloading dry-bulb air temperature and dew-point temperature for each city. The archived raw NetCDF files are stored under `weather_data/2023/raw/`; the processed hourly values are stored under `weather_data/2023/processed/`.

The weather-to-WUE data path is:

```text
ERA5-Land hourly air temperature + dew-point temperature
        │
        ├── derive relative humidity from air temperature and dew point
        │
        ├── derive wet-bulb temperature from air temperature + relative humidity
        │      (the processed data carries Stull-method fields and validity flags)
        │
        └── apply the Sen Gupta Fixed Approach cooling-tower WUE model
               │
               └── weather_data/2023/WUE_Values/<city>_2023_fixed_approach_wue.csv
```

The processed CSVs show that the wet-bulb step uses Stull-related fields (`relative_humidity_for_stull_pct`, `stull_rh_clipped`, `stull_within_published_domain`). Stull's empirical equation expresses wet-bulb temperature as a function of dry-bulb temperature and relative humidity. The equation uses temperature in degrees Celsius, relative humidity in percent and arctangent arguments in radians:

\[
\begin{aligned}
T_w ={}& T\,\tan^{-1}\left[0.151977(RH+8.313659)^{1/2}\right] \\
&+\tan^{-1}(T+RH)-\tan^{-1}(RH-1.676331)\\
&+0.00391838\,RH^{3/2}\tan^{-1}(0.023101RH)-4.686035
\end{aligned}
\]

Here, `T` is air temperature in °C, `RH` is relative humidity in percent, and `T_w` is wet-bulb temperature in °C. The project CSV also stores wet-bulb temperature in Fahrenheit, which is the unit required by the Fixed Approach WUE polynomial. Stull (2011) gives a validity range and exceptions for some cold/low-humidity combinations; the project retains a published-domain flag rather than treating all derived wet-bulb values as equally supported.

The exact dew-point-to-relative-humidity preprocessing implementation is not included as a standalone source script in the supplied project archive. The preprocessed files retain the computed relative-humidity values, but a user rebuilding this conversion from raw NetCDF should preserve and document the exact saturation-vapour-pressure parameterisation used.

### 7.3 Why the direct model uses Sen Gupta's Fixed Approach

The ThirstyFLOPS paper gives the accounting relation for direct water as energy multiplied by WUE and describes WUE as a function of air temperature and humidity. That provides the overall model structure, but not one universal polynomial that can be applied to every data-centre cooling system.

The project therefore uses the explicitly specified **Fixed Approach** cooling-tower model from Sen Gupta et al. (2024), *A Dataset for Research on Water Sustainability*. This model provides a concrete wet-bulb-temperature-to-WUE relationship and an operating lower limit. It makes the direct-water calculation reproducible from the hourly weather inputs and selected cooling-system assumptions.

For the Fixed Approach:

\[
WUE_{fixed}(T_w) = \lambda\left(-0.0001896T_w^2 + 0.03095T_w + 0.4442\right)
\]

where:

- `T_w` is wet-bulb temperature in °F;
- WUE is in litres per kWh;
- the Fixed Approach lower wet-bulb operating limit is 30 °F;
- `lambda` is the cooling-tower efficiency multiplier;
- the project uses `lambda = 1.0`.

The direct WUE values are already present in `weather_data/2023/WUE_Values/`. The `water_pipeline.py` script loads and validates those values; it does not perform the dew-point/RH/wet-bulb/WUE preprocessing itself.

**This is not a problem converting humidity to wet-bulb temperature.** The sequence is: dew point and air temperature provide relative humidity; air temperature and relative humidity provide wet-bulb temperature; the Sen Gupta Fixed Approach then maps wet-bulb temperature to WUE. The modelling gap addressed by adding Sen Gupta is the explicit wet-bulb-to-WUE relationship, not the general psychrometric conversion from humidity to wet-bulb temperature.

### 7.4 Direct water calculation

For interval `t`:

\[
W_{direct,t} = E_{IT,t} \times WUE_{direct,t}
\]

where:

- `E_IT,t` is the IT energy consumed in that interval, in kWh;
- `WUE_direct,t` is the Fixed Approach WUE for that location and weather interval, in L/kWh;
- `W_direct,t` is direct cooling water, in litres.

The implementation evaluates the Fixed Approach only when wet-bulb temperature is at least 30 °F and the WUE input is valid. Hours below the 30 °F model limit remain unsupported: direct WUE and direct water remain missing (`NaN`), rather than being set to zero or extrapolated. The annual output records valid hours, out-of-domain hours and energy coverage.

### 7.5 Hourly IT energy from OpenDC

OpenDC exports cumulative `energy_usage` values for hosts and the data centre. The main pipeline:

1. reads each host's cumulative energy;
2. checks and removes repeated snapshots where appropriate;
3. sums the four host counters once per timestamp;
4. differences successive cumulative values to derive interval energy;
5. converts joules to kWh;
6. compares host aggregate energy with the independently exported data-centre energy.

The data-centre counter is a cross-check; adding it to the host total would double count energy. The pipeline uses a relative comparison tolerance of `1e-6` for the host/data-centre energy reconciliation.

The model also assumes:

\[
E_{heat-equivalent,t} \approx E_{IT,t}
\]

That is, **1 kWh of IT electricity is approximated as 1 kWh of heat to dissipate** for the cooling-water estimate. OpenDC does not provide a separate measured heat-flow stream in the output used by this pipeline. This is therefore an explicit modelling assumption.

### 7.6 PUE benchmark for indirect water

The main pipeline uses national average PUE values from the European Commission's data-centre reporting material, **COM(2026) 500 final, Section 2.2.1, Figure 2, page 7**. The figure reports national average PUE values from the first reporting period; the source material relates the first reporting cycle to calendar-year 2023 data.

PUE is dimensionless. It converts IT energy into estimated facility energy:

\[
E_{facility,t} = E_{IT,t}\times PUE_{country}
\]

The selected national values are fixed across all 8,760 intervals; they are not hourly or facility-specific PUE measurements from OpenDC.

| City | Country | PUE |
|---|---|---:|
| Amsterdam | Netherlands | 1.39 |
| Brussels | Belgium | 1.15 |
| Dublin | Ireland | 1.18 |
| Frankfurt | Germany | 1.39 |
| Helsinki | Finland | 1.17 |
| Milan | Italy | 1.46 |
| Paris | France | 1.55 |
| Sofia | Bulgaria | 1.46 |
| Vienna | Austria | 1.50 |

The PUE national averages are energy-weighted in the source material. The European Commission reporting material describes 681 data centres with reliable PUE data overall. The Bulgaria value (1.46) is flagged as based on fewer than three reporting data centres and must be interpreted cautiously.

### 7.7 EWIF calculation for electricity generation

Indirect water represents water consumed during the generation of the electricity used by the data centre. The project calculates a country-specific electricity water-footprint factor (EWIF) from the domestic electricity-generation mix.

The generation-weighted equation is:

\[
EWIF_c = \frac{\sum_s G_{c,s}\times EWF_s}{G_{c,total}}
\]

where:

- `G_c,s` is generation from electricity source `s` in country `c`;
- `EWF_s` is the source-specific electricity water-footprint coefficient in L/kWh;
- `G_c,total` is the country's total domestic electricity generation represented in the selected source data.

The project-selected coefficients are based on the ThirstyFLOPS source coefficients:

| Electricity source | EWF coefficient (L/kWh) |
|---|---:|
| Nuclear | 2.60 |
| Wind | 0.00 |
| Hydro | 17.00 |
| Solar | 0.06 |
| Bioenergy | 1.14 |
| Gas | 1.02 |
| Coal | 1.51 |
| Other fossil | 1.79 |
| Other renewables | 5.80 |

The calculator uses the 2023 generation data from `EWIF/release_generation_yearly_lower.csv` and applies the following mapping rules:

- onshore and offshore wind are combined into Wind;
- Ember's aggregate Coal row is used once, rather than adding overlapping coal subcategories on top of it;
- the required individual source categories are selected without also adding aggregate rows such as Renewables, Fossil, Clean or Total generation;
- the production-mix boundary is domestic generation; net imports are excluded;
- mapped source generation is reconciled against the total generation with a configured tolerance.

The current archived `country_ewif_summary_2023.csv` reports:

| Country | EWIF (L/kWh) | Country | EWIF (L/kWh) |
|---|---:|---|---:|
| Austria | 10.011195 | Belgium | 1.485840 |
| Bulgaria | 2.913376 | Finland | 4.519390 |
| France | 3.654173 | Germany | 1.474882 |
| Ireland | 1.131969 | Italy | 3.464702 |
| Netherlands | 0.744955 | Luxembourg | 1.511975 |
| Poland | 1.357873 | Portugal | 4.846173 |
| Spain | 2.409208 | Sweden | 7.641217 |

These are annual country factors, fixed across the 2023 hourly series. They do not represent hourly grid dispatch or imported electricity.

### 7.8 Indirect water calculation

For interval `t`:

\[
W_{indirect,t} = E_{IT,t}\times PUE_{country}\times EWIF_{country}
\]

The units are:

`kWh IT energy × dimensionless PUE × L/kWh EWIF = litres`.

The pipeline computes full-year indirect water for all valid IT-energy intervals because the indirect factor is a fixed annual country benchmark.

### 7.9 Combining direct and indirect water without mixing time coverage

The Fixed Approach is not valid for every wet-bulb interval. Therefore, the annual direct-water estimate covers supported hours only.

For the same supported hours:

\[
W_{total,supported} = W_{direct,supported} + W_{indirect,supported}
\]

The pipeline also reports full-year indirect water separately. It does **not** calculate a misleading full-year total by adding supported-hour direct water to full-year indirect water, because those quantities cover different time periods.

The annual and monthly results retain distinct fields for:

- direct water over WUE-supported hours;
- indirect water over the complete year/month;
- indirect water restricted to the same WUE-supported hours;
- total direct-plus-indirect water over WUE-supported hours;
- direct-WUE valid hours and coverage.

This distinction is important when comparing cities with different weather and different numbers of valid direct-WUE hours.

---

## 8. How ThirstyFLOPS is adapted in this project

The project does not claim to implement every part of ThirstyFLOPS. It adopts the operational accounting framework and makes selected components concrete for the European OpenDC experiment.

| Component | ThirstyFLOPS framework | This project implementation |
|---|---|---|
| Direct water | IT energy multiplied by direct WUE; WUE depends on local weather. | Sen Gupta et al. Fixed Approach with hourly city wet-bulb weather and a 30 °F lower limit. |
| Indirect water | IT energy multiplied by PUE and the energy-generation water footprint. | Same accounting form, with 2023 country PUE and generation-weighted EWIF. |
| Electricity mix | Energy-source mix and source-specific EWF coefficients. | Ember 2023 domestic generation mix and the project-selected source coefficients. |
| Temporal detail | Can use time-varying input factors. | Hourly IT energy and direct WUE; PUE and EWIF are fixed annual country benchmarks. |
| Embodied water | Included in the broader total water-footprint framework. | Excluded from the modelled scope. |
| Water scarcity | ThirstyFLOPS includes a WSI-based scarcity-weighting option. | WSI is not multiplied into the main water estimate. EWSCA compares against WEI+ as separate context. |

The key direct-model decision was to avoid leaving WUE as an unspecified function of weather. Sen Gupta et al. provide two explicit cooling-tower modes; this project chooses **Fixed Approach**. It uses the associated model equation and 30 °F lower limit, with `lambda = 1.0`.

EWSCA should not be described as a replacement for the ThirstyFLOPS WSI calculation. EWSCA answers a different question: it places physical water estimates alongside annual and seasonal regional water-stress indicators without multiplying the water volume by a scarcity weight.

---

## 9. Additional feature 1 — European Water-Stress Contextual Analysis (EWSCA)

**Feature folder:** `features/european_water_stress/`  
**Detailed documentation:** [`features/european_water_stress/EWSCA_README.md`](features/european_water_stress/EWSCA_README.md)

EWSCA compares the project's 2023 water estimates for the nine city locations with country-level water-stress indicators:

- annual WEI+ from Eurostat dataset `sdg_06_60`, using the actual 2023 annual value (`VAL_A`);
- peak-seasonal WEI+ and peak quarter from EEA material.

The feature's processing chain is:

```text
results/No_Failure/AnnualCSV/Baseline/annual_water_summary_scenario_0_baseline.csv
results/No_Failure/MonthlyCSV/Baseline/monthly_water_summary_scenario_0_baseline.csv
features/european_water_stress/data/input/wei_2023_country_stress.csv
        │
        ▼
src/load_data.py
        │  validates/joins annual, monthly and WEI+ inputs
        ▼
data/processed/
        │
        ▼
src/analyse_data.py
        │  annual, quarterly, peak-season and monthly contextual analysis
        ▼
results/tables/ + data/processed/
        │
        ▼
src/visualize.py
        │
        ▼
results/charts/
```

The feature includes:

- `config.py` — path, location and input configuration;
- `src/load_data.py` — loads and validates the main water model's Baseline annual/monthly outputs and the curated WEI+ input, checks joins and coverage, and writes processed context tables;
- `src/analyse_data.py` — generates annual, quarterly, peak-quarter and monthly analysis tables, with monthly/annual reconciliation checks;
- `src/visualize.py` — generates nine city monthly charts and four comparative charts;
- `data/input/wei_2023_country_stress.csv` — curated annual and peak-season WEI+ values and metadata;
- `data/processed/` — intermediate annual and monthly joined tables;
- `results/tables/` — annual, peak-season and quarterly analysis CSVs;
- `results/charts/` — country and comparative PNG charts plus contact sheets.

EWSCA uses the No-Failure Baseline Scenario 0 results. It does not automatically analyse every workload or failure result in the main archive. It is a contextual comparison, not a scarcity-weighted water-consumption calculation. Annual and seasonal WEI+ are country-level, while water results are associated with city-level locations; that spatial difference is an interpretation limitation. The 20% and 40% WEI+ reference lines are contextual markers, not universally agreed EU legal thresholds.

The archived EWSCA output inventory is:

| Directory | Exact files |
|---|---|
| `results/charts/countries/` | `amsterdam_monthly_water_2023.png`, `brussels_monthly_water_2023.png`, `dublin_monthly_water_2023.png`, `frankfurt_monthly_water_2023.png`, `helsinki_monthly_water_2023.png`, `milan_monthly_water_2023.png`, `paris_monthly_water_2023.png`, `sofia_monthly_water_2023.png`, `vienna_monthly_water_2023.png` |
| `results/charts/comparative/` | `annual_wei_comparison_2023.png`, `annual_wei_vs_direct_water_2023.png`, `peak_seasonal_wei_comparison_2023.png`, `peak_wei_vs_peak_quarter_direct_water_2023.png` |
| `results/charts/` | `country_charts_contact_sheet.png`, `comparative_charts_contact_sheet.png` |
| `results/tables/` | `annual_country_analysis_2023.csv`, `peak_season_country_analysis_2023.csv`, `quarterly_country_water_2023.csv` |
| `data/processed/` | `annual_country_context_2023.csv`, `monthly_country_analysis_2023.csv`, `monthly_country_context_2023.csv` |

---

## 10. Additional feature 2 — Rainwater Harvesting

**Feature folder:** `features/rainwater_harvesting/`  
**Detailed documentation:** [`features/rainwater_harvesting/README.md`](features/rainwater_harvesting/README.md)

Rainwater Harvesting is a separate 2023 weather-driven simulation for the same nine European locations. It does not consume OpenDC outputs and does not feed water back into the operational water model.

### 10.1 Source data and processing

The feature downloads or reads hourly ERA5-Land total precipitation and snowfall data. It retains the original city ZIP and NetCDF files under `data/raw/`, then validates and processes the files into hourly, daily and monthly rainfall CSVs under `data/processed/`.

A special 1 January 2024 boundary retrieval is included for every city. The processing logic drops the 1 January 2023 00:00 record from the source accumulation sequence (which refers to the previous hour), and uses the 1 January 2024 00:00 boundary value to form the last 2023 interval. This produces the expected 8,760 hourly intervals for 2023.

Precipitation values are converted from metres to millimetres. Tiny negative de-accumulation/precision artifacts with magnitude up to the configured `0.0001 mm` tolerance are clipped to zero; larger negatives trigger validation failure. The processing report and negative-value diagnostics are written to `results/tables/`.

The modelled liquid/non-snow precipitation input is:

\[
P_{liquid-proxy} = \max(P_{total,clean} - P_{snowfall,clean}, 0)
\]

This is a liquid/non-snow proxy, **not a direct rain-only observation**. Snowpack accumulation and snowmelt are not modelled.

### 10.2 Baseline rainwater tank

The baseline assumptions are illustrative, not measurements of an actual building:

| Parameter | Baseline value |
|---|---:|
| Roof area | 100 m² |
| Tank capacity | 5,000 L |
| Collection efficiency | 80% |
| Daily non-potable demand | 100 L/day |
| Initial tank storage | 0 L |
| Demand timing | Uniformly distributed across 24 hourly intervals |

The hourly inflow is:

\[
Q_t = P_t\times A_{roof}\times C
\]

With rainfall in mm, roof area in m² and collection efficiency `C`, the product is litres because 1 mm of precipitation over 1 m² equals 1 litre. The tank logic adds inflow, applies tank-capacity overflow, supplies demand and records unmet demand and end-of-interval storage.

### 10.3 Sensitivity analysis and optimization

The sensitivity analysis evaluates 576 parameter combinations per city:

- roof area: 50, 100, 150 and 200 m²;
- tank capacity: 1,000, 2,500, 5,000 and 10,000 L;
- collection efficiency: 70%, 80% and 90%;
- demand: 50, 100, 150 and 200 L/day;
- initial storage: 0%, 50% and 100% of tank capacity.

The optimizer uses the already generated sensitivity results and evaluates 90%, 95% and 99% demand-satisfaction targets. It uses roof-first and tank-first selection rules and reports feasible choices and Pareto-frontier options. It does not estimate construction costs, lifecycle cost, payback or an economically optimal system.

### 10.4 Rainwater feature files

| File | Purpose |
|---|---|
| `config.py` | Project paths, city coordinates, 2023 interval assumptions, baseline tank values and sensitivity-grid values. |
| `src/download_era5land_all_cities.py` | Downloads 2023 precipitation/snowfall source data for the nine cities. |
| `src/download_era5land_2024_boundary.py` | Downloads the 1 January 2024 boundary data needed to close the 2023 hourly series. |
| `src/validate_rainfall_data.py` | Validates the raw NetCDF parameters, time coverage, coordinates and expected 8,760-hour period. |
| `src/diagnose_negative_values.py` | Inspects negative de-accumulation values and records diagnostics. |
| `src/process_rainfall_data.py` | De-accumulates/cleans inputs, applies boundary handling, computes the liquid/non-snow proxy and writes hourly/daily/monthly city CSVs and reports. |
| `src/tank_simulation.py` | Runs the hourly tank water-balance simulation and writes hourly/daily/monthly city outputs and annual summaries. |
| `src/sensitivity_analysis.py` | Runs the 576-case-per-city full-factorial sensitivity experiment and summary/failure tables. |
| `src/optimize_tank_configurations.py` | Filters feasible sensitivity cases, builds Pareto-frontier options and selects roof-first/tank-first recommendations for the demand targets. |
| `src/visualize_results.py` | Reads simulation/optimization tables and produces the feature's five PNG charts and visualization summary. |

### 10.5 Raw rainwater files by city

Each city directory under `data/raw/` contains its 2023 ZIP and two downloaded NetCDF files (precipitation and snowfall), plus a `boundary_2024-01-01/` subdirectory with a boundary ZIP and two additional NetCDF files. The NetCDF filenames returned by the Climate Data Store are provider-generated identifiers; they are retained as downloaded.

| City | 2023 ZIP | 2023 precipitation NetCDF | 2023 snowfall NetCDF | 2024 boundary ZIP |
|---|---|---|---|---|
| Amsterdam | `amsterdam_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationsxxa63ic.nc` | `reanalysis-era5-land-timeseries-sfc-snow2vy1pc82.nc` | `amsterdam_era5land_boundary_2024-01-01.zip` |
| Brussels | `brussels_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitation9sge1ssx.nc` | `reanalysis-era5-land-timeseries-sfc-snowfq8el59m.nc` | `brussels_era5land_boundary_2024-01-01.zip` |
| Dublin | `dublin_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationxct47him.nc` | `reanalysis-era5-land-timeseries-sfc-snowzlm2si95.nc` | `dublin_era5land_boundary_2024-01-01.zip` |
| Frankfurt | `frankfurt_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationxzu2_otf.nc` | `reanalysis-era5-land-timeseries-sfc-snowtako53gt.nc` | `frankfurt_era5land_boundary_2024-01-01.zip` |
| Helsinki | `helsinki_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationu1zd_kll.nc` | `reanalysis-era5-land-timeseries-sfc-snow1b32nwpf.nc` | `helsinki_era5land_boundary_2024-01-01.zip` |
| Milan | `milan_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationob9gyzyb.nc` | `reanalysis-era5-land-timeseries-sfc-snowaw296cld.nc` | `milan_era5land_boundary_2024-01-01.zip` |
| Paris | `paris_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationmblz0x4m.nc` | `reanalysis-era5-land-timeseries-sfc-snowkok_mpaz.nc` | `paris_era5land_boundary_2024-01-01.zip` |
| Sofia | `sofia_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationly43x2uj.nc` | `reanalysis-era5-land-timeseries-sfc-snow6fus_f97.nc` | `sofia_era5land_boundary_2024-01-01.zip` |
| Vienna | `vienna_era5land_precipitation_snowfall_2023.zip` | `reanalysis-era5-land-timeseries-sfc-pressure-precipitation15whwkdq.nc` | `reanalysis-era5-land-timeseries-sfc-snowv59us16x.nc` | `vienna_era5land_boundary_2024-01-01.zip` |

The boundary subdirectories also contain the matching precipitation and snowfall NetCDF boundary files. Their exact downloaded names are retained in the archive alongside each city's boundary ZIP:

| City | Boundary precipitation NetCDF | Boundary snowfall NetCDF |
|---|---|---|
| Amsterdam | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationi32p3m1_.nc` | `reanalysis-era5-land-timeseries-sfc-snownfea_7ub.nc` |
| Brussels | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationre3clsfk.nc` | `reanalysis-era5-land-timeseries-sfc-snowo_coen2m.nc` |
| Dublin | `reanalysis-era5-land-timeseries-sfc-pressure-precipitation_ceql7v_.nc` | `reanalysis-era5-land-timeseries-sfc-snow7ayhmrty.nc` |
| Frankfurt | `reanalysis-era5-land-timeseries-sfc-pressure-precipitation7rpjmaq8.nc` | `reanalysis-era5-land-timeseries-sfc-snowpdpv8lq4.nc` |
| Helsinki | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationkf9l7d7f.nc` | `reanalysis-era5-land-timeseries-sfc-snowxfel607t.nc` |
| Milan | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationfme54xsj.nc` | `reanalysis-era5-land-timeseries-sfc-snowj9nw2ekh.nc` |
| Paris | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationty4px3cl.nc` | `reanalysis-era5-land-timeseries-sfc-snowhy0_f2no.nc` |
| Sofia | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationzjnvrjn2.nc` | `reanalysis-era5-land-timeseries-sfc-snowoqlo2ndh.nc` |
| Vienna | `reanalysis-era5-land-timeseries-sfc-pressure-precipitationh9caazpk.nc` | `reanalysis-era5-land-timeseries-sfc-snow_q5vz48x.nc` |

The processed rainfall CSVs follow these exact patterns for each of the nine city names listed in Section 1.1:

```text
 data/processed/hourly/<city>_rainfall_hourly_2023.csv
 data/processed/daily/<city>_rainfall_daily_2023.csv
 data/processed/monthly/<city>_rainfall_monthly_2023.csv
```

The tank simulation outputs follow the corresponding pattern:

```text
 results/simulations/hourly/<city>_tank_simulation_hourly_2023.csv
 results/simulations/daily/<city>_tank_simulation_daily_2023.csv
 results/simulations/monthly/<city>_tank_simulation_monthly_2023.csv
```

The archive contains nine files in each of these six city/time-resolution folders (54 processed/simulation CSVs in total).

The five Rainwater Harvesting charts are:

- `annual_city_performance.png`
- `monthly_overflow.png`
- `monthly_rainfall_vs_demand.png`
- `optimization_95pct_comparison.png`
- `tank_storage_curves.png`

The 15 CSV files in `results/tables/` are:

1. `negative_value_diagnostics_2023.csv`
2. `rainfall_annual_city_summary_2023.csv`
3. `rainfall_data_validation_2023.csv`
4. `rainfall_processing_report_2023.csv`
5. `tank_configuration_95pct_city_summary_2023.csv`
6. `tank_configuration_feasible_options_2023.csv`
7. `tank_configuration_optimization_2023.csv`
8. `tank_configuration_pareto_frontier_2023.csv`
9. `tank_sensitivity_all_scenarios_2023.csv`
10. `tank_sensitivity_city_summary_2023.csv`
11. `tank_sensitivity_failures_2023.csv`
12. `tank_sensitivity_reference_baseline_2023.csv`
13. `tank_simulation_annual_summary_2023.csv`
14. `tank_simulation_run_report_2023.csv`
15. `visualization_annual_summary_2023.csv`

---

## 11. Main output files: what they mean and where they go

### 11.1 Output path rules

The water pipeline writes results beneath:

```text
ThirstFlop_EU/results/<RUN_GROUP>/<OUTPUT_TYPE>/<WORKLOAD_NAME>/
```

where `RUN_GROUP` is `No_Failure` or `Failure/<Facebook|Netflix|Prefab>`, and `OUTPUT_TYPE` is `HourlyCSV`, `DailyCSV` or `AnnualCSV`. `monthly_visualizations.py` writes `MonthlyCSV` and `Charts` under the same run group and workload.

For example, the No-Failure Baseline files are:

```text
ThirstFlop_EU/results/No_Failure/
├── HourlyCSV/Baseline/hourly_water_scenario_0_baseline_<city>.csv
├── DailyCSV/Baseline/daily_water_scenario_0_baseline_<city>.csv
├── MonthlyCSV/Baseline/monthly_water_summary_scenario_0_baseline.csv
├── AnnualCSV/Baseline/annual_water_summary_scenario_0_baseline.csv
└── Charts/Baseline/
    ├── direct_scenario_0_baseline.gif
    ├── indirect_scenario_0_baseline.gif
    └── total_scenario_0_baseline.gif
```

Replace `No_Failure` with `Failure/Facebook`, `Failure/Netflix` or `Failure/Prefab` for the failure cases. Replace `Baseline` and `baseline` with the selected workload name and slug.

### 11.2 What the annual summary contains

The annual output includes, among other fields:

- year, scenario and scenario name;
- location, country, weather reference coordinates and simulation start;
- completed task count and full-year IT energy;
- direct WUE model, minimum wet-bulb temperature and cooling-tower `lambda`;
- valid direct-WUE hours, out-of-domain hours, hour coverage and energy coverage;
- direct water over supported hours;
- indirect water over the full year, supported hours and out-of-domain hours;
- total water over supported hours;
- PUE and its source note;
- EWIF and its source note;
- heat-load assumption, weather-energy alignment and host/data-centre energy difference.

The monthly output includes country/city, month number, interval count, valid WUE hours, direct supported-hour water, full-month indirect water, supported-hour total water and direct-WUE coverage. Daily and hourly outputs retain the finer-grained data behind those aggregates.

### 11.3 Reading the three monthly GIFs correctly

- `direct_*.gif` visualizes direct cooling water for WUE-supported hours only.
- `indirect_*.gif` visualizes indirect water across the full month.
- `total_*.gif` visualizes direct plus indirect water over WUE-supported hours only.

The direct and total animations do not represent an assumed full-year direct-water value for unsupported hours. Their coverage should be read alongside the plotted quantities.

---

## 12. Reproducing the project

All paths below are relative to the **repository root**. Use the same working directory for Windows, macOS and Linux because the OpenDC experiment files use relative paths.

### 12.1 Prerequisites

| Requirement | Purpose | Project environment / guidance |
|---|---|---|
| Git | Clone the OpenDC repository and version the project. | Required. |
| Java JDK | Runs OpenDC. | The project was run with Java 21. OpenDC's current installation guide requires Java 21 or newer. Install a JDK, not only a JRE. |
| Gradle wrapper | Builds the OpenDC CLI. | The project environment used Gradle 8.14.4. Use the repository's `gradlew`/`gradlew.bat` so the wrapper selects the configured version. |
| Python | Generates traces and runs post-processing/features. | Python 3.14.7 was used in the project environment. The archive does not include a pinned `requirements.txt`; package versions therefore need to be installed and verified in a local virtual environment. |
| Python packages | DataFrames, Parquet, NetCDF, plots and GIFs. | `numpy`, `pandas`, `pyarrow`, `matplotlib`, `Pillow`, `xarray`, `netCDF4`; `cdsapi` only when downloading new ERA5-Land files. |
| CDS API credentials | Downloads ERA5-Land data. | Required only to refresh the archived raw weather data. Keep credentials outside Git. |

The supplied project outputs and weather files are already present in the archive, so a user reproducing only the water calculations can skip the download stages and reuse them.

### 12.2 Clone/build OpenDC on Windows

From PowerShell in the OpenDC repository root:

```powershell
java -version
.\gradlew.bat :opendc-cli:installDist
```

The installed CLI is created under:

```text
opendc-cli/build/install/OpenDCExperimentRunner/bin/
```

Use the Windows launcher in that directory (`opendc.bat`) to validate and run experiments. If the repository already has a root-level OpenDC wrapper such as `opendc.bat`, use the wrapper supplied by that checkout.

### 12.3 Clone/build OpenDC on macOS or Linux

From Terminal in the OpenDC repository root:

```bash
java -version
chmod +x ./gradlew
./gradlew :opendc-cli:installDist
```

The Unix CLI is installed under:

```text
opendc-cli/build/install/OpenDCExperimentRunner/bin/opendc
```

You can invoke that executable directly or add its `bin` directory to your `PATH`.

### 12.4 Create the Python environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install numpy pandas pyarrow matplotlib Pillow xarray netCDF4 cdsapi
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install numpy pandas pyarrow matplotlib Pillow xarray netCDF4 cdsapi
```

`cdsapi` is not needed to process the already supplied data. If a Python/OS combination cannot install one of the packages, use a Python version supported by that package and rerun the validation steps below. The supplied project does not include an OS-specific locked environment file.

### 12.5 Run one No-Failure experiment

1. Set `WORKLOAD_NAME`, `STRESS_LEVEL`, `FAILURE_MODEL`, `FAILURE_LABEL` and `SCENARIOS` in `ThirstFlop_EU/experiment_config.py` to match the run. For No-Failure Baseline:

```python
WORKLOAD_NAME = "Baseline"
STRESS_LEVEL = "moderate"
FAILURE_MODEL = "none"
FAILURE_LABEL = "Prefab"  # ignored when FAILURE_MODEL == "none"
SCENARIOS = [0]
```

2. Generate or refresh the trace when needed:

```bash
python generate_year_trace.py
```

3. Validate and run the matching OpenDC JSON. Example for Baseline No-Failure:

**Windows PowerShell:**

```powershell
.\opendc-cli\build\install\OpenDCExperimentRunner\bin\opendc.bat validate .\experiments\No_Failure\experiment-baseline.json
.\opendc-cli\build\install\OpenDCExperimentRunner\bin\opendc.bat run .\experiments\No_Failure\experiment-baseline.json -o .\output-generator-test
```

**macOS / Linux:**

```bash
./opendc-cli/build/install/OpenDCExperimentRunner/bin/opendc validate ./experiments/No_Failure/experiment-baseline.json
./opendc-cli/build/install/OpenDCExperimentRunner/bin/opendc run ./experiments/No_Failure/experiment-baseline.json -o ./output-generator-test
```

4. Confirm the raw output exists under `output-generator-test/No_Failure/dc-water-365d-baseline/raw-output/0/seed=0/`.

5. Run the water model and monthly outputs:

```bash
python ThirstFlop_EU/water_pipeline.py
python ThirstFlop_EU/monthly_visualizations.py
```

### 12.6 Run another workload or failure case

For another workload, set the exact `WORKLOAD_NAME` and the matching `STRESS_LEVEL` if it is an arrival-intensity variant. For example:

| Workload | `WORKLOAD_NAME` | `STRESS_LEVEL` |
|---|---|---|
| Baseline | `Baseline` | `moderate` |
| Low | `Low` | `low` |
| High | `High` | `high` |
| Extreme | `Extreme` | `extreme` |
| Bursty | `Bursty` | `moderate` (the generator applies its own Bursty arrival/spike override) |
| CPU-intensive | `CPU_Intensive` | `moderate` unless deliberately testing another arrival level |
| GPU-intensive | `GPU_Intensive` | `moderate` unless deliberately testing another arrival level |

Then use the matching JSON under `experiments/No_Failure/` or `experiments/Failure/<type>/`. For the water calculations set the corresponding failure options in `experiment_config.py`:

```python
# Facebook trace example
FAILURE_MODEL = "trace"
FAILURE_LABEL = "Facebook"
SCENARIOS = [0]
```

For Netflix use `FAILURE_LABEL = "Netflix"`. For Prefab use `FAILURE_MODEL = "prefab"` and `FAILURE_LABEL = "Prefab"`. For No-Failure use `FAILURE_MODEL = "none"`.

**Do not run the water scripts with a mismatched configuration.** `water_pipeline.py` constructs the raw-output and result paths from `experiment_config.py`; it does not infer the intended experiment from the output folder. Before processing a run, verify the selected workload and failure group against the matching JSON and raw-output directory.

### 12.7 Re-run EWIF

From the repository root:

```bash
python ThirstFlop_EU/EWIF/ewif_calculator.py ThirstFlop_EU/EWIF/release_generation_yearly_lower.csv --year 2023
```

The calculator writes `country_ewif_summary_2023.csv` and `country_ewif_detail_2023.csv` beneath `ThirstFlop_EU/results/EWIF/`. Remember that the main water pipeline's EWIF constants are hardcoded in `water_pipeline.py`; update them manually if the recalculated values are to be used in a new run.

### 12.8 Run EWSCA

EWSCA requires the No-Failure Baseline Scenario 0 annual and monthly water outputs. Run, from the repository root:

```bash
python ThirstFlop_EU/features/european_water_stress/src/load_data.py
python ThirstFlop_EU/features/european_water_stress/src/analyse_data.py
python ThirstFlop_EU/features/european_water_stress/src/visualize.py
```

### 12.9 Run Rainwater Harvesting

If the archived raw data are present, download steps can be skipped. To rebuild the feature from raw inputs:

```bash
# Optional downloads; requires CDS API credentials
python ThirstFlop_EU/features/rainwater_harvesting/src/download_era5land_all_cities.py
python ThirstFlop_EU/features/rainwater_harvesting/src/download_era5land_2024_boundary.py

# Validate, diagnose and process input data
python ThirstFlop_EU/features/rainwater_harvesting/src/validate_rainfall_data.py
python ThirstFlop_EU/features/rainwater_harvesting/src/diagnose_negative_values.py
python ThirstFlop_EU/features/rainwater_harvesting/src/process_rainfall_data.py

# Run simulation, sensitivity, optimization and charts
python ThirstFlop_EU/features/rainwater_harvesting/src/tank_simulation.py
python ThirstFlop_EU/features/rainwater_harvesting/src/sensitivity_analysis.py
python ThirstFlop_EU/features/rainwater_harvesting/src/optimize_tank_configurations.py
python ThirstFlop_EU/features/rainwater_harvesting/src/visualize_results.py
=======
## Prerequisites

* **Java 21 (JDK 21):** Required to build and run the OpenDC 3 CLI cleanly via Gradle.
* **Python 3.10–3.13** (or Conda) with:
  * `pandas`
  * `numpy`
  * `pyarrow`

---

## 1. Environment Setup

### Build the OpenDC 3 CLI
Point `JAVA_HOME` to your JDK 21 installation and build the CLI distribution:

```bash
cd DC_Water_Consumption

# macOS (adjust path for Linux/Windows)
export JAVA_HOME=$(/usr/libexec/java_home -v 21)
export PATH="$JAVA_HOME/bin:$PATH"

./gradlew :opendc-cli:installDist
```

Create a shell alias for convenience:

```bash
OPENDC_BIN=$(find "$PWD/opendc-cli/build/install" -name "opendc" -type f | head -n 1)
alias opendc="$OPENDC_BIN"
```

*(To persist the alias across terminal sessions, add `alias opendc="<path-to-bin/opendc>"` to `~/.zshrc` or `~/.bashrc` and run `source ~/.zshrc`.)*

### Install Python Dependencies
```bash
python3 -m pip install pandas numpy pyarrow
```
*(Or with Conda: `conda install -y pandas numpy pyarrow`)*

---

## 2. Generate 5-Year Workload Traces (Python)

Generate the deterministic Parquet traces in `traces/` before running OpenDC:

```bash
# Baseline 5-year trace (used by experiment.json)
python3 generate_five_year_trace.py

# Multi-profile traces: low/high intensity, OOM overload, large/long jobs, and DAG pipelines
# (used by exp_workloads.json and exp_failures.json)
python3 generate_workloads.py
>>>>>>> 3720159b3bf6c22d3eb3ac874da50e8793533f78
```

---

<<<<<<< HEAD
## 13. Experimental interpretation, assumptions and limitations

1. **Synthetic traces:** the workloads are generated research inputs, not production traces captured from a real cloud/data-centre operator.
2. **Fixed infrastructure:** the 16-run matrix uses the same four-host `DC-linear` topology. Results are conditional on that topology, power model and allocation policy.
3. **Scenario scope:** the archived workload/failure matrix is Scenario 0 only. Scenario 1 (`DC-sqrt`) is present in the separate root experiment definition, not in those 16 archived runs.
4. **Single replication:** each archived JSON has one run with seed 0. There are no multi-seed confidence intervals or run-to-run uncertainty estimates in this snapshot.
5. **Failure-matrix asymmetry:** Facebook has seven workload variants; Netflix and Prefab have Baseline only. The results do not form a complete workload-by-failure factorial matrix.
6. **Failure trace units:** the failure Parquet columns do not declare units in their field names. The trace units should be confirmed from the source that produced the records before converting them or interpreting the absolute magnitudes.
7. **Weather location proxy:** one city is used as a representative weather location for the country. It does not capture all regional microclimates or the exact site of a real facility.
8. **Wet-bulb approximation:** Stull's empirical wet-bulb equation has a published validity range and limitations. The processed weather files retain domain-related flags; the wet-bulb estimate should not be treated as equally reliable for every weather condition.
9. **Fixed Approach domain:** direct WUE is evaluated only for wet-bulb temperatures at or above 30 °F. Unsupported hours remain unestimated; they are not set to zero or extrapolated.
10. **Missing weather-preprocessing source script:** raw ERA5-Land files and processed CSVs are supplied, but the standalone code that generates the processed weather/WUE CSVs is not in this project archive. The current main pipeline can be reproduced from the supplied WUE CSVs, but a full raw-weather rebuild requires that preprocessing step to be recovered or reimplemented.
11. **Heat assumption:** 1 kWh IT electricity is approximated as 1 kWh heat to dissipate. OpenDC output used here does not provide a separate measured cooling-load/heat-flow value.
12. **PUE benchmark:** country-level PUE is fixed across all hours and is not the PUE of the simulated OpenDC data centre. Bulgaria's 1.46 value has a low reporting count and needs caution.
13. **EWIF benchmark:** annual domestic generation mix is used; net imports are excluded. The same EWIF is applied to every hour in 2023, rather than using hourly grid dispatch and imports.
14. **Hardcoded benchmark dependency:** the nine EWIF values and nine PUE values are constants in `water_pipeline.py`. Re-running the EWIF calculator does not update the pipeline constants by itself.
15. **No scarcity multiplier in main result:** WEI+ is contextual in EWSCA. It is not multiplied into the main direct or indirect water estimates.
16. **No embodied water:** manufacturing and supply-chain water are outside the main model.
17. **Rainwater proxy and design assumptions:** Rainwater Harvesting uses a liquid/non-snow precipitation proxy, does not model snowpack/melt, uses one historical year and applies illustrative roof/tank/demand parameters. It does not evaluate financial cost or payback.
18. **Upstream OpenDC source tree:** the project-specific archive supplied for this README includes the experiment, trace, failure, output and `ThirstFlop_EU` folders. The full upstream OpenDC source/build tree is not reproduced in the project ZIP listing and may vary by commit.

---

## 14. References and data sources

1. **ThirstyFLOPS:** Y. Jiang, R. Kanakagiri, R. Basu Roy and D. Tiwari, “ThirstyFLOPS: Water Footprint Modeling and Analysis Toward Sustainable HPC Systems,” Proceedings of SC 2025, pp. 855–869. [ACM DOI](https://doi.org/10.1145/3712285.3759804). This provides the direct/indirect operational water accounting framework and the EWF coefficient context used by the project.
2. **Sen Gupta et al. (2024):** P. Sen Gupta, M. R. Hossen, P. Li, S. Ren and M. A. Islam, “A Dataset for Research on Water Sustainability,” Proceedings of ACM e-Energy 2024, pp. 442–446. [ACM DOI](https://doi.org/10.1145/3632775.3661962). The paper presents the cooling-tower WUE models, including Fixed Approach, with wet-bulb-temperature limits and the cooling-tower efficiency multiplier.
3. **Stull (2011):** R. Stull, “Wet-Bulb Temperature from Relative Humidity and Air Temperature,” *Journal of Applied Meteorology and Climatology*. [AMS DOI](https://doi.org/10.1175/JAMC-D-11-0143.1). Source for the empirical dry-bulb/relative-humidity to wet-bulb equation.
4. **ERA5-Land:** Copernicus Climate Data Store, [ERA5-Land hourly data from 1950 to present](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land?tab=overview). Weather source used for the 2023 city series and rainwater precipitation/snowfall data.
5. **European Commission PUE benchmarks:** European Commission, COM(2026) 500 final, “Report on the energy efficiency of data centres in the EU,” Section 2.2.1, Figure 2, p. 7. [EUR-Lex document](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:52026DC0500).
6. **Ember electricity generation:** Ember Yearly Electricity Data, supplied extract `EWIF/release_generation_yearly_lower.csv`, used to calculate the 2023 generation-weighted country EWIFs.
7. **Eurostat annual WEI+:** Dataset `sdg_06_60`, [Water exploitation index, plus (WEI+)](https://ec.europa.eu/eurostat/databrowser/view/sdg_06_60/default/table?lang=en).
8. **EEA seasonal WEI+:** European Environment Agency, [seasonal/quarterly WEI+ indicator material](https://www.eea.europa.eu/en/datahub/datahubitem-view/bf73da3d-40dc-4f18-9ff0-2ccc7acb53ed).
9. **OpenDC:** [OpenDC repository](https://github.com/atlarge-research/opendc) and [installation guide](https://opendc.org/learn/getting-started/installation). OpenDC supplies the simulator and experiment runner used for the workload/failure simulations.
10. **Course assignment:** *Exploring Data Center Water Consumption*, Distributed Computing Systems (X 400130), Large Lab Exercise, version 1.0. The assignment PDF supplied with the project lists Joshua Kenyon and Dante Niewenhuis on its cover.

---

## 15. Quick guide: where to start when exploring the repository

| Question | Start here |
|---|---|
| How are workloads generated? | `generate_year_trace.py` and `traces/` |
| What settings select the current run? | `ThirstFlop_EU/experiment_config.py` |
| Which experiment JSON should be run? | `experiments/No_Failure/` or `experiments/Failure/<type>/` |
| Where is the failure input? | `failure_traces/` |
| Where are OpenDC's raw energy/task results? | `output-generator-test/` |
| How is IT energy converted into water? | `ThirstFlop_EU/water_pipeline.py` |
| Where are the hourly WUE inputs? | `ThirstFlop_EU/weather_data/2023/WUE_Values/` |
| Where are the country EWIF values derived? | `ThirstFlop_EU/EWIF/ewif_calculator.py` and `ThirstFlop_EU/results/EWIF/` |
| Where are PUE/EWIF constants applied? | Location configuration in `ThirstFlop_EU/water_pipeline.py` |
| Where are monthly water summaries/GIFs created? | `ThirstFlop_EU/monthly_visualizations.py` |
| Where are the main water outputs? | `ThirstFlop_EU/results/No_Failure/` and `ThirstFlop_EU/results/Failure/` |
| How is regional water stress compared? | `ThirstFlop_EU/features/european_water_stress/EWSCA_README.md` |
| How is rainwater collected and stored in the feature model? | `ThirstFlop_EU/features/rainwater_harvesting/README.md` |

The two feature READMEs should be read alongside this main README when the implementation details of EWSCA or Rainwater Harvesting are needed.
=======
## 3. Validate and Run OpenDC 3 Experiments

Validate all three experiment configurations:

```bash
opendc --strict validate experiment.json
opendc --strict validate exp_workloads.json
opendc --strict validate exp_failures.json
```

Run the simulations (raw Parquet outputs are written to `output/<experiment-name>/raw-output/<scenario-id>/seed=<n>/`):

```bash
# 1. Baseline power model comparison (DC-linear vs. DC-sqrt)
opendc run experiment.json -o output

# 2. Workload intensity, task size, overload, scaling, and DAG sweep
opendc run exp_workloads.json -o output

# 3. Failure injection, checkpointing, and retry limit sweep
opendc run exp_failures.json -o output
```

---

## 4. Run Water Post-Processing & Verification (Python)

Once OpenDC finishes writing to `output/`, run the post-processing pipeline:

```bash
python3 water_pipeline.py
```

### Generated Reports (`results/`)
* **`results/<experiment-name>/summary_5yr.csv`**: Total IT energy (kWh), completed/terminated tasks, completion rate (%), direct/indirect/total water (L), indirect share (%), liters per completed task, and scarcity-weighted water across all scenarios and regions.
* **`results/<experiment-name>/annual_breakdown.csv`**: Year-over-year (2020–2025) energy and water consumption breakdown per scenario and region.

### Optional: Unit Tests & Output Inspection
```bash
python3 test_water_pipeline.py
python3 inspect_output.py
```

---

## End-to-End Quick Run

```bash
python3 generate_five_year_trace.py && \
python3 generate_workloads.py && \
opendc run experiment.json -o output && \
opendc run exp_workloads.json -o output && \
opendc run exp_failures.json -o output && \
python3 water_pipeline.py
```

---

## Troubleshooting

* **`ImportError: Unable to find a usable engine; tried using: 'pyarrow'`**
  Your active `python3` does not have `pyarrow` installed (common on newer releases like Python 3.15). Run the scripts with your Conda Python instead:
  ```bash
  $(conda info --base)/bin/python water_pipeline.py
  ```
* **`ERROR: JAVA_HOME is set to an invalid directory`**
  List installed JDKs on macOS with `/usr/libexec/java_home -V` and export the JDK 21 path before running `./gradlew`.
* **`opendc: command not found` in a new terminal**
  Add the `alias opendc="..."` line from Step 1 to `~/.zshrc` (or `~/.bashrc`) and run `source ~/.zshrc`.
* **Zsh error `command not found: #` when pasting commands**
  Enable interactive comments in Zsh once:
  ```bash
  echo 'setopt INTERACTIVE_COMMENTS' >> ~/.zshrc && source ~/.zshrc
  ```
>>>>>>> 3720159b3bf6c22d3eb3ac874da50e8793533f78
