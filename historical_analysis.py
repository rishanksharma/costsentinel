
import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


DISPLAY_THRESHOLD = Decimal("0.000001")


def load_json(path):
    """Load a Cost Explorer JSON response."""
    return json.loads(Path(path).read_bytes())


def extract_monthly_costs(response):
    """Extract service-wise costs and period from a Cost Explorer response."""

    service_costs = defaultdict(Decimal)
    periods = response.get("ResultsByTime", [])

    if not periods:
        raise ValueError("No ResultsByTime data found in the input.")

    for period in periods:
        for group in period.get("Groups", []):
            service = group.get("Keys", ["Unknown"])[0]
            amount = Decimal(
                group.get("Metrics", {})
                .get("UnblendedCost", {})
                .get("Amount", "0")
            )
            service_costs[service] += amount

    total = sum(service_costs.values(), Decimal("0"))

    if abs(total) < DISPLAY_THRESHOLD:
        total = Decimal("0")

    return {
        "start": periods[0].get("TimePeriod", {}).get("Start", "Unknown"),
        "end": periods[-1].get("TimePeriod", {}).get("End", "Unknown"),
        "currency": next(
            (
                group["Metrics"]["UnblendedCost"].get("Unit", "USD")
                for period in periods
                for group in period.get("Groups", [])
                if "UnblendedCost" in group.get("Metrics", {})
            ),
            "USD",
        ),
        "estimated": any(p.get("Estimated", False) for p in periods),
        "total": total,
        "services": dict(service_costs),
    }


def percentage_change(previous, current):
    if previous == 0:
        return None

    return ((current - previous) / abs(previous)) * Decimal("100")


def compare_months(previous, current):
    """Compare two monthly Cost Explorer summaries."""

    previous_services = previous["services"]
    current_services = current["services"]

    all_services = set(previous_services) | set(current_services)
    changes = []

    for service in all_services:
        old_cost = previous_services.get(service, Decimal("0"))
        new_cost = current_services.get(service, Decimal("0"))

        if abs(old_cost) < DISPLAY_THRESHOLD:
            old_cost = Decimal("0")

        if abs(new_cost) < DISPLAY_THRESHOLD:
            new_cost = Decimal("0")

        difference = new_cost - old_cost

        if old_cost == 0 and new_cost > 0:
            status = "NEW"
        elif new_cost == 0 and old_cost > 0:
            status = "REMOVED"
        elif difference > 0:
            status = "INCREASED"
        elif difference < 0:
            status = "DECREASED"
        else:
            status = "UNCHANGED"

        changes.append({
            "service": service,
            "previous": old_cost,
            "current": new_cost,
            "difference": difference,
            "percentage": percentage_change(old_cost, new_cost),
            "status": status,
        })

    changes.sort(
        key=lambda item: abs(item["difference"]),
        reverse=True,
    )

    total_difference = current["total"] - previous["total"]

    return {
        "previous_total": previous["total"],
        "current_total": current["total"],
        "difference": total_difference,
        "percentage": percentage_change(
            previous["total"], current["total"]
        ),
        "services": changes,
    }


def format_money(value, currency):
    if abs(value) < DISPLAY_THRESHOLD:
        value = Decimal("0")

    return f"{value:.2f} {currency}"


def print_report(previous, current, comparison):
    currency = current["currency"]

    print("\nCostSentinel - Historical Cost Analysis")
    print("=" * 55)

    print(
        f"Previous period: {previous['start']} to {previous['end']}"
    )
    print(
        f"Current period:  {current['start']} to {current['end']}"
    )

    print("\nMONTHLY SPEND")
    print("-" * 55)
    print(
        f"Previous month: {format_money(comparison['previous_total'], currency)}"
    )
    print(
        f"Current month:  {format_money(comparison['current_total'], currency)}"
    )
    print(
        f"Change:         {format_money(comparison['difference'], currency)}"
    )

    percentage = comparison["percentage"]
    if percentage is None:
        print("Percentage change: N/A (previous spend was zero)")
    else:
        print(f"Percentage change: {percentage:+.2f}%")

    print("\nSERVICE-WISE COMPARISON")
    print("-" * 90)
    print(
        f"{'Service':<38} {'Previous':>13} {'Current':>13} "
        f"{'Change':>13} {'Status':>10}"
    )
    print("-" * 90)

    for item in comparison["services"]:
        print(
            f"{item['service']:<38.38} "
            f"{item['previous']:>13.2f} "
            f"{item['current']:>13.2f} "
            f"{item['difference']:>+13.2f} "
            f"{item['status']:>10}"
        )

    increases = [
        item for item in comparison["services"]
        if item["difference"] > 0
    ]

    if increases:
        largest = increases[0]
        print("\nHIGHEST COST INCREASE")
        print("-" * 55)
        print(f"Service: {largest['service']}")
        print(
            f"Increase: {format_money(largest['difference'], currency)}"
        )

        if largest["percentage"] is not None:
            print(f"Percentage increase: {largest['percentage']:+.2f}%")

    print("\nData status:")
    print(f"Previous period estimated: {previous['estimated']}")
    print(f"Current period estimated:  {current['estimated']}")


def main():
    parser = argparse.ArgumentParser(
        description="Compare two Cost Explorer monthly reports."
    )
    parser.add_argument("--previous", required=True)
    parser.add_argument("--current", required=True)
    args = parser.parse_args()

    try:
        previous = extract_monthly_costs(load_json(args.previous))
        current = extract_monthly_costs(load_json(args.current))

        if previous["currency"] != current["currency"]:
            raise ValueError("Cannot compare reports with different currencies.")

        comparison = compare_months(previous, current)
        print_report(previous, current, comparison)

    except (OSError, json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
