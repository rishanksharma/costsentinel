
import argparse
import csv
import json
from decimal import Decimal
from pathlib import Path
from datetime import date

from historical_analysis import load_json, extract_monthly_costs
from anomaly_detector import detect_anomalies


def validate_periods(historical_months, current_month):
    """Validate chronological, consecutive reporting periods."""

    periods = historical_months + [current_month]

    parsed_periods = []

    for index, period in enumerate(periods):
        try:
            start = date.fromisoformat(period["start"])
            end = date.fromisoformat(period["end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid or missing dates in reporting period {index + 1}."
            ) from exc

        if start >= end:
            raise ValueError(
                f"Invalid reporting period: {start} to {end}."
            )

        parsed_periods.append((start, end))

    for index in range(1, len(parsed_periods)):
        previous_end = parsed_periods[index - 1][1]
        current_start = parsed_periods[index][0]

        if current_start != previous_end:
            raise ValueError(
                "Reporting periods must be consecutive and chronological: "
                f"expected start {previous_end}, got {current_start}."
            )

def money(value):
    """Convert Decimal or numeric values into JSON/CSV-friendly strings."""
    return str(Decimal(str(value)))


def format_percentage(value):
    """Format percentage values to two decimal places."""
    if value is None:
        return None

    return f"{Decimal(str(value)):.2f}"


def percentage_change(previous, current):
    if previous <= 0:
        return None
    return ((current - previous) / previous) * Decimal("100")


def build_service_comparison(previous, current):
    previous_services = previous["services"]
    current_services = current["services"]

    comparison = []

    for service in sorted(set(previous_services) | set(current_services)):
        old_cost = previous_services.get(service, Decimal("0"))
        new_cost = current_services.get(service, Decimal("0"))
        change = new_cost - old_cost
        percent = percentage_change(old_cost, new_cost)

        if old_cost < 0 or new_cost < 0:
            status = "NEGATIVE_NET"
        elif old_cost == 0 and new_cost > 0:
            status = "NEW"
        elif new_cost == 0 and old_cost > 0:
            status = "REMOVED"
        elif change > 0:
            status = "INCREASED"
        elif change < 0:
            status = "DECREASED"
        else:
            status = "UNCHANGED"

        comparison.append({
            "service": service,
            "previous_cost": old_cost,
            "current_cost": new_cost,
            "change": change,
            "percentage_change": percent,
            "status": status,
        })

    return sorted(comparison, key=lambda item: abs(item["change"]), reverse=True)


def build_anomaly_records(anomalies, currency):
    """Normalize anomaly records for JSON output."""
    records = []

    for item in anomalies:
        records.append({
            "service": item.get("service"),
            "severity": item.get("severity"),
            "reason": item.get("reason"),
            "baseline": money(item.get("baseline", 0)),
            "current": money(item.get("current", item.get("actual", 0))),
            "increase": money(item.get("increase", 0)),
            "percentage_increase": (
                format_percentage(item["percentage_increase"])
                if item.get("percentage_increase") is not None
                else None
            ),
            "currency": currency,
            "baseline_method": item.get("baseline_method"),
            "historical_values": [
                money(value)
                for value in item.get("historical_values", [])
            ],
            "valid_observation_count": item.get(
                "valid_observation_count"
            ),
            "excluded_observation_count": item.get(
                "excluded_observation_count"
            ),
            "percentage_threshold": (
                format_percentage(item["percentage_threshold"])
                if item.get("percentage_threshold") is not None
                else None
            ),
            "minimum_increase_threshold": (
                money(item["minimum_increase_threshold"])
                if item.get("minimum_increase_threshold") is not None
                else None
            ),
        })

    return records


def write_json(path, data):
    path.write_text(json.dumps(data, indent=4), encoding="utf-8")


def generate_reports(history_paths, current_path, output_dir):

    historical_months = [
        extract_monthly_costs(load_json(path))
        for path in history_paths
    ]
    current_month = extract_monthly_costs(load_json(current_path))

    if not historical_months:
        raise ValueError("At least one historical month is required.")

    validate_periods(historical_months, current_month)


    previous_month = historical_months[-1]

    currencies = {
        month["currency"]
        for month in historical_months
    }
    currencies.add(current_month["currency"])

    if len(currencies) != 1:
        raise ValueError(
            "Cannot generate reports with different currencies "
            "across historical and current months."
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    # Month-on-month summary uses the most recent historical month.
    total_change = current_month["total"] - previous_month["total"]
    total_percentage = percentage_change(
        previous_month["total"], current_month["total"]
    )

    service_comparison = build_service_comparison(
        previous_month, current_month
    )

    anomalies = detect_anomalies(
        historical_months,
        current_month,
    )

    anomaly_records = build_anomaly_records(
        anomalies, current_month["currency"]
    )

    summary = {
        "previous_period": {
            "start": previous_month["start"],
            "end": previous_month["end"],
            "total_cost": money(previous_month["total"]),
        },
        "current_period": {
            "start": current_month["start"],
            "end": current_month["end"],
            "total_cost": money(current_month["total"]),
        },
        "currency": current_month["currency"],
        "total_change": money(total_change),
        "percentage_change": (
            format_percentage(total_percentage) if total_percentage is not None else None
        ),
        "anomaly_count": len(anomaly_records),
        "estimated": current_month["estimated"],
    }

    # 1. Overall summary
    write_json(output_dir / "summary.json", summary)

    # 2. Service-wise comparison
    csv_path = output_dir / "service_comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "service",
                "previous_cost",
                "current_cost",
                "change",
                "percentage_change",
                "status",
            ],
        )
        writer.writeheader()

        for item in service_comparison:
            writer.writerow({
                "service": item["service"],
                "previous_cost": money(item["previous_cost"]),
                "current_cost": money(item["current_cost"]),
                "change": money(item["change"]),
                "percentage_change": (
                    format_percentage(item["percentage_change"])
                    if item["percentage_change"] is not None
                    else ""
                ),
                "status": item["status"],
            })

    # 3. Anomaly report
    write_json(output_dir / "anomalies.json", anomaly_records)

    # 4. Console summary and alerts
    print("\nCostSentinel - Monthly Cost Report")
    print("=" * 45)
    print(
        f"Previous month: {money(previous_month['total'])} "
        f"{current_month['currency']}"
    )
    print(
        f"Current month : {money(current_month['total'])} "
        f"{current_month['currency']}"
    )
    print(f"Cost change   : {money(total_change)} {current_month['currency']}")

    if total_percentage is not None:
        print(f"Percentage    : {format_percentage(total_percentage)}%")

    print(f"\nAnomalies detected: {len(anomaly_records)}")

    if not anomaly_records:
        print("No anomalies detected.")
    else:
        for item in anomaly_records:
            print(
                f"[{item['severity']}] {item['service']} - "
                f"{item['reason']} | Increase: "
                f"{item['increase']} {item['currency']}"
            )

    print(f"\nReports saved to: {output_dir.resolve()}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate CostSentinel cost and anomaly reports."
    )
    parser.add_argument(
        "--history",
        nargs="+",
        required=True,
        help="Historical monthly JSON files, oldest first.",
    )
    parser.add_argument(
        "--current",
        required=True,
        help="Current month's Cost Explorer JSON file.",
    )
    parser.add_argument(
        "--output",
        default="reports",
        help="Output directory (default: reports).",
    )

    args = parser.parse_args()

    generate_reports(
        [Path(path) for path in args.history],
        Path(args.current),
        Path(args.output),
    )


if __name__ == "__main__":
    main()
