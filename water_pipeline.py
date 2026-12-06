import glob
import json
import math
import os
import time
import numpy as np
import pandas as pd


def calc_wet_bulb_stull(temp_c: pd.Series, rh_pct: pd.Series) -> pd.Series:
    """Stull (2011) wet-bulb temperature (C) from dry-bulb temp (C) and RH (%)."""
    t = temp_c.astype(float)
    rh = rh_pct.clip(lower=1.0, upper=100.0).astype(float)
    return (
            t * np.arctan(0.151977 * np.sqrt(rh + 8.313659))
            + np.arctan(t + rh)
            - np.arctan(rh - 1.676331)
            + 0.00391838 * (rh ** 1.5) * np.arctan(0.023101 * rh)
            - 4.686035
    )


def calc_wue_on(t_wb_c: pd.Series, cycles_s: float = 3.0) -> pd.Series:
    """ThirstyFLOPS dynamic on-site WUE (L/kWh) from wet-bulb temp in Celsius."""
    t_f = (t_wb_c * 9.0 / 5.0) + 32.0
    evap = 6e-5 * (t_f ** 3) - 0.01 * (t_f ** 2) + 0.61 * t_f - 10.4
    wue = (cycles_s / (cycles_s - 1.0)) * evap
    return wue.clip(lower=0.0)


def load_weather_folder(
        weather_dir: str = "data/weather",
        params_csv: str = "data/country_params.csv",
) -> list[dict]:
    """Auto-discovers per-country weather CSVs in weather_dir and attaches regional params."""
    weather_files = sorted(glob.glob(os.path.join(weather_dir, "*.csv")))
    if not weather_files:
        raise FileNotFoundError(f"No country weather CSVs found in {weather_dir}/*.csv")

    if not os.path.exists(params_csv):
        raise FileNotFoundError(f"Missing {params_csv} with columns: country,ewf,pue,wsi,s")

    params_df = pd.read_csv(params_csv)
    params_df["country_key"] = params_df["country"].str.strip().str.lower()
    params_lookup = params_df.set_index("country_key").to_dict(orient="index")

    country_datasets = []
    for fpath in weather_files:
        # Derive country name from filename (e.g., "Netherlands.csv" or "netherlands_weather.csv")
        stem = os.path.splitext(os.path.basename(fpath))[0]
        country_name = stem.replace("_weather", "").replace("_", " ").strip()
        key = country_name.lower()

        if key not in params_lookup:
            raise KeyError(
                f"Country '{country_name}' (from {fpath}) not found in {params_csv}"
            )

        cfg = params_lookup[key]
        df = pd.read_csv(fpath)

        # Normalize common column names (e.g., Open-Meteo or custom sensor headers)
        col_map = {
            "time": "date",
            "temperature_2m": "temp_c",
            "temperature_2m_mean": "temp_c",
            "relative_humidity_2m": "rh_pct",
            "relative_humidity_2m_mean": "rh_pct",
        }
        df = df.rename(columns={k: v for k, v in col_map.items() if k in df.columns})
        df["date"] = pd.to_datetime(df["date"]).dt.date

        # If hourly weather was provided, aggregate to daily means before joining daily OpenDC logs
        df = (
            df.groupby("date", as_index=False)[["temp_c", "rh_pct"]]
            .mean()
            .sort_values("date")
            .set_index("date")
        )

        # Fill any missing calendar days via linear interpolation
        full_idx = pd.date_range(df.index.min(), df.index.max(), freq="D").date
        df = df.reindex(full_idx)
        df["temp_c"] = df["temp_c"].interpolate(method="linear").bfill().ffill()
        df["rh_pct"] = df["rh_pct"].interpolate(method="linear").bfill().ffill()

        df["t_wb_c"] = calc_wet_bulb_stull(df["temp_c"], df["rh_pct"])
        df["wue_on_l_per_kwh"] = calc_wue_on(df["t_wb_c"], float(cfg.get("s", 3.0)))

        country_datasets.append({
            "country": cfg["country"],
            "ewf": float(cfg["ewf"]),
            "pue": float(cfg["pue"]),
            "wsi": float(cfg["wsi"]),
            "s": float(cfg.get("s", 3.0)),
            "weather_df": df.reset_index().rename(columns={"index": "date"})[
                ["date", "temp_c", "rh_pct", "t_wb_c", "wue_on_l_per_kwh"]
            ],
        })

    return country_datasets


def parse_trackr_entry(item: dict) -> dict:
    topo_name = item.get("topology", {}).get("datacenters", [{}])[0].get("name", "unknown")
    wl_cfg = item.get("workload", {})
    wl_name = os.path.basename(wl_cfg.get("source", {}).get("name", "unknown"))

    fm = item.get("failureModel") or {}
    fail_type = fm.get("type", "none")
    if fail_type == "inline-trace":
        fail_type = f"inline(n={len(fm.get('failures', []))})"

    ckpt = item.get("checkpointModel")
    ckpt_label = "none" if ckpt is None else ckpt.get("interval", "enabled")
    return {
        "topology": topo_name,
        "workload": wl_name,
        "failure_model": fail_type,
        "checkpoint": ckpt_label,
        "max_failures": item.get("maxNumFailures", 0),
    }


def get_scenario_metadata(exp_dir: str, seed_dir: str, scen_id: int) -> dict:
    for path in [
        os.path.join(seed_dir, "trackr.json"),
        os.path.join(os.path.dirname(seed_dir), "trackr.json"),
        os.path.join(exp_dir, "raw-output", "trackr.json"),
        os.path.join(exp_dir, "trackr.json"),
    ]:
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "topology" in data:
            return parse_trackr_entry(data)
        if isinstance(data, list):
            for entry in data:
                if int(entry.get("id", -1)) == scen_id:
                    return parse_trackr_entry(entry)
    return {
        "topology": f"scen-{scen_id}",
        "workload": "unknown",
        "failure_model": "unknown",
        "checkpoint": "unknown",
        "max_failures": -1,
    }


