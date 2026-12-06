from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

FEATURE_DIR = Path(__file__).resolve().parents[1]

if str(FEATURE_DIR) not in sys.path:
    sys.path.insert(0, str(FEATURE_DIR))

import config as cfg


def load_data():
    annual_file = cfg.TABLES_DIR / "annual_country_analysis_2023.csv"
    peak_file = cfg.TABLES_DIR / "peak_season_country_analysis_2023.csv"
    monthly_file = cfg.PROCESSED_DIR / "monthly_country_analysis_2023.csv"

    for path in [annual_file, peak_file, monthly_file]:
        if not path.exists():
            raise FileNotFoundError(
                f"Missing analysis file: {path}. Run analyse_data.py first."
            )

    annual = pd.read_csv(annual_file)
    peak = pd.read_csv(peak_file)
    monthly = pd.read_csv(monthly_file)

    if len(annual) != 9 or len(peak) != 9 or len(monthly) != 108:
        raise ValueError("Unexpected number of records in analysis datasets.")

    return annual, peak, monthly


def save_figure(fig, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=220, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved: {path}")


def country_monthly_charts(annual, monthly):
    print("\nGenerating nine country monthly charts...")

    quarter_months = {
        "Q1": (1, 3),
        "Q2": (4, 6),
        "Q3": (7, 9),
        "Q4": (10, 12),
    }

    for _, country in annual.iterrows():
        city = country["city"]
        country_name = country["country"]

        data = monthly[
            (monthly["city"] == city)
            & (monthly["country"] == country_name)
        ].sort_values("month_number")

        if len(data) != 12:
            raise ValueError(f"{city}: expected 12 monthly records.")

        months = data["month_number"].to_numpy(dtype=int)
        direct = data["direct_water_supported_hours_l"].to_numpy(dtype=float)
        indirect = data["indirect_water_full_month_l"].to_numpy(dtype=float)
        coverage = data["direct_wue_coverage_pct"].to_numpy(dtype=float)

        fig, ax = plt.subplots(figsize=(11, 6))

        # Highlight the country's peak seasonal WEI+ quarter.
        peak_quarter = country["peak_quarter"]
        start_month, end_month = quarter_months[peak_quarter]
        ax.axvspan(
            start_month - 0.5,
            end_month + 0.5,
            alpha=0.10,
            label=f"Peak WEI+ quarter ({peak_quarter})",
        )

        width = 0.36

        ax.bar(
            months - width / 2,
            direct,
            width=width,
            label="Direct water (WUE-supported hours)",
        )

        ax.bar(
            months + width / 2,
            indirect,
            width=width,
            label="Indirect water (full month)",
        )

        ax.set_xlabel("Month")
        ax.set_ylabel("Water consumption (L)")
        ax.set_xticks(months)
        ax.set_xticklabels([
            "Jan", "Feb", "Mar", "Apr", "May", "Jun",
            "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
        ])

        # WUE coverage uses a separate percentage axis.
        coverage_ax = ax.twinx()
        coverage_ax.plot(
            months,
            coverage,
            marker="o",
            linestyle="--",
            label="Direct WUE coverage",
        )
        coverage_ax.set_ylabel("Direct WUE coverage (%)")
        coverage_ax.set_ylim(0, 105)

        title = (
            f"{city}, {country_name} — Monthly Operational Water"
        )

        subtitle = (
            f"Annual WEI+: {country['annual_wei_2023_pct']:.2f}% "
            f"({country['annual_observation_status']})"
            f" | Peak seasonal WEI+: "
            f"{country['peak_seasonal_wei_2023_pct']:.1f}% "
            f"({peak_quarter})"
        )

        ax.set_title(f"{title}\n{subtitle}", fontsize=11, pad=14)

        handles1, labels1 = ax.get_legend_handles_labels()
        handles2, labels2 = coverage_ax.get_legend_handles_labels()

        ax.legend(
            handles1 + handles2,
            labels1 + labels2,
            loc="upper left",
            fontsize=8,
        )

        fig.text(
            0.5,
            0.015,
            "Direct and indirect water are separate measures: "
            "direct water excludes WUE-unsupported hours; "
            "indirect water covers the full month.",
            ha="center",
            fontsize=8,
        )

        fig.tight_layout(rect=[0, 0.06, 1, 0.91])

        filename = f"{city.lower()}_monthly_water_2023.png"

        save_figure(
            fig,
            cfg.COUNTRY_CHARTS_DIR / filename,
        )


def annual_wei_chart(annual):
    print("\nGenerating annual WEI+ comparison...")

    data = annual.sort_values("annual_wei_2023_pct").copy()

    labels = [
        f"{row.city}{'*' if row.annual_observation_status == 'Estimated' else ''}"
        for row in data.itertuples()
    ]

    fig, ax = plt.subplots(figsize=(10, 6))

    bars = ax.barh(
        labels,
        data["annual_wei_2023_pct"],
    )

    ax.axvline(
        20,
        linestyle="--",
        label="20% scarcity reference",
    )
    ax.axvline(
        40,
        linestyle=":",
        label="40% severe-scarcity reference",
    )

    for bar, value in zip(bars, data["annual_wei_2023_pct"]):
        ax.text(
            value + 0.12,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.2f}%",
            va="center",
            fontsize=9,
        )

    ax.set_xlabel("Annual Water Exploitation Index Plus (WEI+) (%)")
    ax.set_ylabel("City")
    ax.set_title("Annual Water Stress Context — Europe, 2023")
    ax.legend(loc="lower right")

    fig.text(
        0.5,
        0.015,
        "* Paris annual WEI+ observation is estimated. "
        "Reference levels are contextual indicators.",
        ha="center",
        fontsize=8,
    )

    fig.tight_layout(rect=[0, 0.05, 1, 1])

    save_figure(
        fig,
        cfg.COMPARATIVE_CHARTS_DIR / "annual_wei_comparison_2023.png",
    )


