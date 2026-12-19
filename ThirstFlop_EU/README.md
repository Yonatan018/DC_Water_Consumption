# ThirstyFLOPS water-result charts

`workload_water_visualizations.py` creates two presentation-ready charts per
failure model from the existing `AnnualCSV` and `MonthlyCSV` post-processing
results:

- Annual direct and indirect water by workload, averaged across locations.
- Monthly direct and indirect water trends by workload, averaged across locations.

Run from the repository root after the water CSVs have been generated:

```bash
python ThirstFlop_EU/workload_water_visualizations.py --failure-model all
```

To select one model or a scenario:

```bash
python ThirstFlop_EU/workload_water_visualizations.py --failure-model Facebook
python ThirstFlop_EU/workload_water_visualizations.py --failure-model Prefab --scenario 0
python ThirstFlop_EU/workload_water_visualizations.py --failure-model Netflix --scenario 0
```

The script discovers workload folders from the result data rather than
hard-coding the current seven profiles. Outputs are saved under
`ThirstFlop_EU/results/Failure/<model>/Slide_Analysis/`. The annual chart's
direct and indirect components use matched WUE-supported hours; indirect
water outside those hours is available separately in the annual CSV.

Required Python packages are `pandas` and `matplotlib`. The script reads result
CSVs only; it does not rerun OpenDC or modify simulator inputs.

## Compact presentation panels

To create three compact, 300-dpi charts from the Baseline CSVs:

```bash
python ThirstFlop_EU/workload_water_visualizations.py --slide-panels --scenario 0
```

The PNGs are saved to `ThirstFlop_EU/results/Slide_Charts/`:

- `panel2_location_energy_source.png` — Facebook Baseline water by city,
  including each city's EWIF.
- `panel3_seasonality_and_coverage.png` — Facebook Baseline monthly water and
  city WUE-valid-hour coverage.
- `panel4_failure_scenarios.png` — Baseline comparison across No-Failure,
  Facebook, Netflix, and Prefab.

Each image is 5.8 × 1.9 inches at 300 dpi.
All three panels use matched WUE-supported hours for direct and indirect water.
For the failure comparison, the script plots completed tasks when they differ
between cases; otherwise it plots IT energy.
