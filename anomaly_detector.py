import argparse
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median

from historical_analysis import load_json, extract_monthly_costs



def detect_anomalies(
    previous_months,
    current_month,
    percentage_threshold=Decimal("50"),
    minimum_increase=Decimal("5"),
):
    """Detect unusual service-level spending increases.

    previous_months: list of monthly Cost Explorer summaries
    current_month: latest monthly Cost Explorer summary
    """
    # Validate thresholds regardless of which caller invokes the function.
    try:
        percentage_threshold = Decimal(str(percentage_threshold))
        minimum_increase = Decimal(str(minimum_increase))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Thresholds must be valid numeric values.")

    if (
        not percentage_threshold.is_finite()
        or not minimum_increase.is_finite()
        or percentage_threshold < 0
        or minimum_increase < 0
    ):
        raise ValueError("Thresholds must be finite and non-negative.")

    if not previous_months:
        raise ValueError("At least one previous month is required.")

    if any(
        month["currency"] != current_month["currency"]
        for month in previous_months
    ):
        raise ValueError("All reports must use the same currency.")

    services = set(current_month["services"])

    for month in previous_months:
        services.update(month["services"])

    anomalies = []

    for service in services:
        historical_values = [
            month["services"].get(service, Decimal("0"))
            for month in previous_months
        ]

        # Negative billing observations are not treated as normal usage.
        valid_values = [
            value for value in historical_values
            if value >= Decimal("0")
        ]

        # No reliable non-negative historical baseline is available.
        if not valid_values:
            continue

        baseline = median(valid_values)

        actual = current_month["services"].get(
            service, Decimal("0")
        )

        # A negative current amount is not a spending increase.
        if actual < Decimal("0"):
            continue

        increase = actual - baseline

        # A service with zero historical spend is treated separately.
        if baseline == Decimal("0"):
            if actual >= minimum_increase:
                anomalies.append({
                    "service": service,
                    "baseline": baseline,
                    "actual": actual,
                    "increase": actual,
                    "percentage_increase": None,
                    "severity": "HIGH",
                    "reason": "NEW_SERVICE",
                    "historical_values": historical_values,
                    "valid_observation_count": len(valid_values),
                    "excluded_observation_count": (
                        len(historical_values) - len(valid_values)
                    ),
                    "baseline_method": "MEDIAN",
                    "percentage_threshold": percentage_threshold,
                    "minimum_increase_threshold": minimum_increase,
                })

            continue

        percentage_increase = (
            increase / baseline
        ) * Decimal("100")

        if (
            increase >= minimum_increase
            and percentage_increase >= percentage_threshold
        ):
            severity = (
                "HIGH"
                if percentage_increase >= Decimal("100")
                else "MEDIUM"
            )

            anomalies.append({
                "service": service,
                "baseline": baseline,
                "actual": actual,
                "increase": increase,
                "percentage_increase": percentage_increase,
                "severity": severity,
                "reason": "UNUSUAL_INCREASE",
                "historical_values": historical_values,
                "valid_observation_count": len(valid_values),
                "excluded_observation_count": (
                    len(historical_values) - len(valid_values)
                ),
                "baseline_method": "MEDIAN",
                "percentage_threshold": percentage_threshold,
                "minimum_increase_threshold": minimum_increase,
            })

    anomalies.sort(
        key=lambda item: (
            -item["increase"],
            item["service"].lower(),
        )
    )
    return anomalies


def print_report(anomalies, currency):
    print("\nCostSentinel - Cost Anomaly Report")
    print("=" * 65)

    if not anomalies:
        print("No cost anomalies detected.")
        return

    print(f"{len(anomalies)} potential anomaly/anomalies detected.\n")

    for item in anomalies:
        print(f"Service: {item['service']}")
        print(f"Severity: {item['severity']}")
        print(f"Reason: {item['reason']}")
        print(f"Historical baseline: {item['baseline']:.2f} {currency}")
        print(f"Current spend: {item['actual']:.2f} {currency}")
        print(f"Increase: {item['increase']:.2f} {currency}")

        percentage = item["percentage_increase"]

        if percentage is not None:
            print(f"Increase percentage: {percentage:.2f}%")
        else:
            print("Increase percentage: N/A (new service)")

        print("-" * 65)


def main():
    parser = argparse.ArgumentParser(
        description="Detect unusual AWS service spending."
    )
    parser.add_argument(
        "--history",
        nargs="+",
        required=True,
        help="Previous monthly Cost Explorer JSON files, oldest first.",
    )
    parser.add_argument(
        "--current",
        required=True,
        help="Latest monthly Cost Explorer JSON file.",
    )
    parser.add_argument(
        "--threshold",
        type=Decimal,
        default=Decimal("50"),
        help="Minimum percentage increase (default: 50).",
    )
    parser.add_argument(
        "--min-increase",
        type=Decimal,
        default=Decimal("5"),
        help="Minimum absolute increase in currency units (default: 5).",
    )
    args = parser.parse_args()

    try:
        previous_months = [
            extract_monthly_costs(load_json(path))
            for path in args.history
        ]
        current_month = extract_monthly_costs(
            load_json(args.current)
        )
        anomalies = detect_anomalies(
            previous_months,
            current_month,
            args.threshold,
            args.min_increase,
        )

        print_report(anomalies, current_month["currency"])

    except (OSError, ValueError, KeyError) as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
