
import argparse
from decimal import Decimal
from pathlib import Path

from historical_analysis import load_json, extract_monthly_costs


DISPLAY_THRESHOLD = Decimal("0.000001")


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

        baseline = sum(
            historical_values, Decimal("0")
        ) / Decimal(len(historical_values))

        actual = current_month["services"].get(
            service, Decimal("0")
        )

        increase = actual - baseline

        if abs(increase) < DISPLAY_THRESHOLD:
            continue

        # A service with no historical spend is treated separately.
        if abs(baseline) < DISPLAY_THRESHOLD:
            baseline = Decimal("0")

            if actual >= minimum_increase:
                anomalies.append({
                    "service": service,
                    "baseline": baseline,
                    "actual": actual,
                    "increase": actual,
                    "percentage_increase": None,
                    "severity": "HIGH",
                    "reason": "NEW_SERVICE",
                })

            continue

        percentage_increase = (
            increase / abs(baseline)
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
            })

    anomalies.sort(
        key=lambda item: item["increase"],
        reverse=True,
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

        if args.threshold < 0 or args.min_increase < 0:
            raise ValueError("Thresholds cannot be negative.")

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
