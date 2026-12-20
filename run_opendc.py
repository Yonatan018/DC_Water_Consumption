from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_JAVA_HOME = Path("/Library/Java/JavaVirtualMachines/jdk-21.jdk/Contents/Home")
DEFAULT_OPENDC = REPO_ROOT / "opendc-cli/build/install/OpenDCExperimentRunner/bin/opendc"

FAILURE_GROUPS = (
    "Facebook",
    "Netflix",
    "Prefab",
)


def build_env() -> dict[str, str]:
    env = os.environ.copy()
    if DEFAULT_JAVA_HOME.is_dir():
        env["JAVA_HOME"] = str(DEFAULT_JAVA_HOME)
        env["PATH"] = f"{DEFAULT_JAVA_HOME / 'bin'}:{env.get('PATH', '')}"
    return env


def resolve_opendc_bin() -> str:
    if DEFAULT_OPENDC.is_file() and os.access(DEFAULT_OPENDC, os.X_OK):
        return str(DEFAULT_OPENDC)
    return "opendc"


def run_cmd(cmd: list[str], env: dict[str, str], dry_run: bool) -> None:
    print("+", " ".join(cmd))
    if not dry_run:
        subprocess.run(cmd, cwd=REPO_ROOT, env=env, check=True)


def iter_experiment_configs() -> list[tuple[str, Path, Path]]:
    items: list[tuple[str, Path, Path]] = []

    no_fail_dir = REPO_ROOT / "experiments/No_Failure"
    if no_fail_dir.is_dir():
        out_dir = REPO_ROOT / "output-generator-test/No_Failure"
        for cfg in sorted(no_fail_dir.glob("*.json")):
            items.append(("No_Failure", cfg, out_dir))

    for label in FAILURE_GROUPS:
        group = f"Failure/{label}"
        f_dir = REPO_ROOT / "experiments" / "Failure" / label
        if not f_dir.is_dir():
            continue
        out_dir = REPO_ROOT / "output-generator-test" / group
        for cfg in sorted(f_dir.glob("*.json")):
            items.append((group, cfg, out_dir))

    return items


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and run OpenDC experiments only.")
    parser.add_argument("--group", help="Filter by group, e.g. No_Failure, Failure/Facebook, Failure/Netflix, Failure/Prefab")
    parser.add_argument("--filter", help="Substring filter on JSON filename, e.g. baseline")
    parser.add_argument("--skip-validate", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    env = build_env()
    opendc = resolve_opendc_bin()
    configs = iter_experiment_configs()

    if args.group:
        configs = [item for item in configs if item[0] == args.group]
    if args.filter:
        configs = [item for item in configs if args.filter in item[1].name]

    if not configs:
        print("No matching OpenDC experiment JSONs found.")
        return

    for group, cfg, out_dir in configs:
        print(f"\n=== OpenDC: {group} / {cfg.name} ===")
        if not args.skip_validate:
            run_cmd([opendc, "--strict", "validate", str(cfg)], env, args.dry_run)
        run_cmd([opendc, "run", str(cfg), "-o", str(out_dir)], env, args.dry_run)


if __name__ == "__main__":
    main()
