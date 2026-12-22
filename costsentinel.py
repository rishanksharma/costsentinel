
import argparse
import calendar
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from reporter import generate_reports


def month_start(month_date):
    return month_date.replace(day=1)


def shift_month(month_date, offset):
    month_index = month_date.year * 12 + month_date.month - 1 + offset
    year, month = divmod(month_index, 12)
    return date(year, month + 1, 1)


def fetch_live_months(lookback, profile_name=None):
    """
    Fetch historical and current monthly costs in one Cost Explorer request.
    The API End date is exclusive.
    """
    today = date.today()
    current_start = month_start(today)

    start_date = shift_month(current_start, -lookback)
    end_date = shift_month(current_start, 1)

    session = boto3.Session(profile_name=profile_name, region_name="us-east-1")
    client = session.client("ce", region_name="us-east-1")

    print("Connecting to AWS Cost Explorer...")
    print(f"Credential source: {profile_name or 'default credential chain (EC2 instance role)'}")
    print(f"Period: {start_date} to {end_date} (end date exclusive)")

    response = client.get_cost_and_usage(
        TimePeriod={
            "Start": start_date.isoformat(),
            "End": end_date.isoformat(),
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

    periods = response.get("ResultsByTime", [])

    expected_periods = lookback + 1
    if len(periods) != expected_periods:
        raise ValueError(
            f"Expected {expected_periods} monthly periods, "
            f"but Cost Explorer returned {len(periods)}."
        )

    return periods


def run_live_analysis(lookback, profile_name, output_dir):
    periods = fetch_live_months(lookback, profile_name)

    # Split the single API response into individual monthly files.
    # Temporary files are removed automatically after report generation.
    with tempfile.TemporaryDirectory(prefix="costsentinel_") as temp:
        temp_dir = Path(temp)
        monthly_paths = []

        for index, period in enumerate(periods):
            month_response = {
                "ResultsByTime": [period]
            }

            month_path = temp_dir / f"month_{index + 1}.json"
            month_path.write_text(
                json.dumps(month_response, indent=2),
                encoding="utf-8",
            )
            monthly_paths.append(month_path)

        history_paths = monthly_paths[:-1]
        current_path = monthly_paths[-1]

        generate_reports(
            history_paths,
            current_path,
            output_dir,
        )


def main():
    parser = argparse.ArgumentParser(
        prog="CostSentinel",
        description="Cloud Cost Intelligence and Prevention Platform",
    )

    mode = parser.add_mutually_exclusive_group(required=True)

    mode.add_argument(
        "--history",
        nargs="+",
        help="Historical JSON files, oldest first (offline mode).",
    )

    mode.add_argument(
        "--live",
        action="store_true",
        help="Fetch monthly costs directly from AWS Cost Explorer.",
    )

    parser.add_argument(
        "--current",
        help="Current month's JSON file (required in offline mode).",
    )

    parser.add_argument(
        "--output",
        default="reports",
        help="Report output directory (default: reports).",
    )

    parser.add_argument(
        "--lookback",
        type=int,
        default=2,
        help="Number of historical months to compare (live mode, default: 2).",
    )

    parser.add_argument(
        "--profile",
        default=None,
        help="Optional AWS CLI profile. Omit on EC2 to use its instance role.",
    )

    args = parser.parse_args()

    output_dir = Path(args.output)

    try:
        if args.live:
            if args.current:
                parser.error("--current is only used with offline --history mode.")

            if args.lookback < 1:
                parser.error("--lookback must be at least 1.")

            print("\nStarting CostSentinel in LIVE mode...")
            run_live_analysis(
                args.lookback,
                args.profile,
                output_dir,
            )

        else:
            if not args.current:
                parser.error("--current is required when using --history.")

            history_paths = [Path(path) for path in args.history]
            current_path = Path(args.current)

            missing_files = [
                path for path in history_paths + [current_path]
                if not path.is_file()
            ]

            if missing_files:
                print("ERROR: The following input files do not exist:")
                for path in missing_files:
                    print(f"  - {path}")
                sys.exit(1)

            print("\nStarting CostSentinel in OFFLINE mode...")
            generate_reports(
                history_paths,
                current_path,
                output_dir,
            )

        print("\nCostSentinel execution completed successfully.")

    except (ValueError, KeyError, OSError, TypeError,
            BotoCoreError, ClientError) as error:
        print(f"\nCostSentinel execution failed: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
