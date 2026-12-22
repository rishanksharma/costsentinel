
import argparse
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import boto3


DISPLAY_THRESHOLD = Decimal("0.000001")


def load_json_file(path):
    """Load JSON from a file in UTF-8, UTF-8 with BOM, UTF-16 or UTF-32.

    json.loads detects the encoding of bytes input, so files saved by
    PowerShell redirection (UTF-16 with BOM) work without conversion.
    """

    return json.loads(Path(path).read_bytes())


def parse_cost_response(response):
    """Convert a Cost Explorer response into a service-wise summary."""

    service_costs = defaultdict(Decimal)
    currency = "USD"
    estimated = False

    for period in response.get("ResultsByTime", []):
        estimated = estimated or period.get("Estimated", False)

        for group in period.get("Groups", []):
            service = group.get("Keys", ["Unknown"])[0]
            metric = group.get("Metrics", {}).get("UnblendedCost", {})

            amount = Decimal(metric.get("Amount", "0"))
            currency = metric.get("Unit", currency)

            service_costs[service] += amount

    total = sum(service_costs.values(), Decimal("0"))

    if abs(total) < DISPLAY_THRESHOLD:
        total = Decimal("0")

    # Ignore negligible precision-level entries in the display.
    services = [
        {
            "service": service,
            "cost": float(amount),
            "display_cost": f"{amount:.2f} {currency}",
        }
        for service, amount in sorted(
            service_costs.items(),
            key=lambda item: item[1],
            reverse=True,
        )
        if abs(amount) >= DISPLAY_THRESHOLD
    ]

    return {
        "total_cost": float(total),
        "display_total": f"{total:.2f} {currency}",
        "currency": currency,
        "estimated": estimated,
        "services": services,
    }


def get_monthly_costs(start_date, end_date, profile_name=None):
    """Fetch monthly service-wise costs from AWS Cost Explorer."""

    session = boto3.Session(
        profile_name=profile_name,
        region_name="us-east-1",
    )

    client = session.client("ce")

    response = client.get_cost_and_usage(
        TimePeriod={
            "Start": start_date,
            "End": end_date,
        },
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[
            {
                "Type": "DIMENSION",
                "Key": "SERVICE",
            }
        ],
    )

    return parse_cost_response(response)


def main():
    parser = argparse.ArgumentParser(
        description="CostSentinel AWS cost collector"
    )

    parser.add_argument(
        "--start",
        default="2026-10-01",
        help="Start date (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end",
        default="2026-11-01",
        help="End date (YYYY-MM-DD, exclusive)",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Optional AWS CLI profile. Omit on EC2 to use its instance role.",
    )

    parser.add_argument(
        "--input",
        help="Read a saved Cost Explorer JSON response instead of calling AWS",
    )

    args = parser.parse_args()

    try:
        if args.input:
            response = load_json_file(args.input)
            result = parse_cost_response(response)
        else:
            result = get_monthly_costs(args.start, args.end, args.profile)

        print("\nCostSentinel - AWS Cost Report")
        print("=" * 40)
        print(f"Period: {args.start} to {args.end}")
        print(f"Total cost: {result['display_total']}")
        print(f"Estimated: {result['estimated']}")

        print("\nService-wise breakdown:")
        if not result["services"]:
            print("No meaningful service costs found.")
        else:
            for item in result["services"]:
                print(
                    f"{item['service']:<40} "
                    f"{item['display_cost']}"
                )

    except Exception as exc:
        print(f"ERROR: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()