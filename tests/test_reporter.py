
import csv
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from reporter import (
    build_anomaly_records,
    build_service_comparison,
    format_percentage,
    generate_reports,
    percentage_change,
)
from historical_analysis import load_json, extract_monthly_costs


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"


class TestReporter(unittest.TestCase):

    def setUp(self):
        self.september = extract_monthly_costs(
            load_json(FIXTURES / "september-demo.json")
        )
        self.october = extract_monthly_costs(
            load_json(FIXTURES / "october-demo.json")
        )
        self.november = extract_monthly_costs(
            load_json(FIXTURES / "november-demo.json")
        )

    def test_percentage_change(self):
        result = percentage_change(
            Decimal("31.10"), Decimal("62.70")
        )
        self.assertEqual(
            result.quantize(Decimal("0.01")),
            Decimal("101.61"),
        )

    def test_percentage_change_with_zero_baseline(self):
        self.assertIsNone(
            percentage_change(Decimal("0"), Decimal("10"))
        )

    def test_negative_baseline_has_no_percentage(self):
        self.assertIsNone(
            percentage_change(Decimal("-5"), Decimal("-2"))
        )

    def test_format_percentage(self):
        self.assertEqual(
            format_percentage(Decimal("101.6077")),
            "101.61",
        )
        self.assertIsNone(format_percentage(None))

    def test_negative_service_amount_status(self):
        previous = {
            "services": {"EC2": Decimal("0")},
        }
        current = {
            "services": {"EC2": Decimal("-0.0000000824")},
        }

        comparison = build_service_comparison(previous, current)
        ec2 = next(item for item in comparison if item["service"] == "EC2")

        self.assertEqual(ec2["status"], "NEGATIVE_NET")
        self.assertIsNone(ec2["percentage_change"])
        self.assertEqual(
            ec2["current_cost"],
            Decimal("-0.0000000824"),
        )

    def test_service_comparison_detects_new_service(self):
        comparison = build_service_comparison(
            self.october, self.november
        )

        dynamodb = next(
            item for item in comparison
            if item["service"] == "Amazon DynamoDB"
        )

        self.assertEqual(dynamodb["status"], "NEW")
        self.assertEqual(dynamodb["current_cost"], Decimal("10.00"))

    def test_service_comparison_detects_increase(self):
        comparison = build_service_comparison(
            self.october, self.november
        )

        ec2 = next(
            item for item in comparison
            if item["service"] == "Amazon Elastic Compute Cloud"
        )

        self.assertEqual(ec2["status"], "INCREASED")
        self.assertEqual(ec2["change"], Decimal("21.25"))

    def test_build_anomaly_records_preserves_metadata(self):
        anomaly = {
            "service": "Amazon EC2",
            "severity": "HIGH",
            "reason": "UNUSUAL_INCREASE",
            "baseline": Decimal("10"),
            "actual": Decimal("25"),
            "increase": Decimal("15"),
            "percentage_increase": Decimal("150"),
            "historical_values": [
                Decimal("10"),
                Decimal("12"),
                Decimal("-2"),
            ],
            "valid_observation_count": 2,
            "excluded_observation_count": 1,
            "baseline_method": "MEDIAN",
            "percentage_threshold": Decimal("50"),
            "minimum_increase_threshold": Decimal("5"),
        }

        records = build_anomaly_records([anomaly], "USD")

        self.assertEqual(len(records), 1)

        record = records[0]

        self.assertEqual(record["service"], "Amazon EC2")
        self.assertEqual(record["baseline"], "10")
        self.assertEqual(record["current"], "25")
        self.assertEqual(record["increase"], "15")
        self.assertEqual(record["baseline_method"], "MEDIAN")

        self.assertEqual(
            record["historical_values"],
            ["10", "12", "-2"],
        )

        self.assertEqual(record["valid_observation_count"], 2)
        self.assertEqual(record["excluded_observation_count"], 1)
        self.assertEqual(record["percentage_threshold"], "50.00")
        self.assertEqual(record["minimum_increase_threshold"], "5")
        self.assertEqual(record["currency"], "USD")

    def test_rejects_historical_periods_out_of_order(self):
        from reporter import validate_periods

        with self.assertRaisesRegex(ValueError, "consecutive and chronological"):
            validate_periods(
                [self.october, self.september],
                self.november,
            )

    def test_rejects_duplicate_historical_periods(self):
        from reporter import validate_periods

        with self.assertRaisesRegex(ValueError, "consecutive and chronological"):
            validate_periods(
                [self.september, self.september],
                self.november,
            )

    def test_rejects_gap_before_current_period(self):
        from reporter import validate_periods

        current = self.november.copy()
        current["start"] = "2026-11-02"

        with self.assertRaisesRegex(ValueError, "consecutive and chronological"):
            validate_periods(
                [self.september, self.october],
                current,
            )

    def test_rejects_invalid_reporting_dates(self):
        from reporter import validate_periods

        current = self.november.copy()
        current["start"] = "invalid-date"

        with self.assertRaisesRegex(ValueError, "Invalid or missing dates"):
            validate_periods(
                [self.september, self.october],
                current,
            )

    def test_generate_report_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)

            generate_reports(
                [
                    FIXTURES / "september-demo.json",
                    FIXTURES / "october-demo.json",
                ],
                FIXTURES / "november-demo.json",
                output_dir,
            )

            summary_path = output_dir / "summary.json"
            comparison_path = output_dir / "service_comparison.csv"
            anomalies_path = output_dir / "anomalies.json"

            self.assertTrue(summary_path.exists())
            self.assertTrue(comparison_path.exists())
            self.assertTrue(anomalies_path.exists())

            summary = json.loads(
                summary_path.read_text(encoding="utf-8")
            )

            self.assertEqual(summary["previous_period"]["total_cost"], "31.10")
            self.assertEqual(summary["current_period"]["total_cost"], "62.70")
            self.assertEqual(summary["total_change"], "31.60")
            self.assertEqual(summary["anomaly_count"], 2)

            with comparison_path.open(
                newline="", encoding="utf-8"
            ) as file:
                rows = list(csv.DictReader(file))

            self.assertTrue(
                any(row["service"] == "Amazon DynamoDB" for row in rows)
            )

            anomalies = json.loads(
                anomalies_path.read_text(encoding="utf-8")
            )

            self.assertEqual(len(anomalies), 2)
            self.assertEqual(
                {item["severity"] for item in anomalies},
                {"HIGH"},
            )
    def test_rejects_currency_mismatch_in_historical_months(self):
        response = load_json(FIXTURES / "september-demo.json")

        for period in response["ResultsByTime"]:
            for group in period.get("Groups", []):
                group["Metrics"]["UnblendedCost"]["Unit"] = "EUR"

        with tempfile.TemporaryDirectory() as temp_dir:
            september_path = Path(temp_dir) / "september-eur.json"
            output_dir = Path(temp_dir) / "reports"

            september_path.write_text(
                json.dumps(response),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "different currencies"):
                generate_reports(
                    [
                        september_path,
                        FIXTURES / "october-demo.json",
                    ],
                    FIXTURES / "november-demo.json",
                    output_dir,
                )
if __name__ == "__main__":
    unittest.main()