def peak_wei_chart(annual):
    print("\nGenerating peak seasonal WEI+ comparison...")

    data = annual.sort_values("peak_seasonal_wei_2023_pct").copy()

    labels = [
        f"{row.city} ({row.peak_quarter})"
        for row in data.itertuples()
    ]

    values = data["peak_seasonal_wei_2023_pct"].to_numpy(dtype=float)

    fig, ax = plt.subplots(figsize=(10, 6))

    colors = [
        "tab:red" if value >= 40
        else "tab:orange" if value > 20
        else "tab:blue"
        for value in values
    ]

    bars = ax.barh(labels, values, color=colors)

    ax.axvline(
        20,
        linestyle="--",
        label="20% scarcity reference",
    )
    ax.axvline(
        40,
        linestyle=":",
        label="40% severe-scarcity reference",
    )

    for bar, value in zip(bars, values):
        ax.text(
            value + 0.3,
            bar.get_y() + bar.get_height() / 2,
            f"{value:.1f}%",
            va="center",
            fontsize=9,
        )

    ax.set_xlabel("Peak Seasonal WEI+ (%)")
    ax.set_ylabel("City (peak quarter)")
    ax.set_title("Peak Seasonal Water Stress Context — Europe, 2023")
    ax.legend(loc="lower right")

    fig.tight_layout()

    save_figure(
        fig,
        cfg.COMPARATIVE_CHARTS_DIR / "peak_seasonal_wei_comparison_2023.png",
    )



def annual_wei_direct_water_scatter(annual):
    print("\nGenerating annual WEI+ versus direct water chart...")

    fig, ax = plt.subplots(figsize=(10, 7))

    x = annual["direct_water_supported_annual_l"].to_numpy(dtype=float)
    y = annual["annual_wei_2023_pct"].to_numpy(dtype=float)
    coverage = annual["direct_wue_coverage_annual_pct"].to_numpy(dtype=float)

    sizes = 45 + coverage * 2
    ax.scatter(x, y, s=sizes, alpha=0.75)

    # Manually separate labels in the densely clustered area.
    offsets = {
        "Amsterdam": (12, -16),
        "Brussels": (-55, 17),
        "Frankfurt": (-55, -20),
        "Paris": (14, 17),
        "Dublin": (10, -15),
        "Sofia": (10, 12),
        "Vienna": (10, 10),
        "Helsinki": (10, 10),
        "Milan": (10, 3),
    }

    for _, row in annual.iterrows():
        city = row["city"]
        dx, dy = offsets.get(city, (8, 8))

        ax.annotate(
            city,
            (
                row["direct_water_supported_annual_l"],
                row["annual_wei_2023_pct"],
            ),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=9,
            arrowprops=dict(
                arrowstyle="-",
                linewidth=0.6,
                alpha=0.6,
            ),
        )

    ax.set_xlabel(
        "Annual direct water (L; WUE-supported hours only)"
    )
    ax.set_ylabel("Annual WEI+ (%)")
    ax.set_title(
        "Annual Water Stress versus Direct Water Consumption"
    )

    ax.margins(x=0.13, y=0.15)

    fig.text(
        0.5,
        0.015,
        "Exploratory comparison of nine observations. "
        "WEI+ is country-level; water estimates are city-level. "
        "Marker size represents annual WUE coverage.",
        ha="center",
        fontsize=8,
    )

    fig.tight_layout(rect=[0, 0.06, 1, 1])

    save_figure(
        fig,
        cfg.COMPARATIVE_CHARTS_DIR
        / "annual_wei_vs_direct_water_2023.png",
    )