def main():
    t0 = time.perf_counter()
    os.makedirs("results/daily", exist_ok=True)

    # Team's European country list with facility & grid parameters
    european_countries = [
        {"country": "Netherlands", "ewf": 0.85, "pue": 1.25, "wsi": 1.0, "s": 3.0},
        {"country": "France",      "ewf": 2.60, "pue": 1.25, "wsi": 1.2, "s": 3.0},
        {"country": "Germany",     "ewf": 1.35, "pue": 1.25, "wsi": 1.1, "s": 3.0},
        {"country": "Spain",       "ewf": 1.20, "pue": 1.25, "wsi": 3.4, "s": 3.0},
        {"country": "Sweden",      "ewf": 4.50, "pue": 1.20, "wsi": 0.5, "s": 3.0},
    ]

    weather_by_country = load_european_weather("data/europe_weather_5yr.csv", european_countries)

    seed_dirs = sorted(glob.glob("output/*/raw-output/*/seed=*"))
    summary_rows = []
    total_records = 0

    for seed_dir in seed_dirs:
        parts = seed_dir.split(os.sep)
        exp_name, scen_id, seed_label = parts[1], int(parts[3]), parts[4]
        dc_path = os.path.join(seed_dir, "dataCenter.parquet")
        svc_path = os.path.join(seed_dir, "service.parquet")

        if not (os.path.exists(dc_path) and os.path.exists(svc_path)):
            continue
        if os.path.getsize(dc_path) <= 8 or os.path.getsize(svc_path) <= 8:
            continue

        dc_df = pd.read_parquet(dc_path).sort_values("timestamp").reset_index(drop=True)
        svc_df = pd.read_parquet(svc_path).sort_values("timestamp").reset_index(drop=True)
        meta = get_scenario_metadata(os.path.join("output", exp_name), seed_dir, scen_id)

        sim_meta = os.path.join(seed_dir, "meta", "simulation.parquet")
        start_ms = (
            pd.read_parquet(sim_meta)["start_time"].iloc[0]
            if os.path.exists(sim_meta)
            else int(pd.Timestamp("2020-01-01T00:00:00Z").timestamp() * 1000)
        )

        dc_df["date"] = pd.to_datetime(dc_df["timestamp"] + start_ms, unit="ms", utc=True).dt.date
        dc_df["E_IT_kwh"] = dc_df["energy_usage"].diff().fillna(dc_df["energy_usage"]) / 3_600_000.0
        dc_df["P_IT_kw"] = dc_df["power_draw"] / 1_000.0
        total_records += len(dc_df)

        completed_tasks = int(svc_df["tasks_completed"].iloc[-1])
        total_tasks = int(svc_df["tasks_total"].iloc[-1]) if "tasks_total" in svc_df.columns else completed_tasks
        completion_rate = (completed_tasks / total_tasks * 100.0) if total_tasks > 0 else 0.0

        for cfg in european_countries:
            cname = cfg["country"]
            w_df = weather_by_country[cname]

            # Exact inner join on calendar date (YYYY-MM-DD)
            merged = pd.merge(dc_df[["date", "P_IT_kw", "E_IT_kwh"]], w_df, on="date", how="inner")
            if len(merged) != len(dc_df):
                print(
                    f"[WARN] {exp_name}/scen-{scen_id} ({cname}): "
                    f"matched {len(merged)}/{len(dc_df)} days on date"
                )

            merged["w_direct_l"] = merged["E_IT_kwh"] * merged["wue_on_l_per_kwh"]
            merged["w_indirect_l"] = merged["E_IT_kwh"] * cfg["pue"] * cfg["ewf"]
            merged["w_total_l"] = merged["w_direct_l"] + merged["w_indirect_l"]
            merged["w_scarcity_l"] = merged["w_total_l"] * cfg["wsi"]

            merged.to_csv(f"results/daily/{exp_name}_scen{scen_id}_{cname.lower()}.csv", index=False)

            w_total = float(merged["w_total_l"].sum())
            l_per_task = (w_total / completed_tasks) if completed_tasks > 0 else float("nan")

            summary_rows.append(
                {
                    "experiment": exp_name,
                    "scenario_id": scen_id,
                    "seed": seed_label,
                    "topology": meta["topology"],
                    "workload": meta["workload"],
                    "failure_model": meta["failure_model"],
                    "checkpoint": meta["checkpoint"],
                    "max_failures": meta["max_failures"],
                    "country": cname,
                    "aligned_days": len(merged),
                    "total_it_kwh": round(float(merged["E_IT_kwh"].sum()), 2),
                    "completed_tasks": completed_tasks,
                    "completion_rate_pct": round(completion_rate, 2),
                    "mean_twb_c": round(float(merged["t_wb_c"].mean()), 2),
                    "mean_wue_on": round(float(merged["wue_on_l_per_kwh"].mean()), 3),
                    "w_direct_l": round(float(merged["w_direct_l"].sum()), 2),
                    "w_indirect_l": round(float(merged["w_indirect_l"].sum()), 2),
                    "w_total_l": round(w_total, 2),
                    "l_per_completed_task": round(l_per_task, 4),
                    "w_scarcity_l": round(float(merged["w_scarcity_l"].sum()), 2),
                }
            )

    summary_df = pd.DataFrame(summary_rows)
    summary_df.to_csv("results/all_scenarios_summary.csv", index=False)
    print(f"Done: {len(summary_rows)} country-scenario runs ({total_records:,} sim rows) in {time.perf_counter() - t0:.2f}s.")


if __name__ == "__main__":
    main()