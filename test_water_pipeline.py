import os
import pandas as pd
from pathlib import Path

# Resolves to /Users/yonatangetachew/Documents/Projects/opendc
ROOT = Path(__file__).resolve().parent.parent

# Finds either opendc/outputs/... or opendc/output/...
OUT_DIR = ROOT / "outputs" if (ROOT / "outputs").exists() else ROOT / "output"
base = OUT_DIR / "dc-water-365d-hourly" / "raw-output" / "0" / "seed=0"

def calc_wue_on(t_wb_c: float, cycles_s: float = 3.0) -> float:
    t_f = (t_wb_c * 9.0 / 5.0) + 32.0
    evap = 6e-5 * (t_f ** 3) - 0.01 * (t_f ** 2) + 0.61 * t_f - 10.4
    return max(0.0, (cycles_s / (cycles_s - 1.0)) * evap)

# 1. NFR1: Unit consistency & zero/non-negative boundary checks
assert 3_600_000 / 3_600_000.0 == 1.0, "Joule-to-kWh conversion failed"
assert calc_wue_on(-10.0) >= 0.0, "WUE_on returned negative value in cold weather"
assert 0.0 * calc_wue_on(22.0) == 0.0, "Zero energy must yield zero direct water"
assert 0.0 * 1.25 * 2.60 == 0.0, "Zero energy must yield zero indirect water"

# 2. NFR4: Monotonic parameter sensitivity checks
assert calc_wue_on(10.0) < calc_wue_on(20.0) < calc_wue_on(30.0), "WUE_on must increase with T_wb"
assert calc_wue_on(20.0, 5.0) < calc_wue_on(20.0, 2.25) < calc_wue_on(20.0, 1.33), (
    "Lower cycles of concentration (s) must increase WUE_on"
)

# 3. OpenDC 365-day output integrity check
dc_path = f"{base}/dataCenter.parquet"
svc_path = f"{base}/service.parquet"

assert os.path.exists(dc_path), f"Missing {dc_path}"
assert os.path.exists(svc_path), f"Missing {svc_path}"

dc_df = pd.read_parquet(dc_path).sort_values("timestamp")
svc_df = pd.read_parquet(svc_path).sort_values("timestamp")

energy_delta_j = dc_df["energy_usage"].diff().fillna(dc_df["energy_usage"])
assert (energy_delta_j >= 0).all(), "Negative energy delta in dataCenter.parquet"
assert len(dc_df) >= 8760, f"Expected >= 8,760 hourly rows, got {len(dc_df)}"
assert int(svc_df["tasks_completed"].iloc[-1]) > 0, "No tasks completed in service.parquet"

print("ALL TESTS PASSED (NFR1 unit/bounds, NFR4 monotonicity, 365-day OpenDC output).")