def peak_wei_direct_water_scatter(peak):
    print(
        "\nGenerating peak seasonal WEI+ versus "
        "peak-quarter direct water chart..."
    )

    fig, ax = plt.subplots(figsize=(10, 7))

    x = peak["direct_water_supported_quarter_l"].to_numpy(dtype=float)
    y = peak["peak_seasonal_wei_2023_pct"].to_numpy(dtype=float)
    coverage = peak["direct_wue_coverage_quarter_pct"].to_numpy(dtype=float)

    sizes = 45 + coverage * 2
    ax.scatter(x, y, s=sizes, alpha=0.75)

    offsets = {
        "Amsterdam": (-75, 24),
        "Brussels": (12, 27),
        "Frankfurt": (-75, -20),
        "Paris": (12, 12),
        "Dublin": (-12, -30),
        "Sofia": (12, -25),
        "Vienna": (10, 10),
        "Helsinki": (10, 10),
        "Milan": (10, 5),
    }

    for _, row in peak.iterrows():
        city = row["city"]
        dx, dy = offsets.get(city, (8, 8))

        ax.annotate(
            f"{city} ({row['peak_quarter']})",
            (
                row["direct_water_supported_quarter_l"],
                row["peak_seasonal_wei_2023_pct"],
            ),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=9,
            arrowprops=dict(
                arrowstyle="-",
                linewidth=0.6,
                alpha=0.6,
            ),
        )

    ax.axhline(
        20,
        linestyle="--",
        label="20% scarcity reference",
    )
    ax.axhline(
        40,
        linestyle=":",
        label="40% severe-scarcity reference",
    )

    ax.set_xlabel(
        "Direct water in peak quarter (L; WUE-supported hours)"
    )
    ax.set_ylabel("Peak Seasonal WEI+ (%)")
    ax.set_title(
        "Peak Seasonal Water Stress versus Peak-Quarter Direct Water"
    )

    ax.legend(loc="best")
    ax.margins(x=0.13, y=0.15)

    fig.text(
        0.5,
        0.015,
        "WEI+ is country-level; water estimates are city-level. "
        "Peak quarter follows the EEA observation. "
        "Marker size represents quarterly WUE coverage.",
        ha="center",
        fontsize=8,
    )

    fig.tight_layout(rect=[0, 0.06, 1, 1])

    save_figure(
        fig,
        cfg.COMPARATIVE_CHARTS_DIR
        / "peak_wei_vs_peak_quarter_direct_water_2023.png",
    )



def main():
    annual, peak, monthly = load_data()

    cfg.COUNTRY_CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    cfg.COMPARATIVE_CHARTS_DIR.mkdir(parents=True, exist_ok=True)

    country_monthly_charts(annual, monthly)

    annual_wei_chart(annual)
    peak_wei_chart(annual)
    annual_wei_direct_water_scatter(annual)
    peak_wei_direct_water_scatter(peak)

    country_count = len(list(cfg.COUNTRY_CHARTS_DIR.glob("*.png")))
    comparative_count = len(list(cfg.COMPARATIVE_CHARTS_DIR.glob("*.png")))

    print("\nEWSCA VISUALISATION GENERATION COMPLETE")
    print("----------------------------------------")
    print(f"Country charts: {country_count}")
    print(f"Comparative charts: {comparative_count}")
    print(f"Total charts: {country_count + comparative_count}")

    if country_count != 9 or comparative_count != 4:
        raise RuntimeError(
            "Expected exactly 9 country charts and 4 comparative charts."
        )


if __name__ == "__main__":
    main()
