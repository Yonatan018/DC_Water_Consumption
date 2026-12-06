# ============================================================
# WORKLOAD CONFIGURATION
# ============================================================

WORKLOAD_NAME = "Baseline"
WORKLOAD_SLUG = WORKLOAD_NAME.lower()
STRESS_LEVEL = "moderate"

# ============================================================
# FAILURE CONFIGURATION
# ============================================================

FAILURE_MODEL = "prefab"
FAILURE_LABEL = "Prefab"

# ============================================================
# EXPERIMENT AND OUTPUT CONFIGURATION
# ============================================================

if FAILURE_MODEL == "none":

    RUN_GROUP = "No_Failure"

    EXPERIMENT_NAME = f"dc-water-365d-{WORKLOAD_SLUG}"

else:

    if FAILURE_LABEL not in {
        "Facebook",
        "Netflix",
        "Prefab",
    }:
        raise ValueError(
            f"Unsupported failure label: {FAILURE_LABEL}"
        )

    RUN_GROUP = f"Failure/{FAILURE_LABEL}"

    EXPERIMENT_NAME = (
        f"dc-water-365d-{WORKLOAD_SLUG}"
        f"-failure-{FAILURE_LABEL.lower()}"
    )

SCENARIOS = [0]
