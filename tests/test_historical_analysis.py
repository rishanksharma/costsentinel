
import unittest
from decimal import Decimal

from historical_analysis import (
    compare_months,
    extract_monthly_costs,
)


def make_response(costs):
    """Build a minimal Cost Explorer response for testing."""
    return {
        "ResultsByTime": [
            {
                "TimePeriod": {
                    "Start": "2026-09-01",
                    "End": "2026-10-01",
                },
                "Estimated": False,
                "Groups": [
                    {
                        "Keys": [service],
                        "Metrics": {
                            "UnblendedCost": {
                                "Amount": str(amount),
                                "Unit": "USD",
                            }
                        },
                    }
                    for service, amount in costs.items()
                ],
            }
        ]
    }


class HistoricalAnalysisTests(unittest.TestCase):

    def test_extract_monthly_total(self):
        report = extract_monthly_costs(
            make_response({
                "EC2": "10.00",
                "S3": "5.00",
            })
        )

        self.assertEqual(report["total"], Decimal("15.00"))

    def test_detect_cost_increase(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "10.00"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "15.00"})
        )

        result = compare_months(previous, current)

        self.assertEqual(result["difference"], Decimal("5.00"))
        self.assertEqual(result["percentage"], Decimal("50.00"))

    def test_detect_new_service(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "10.00"})
        )
        current = extract_monthly_costs(
            make_response({
                "EC2": "10.00",
                "Lambda": "2.00",
            })
        )

        result = compare_months(previous, current)
        lambda_change = next(
            item for item in result["services"]
            if item["service"] == "Lambda"
        )

        self.assertEqual(lambda_change["status"], "NEW")
        self.assertEqual(lambda_change["difference"], Decimal("2.00"))

    def test_detect_decrease(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "20.00"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "12.00"})
        )

        result = compare_months(previous, current)

        self.assertEqual(result["difference"], Decimal("-8.00"))

    def test_zero_previous_spend(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "0"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "10.00"})
        )

        result = compare_months(previous, current)

        self.assertEqual(result["difference"], Decimal("10.00"))
        self.assertIsNone(result["percentage"])

    def test_preserve_tiny_monthly_cost(self):
        report = extract_monthly_costs(
            make_response({"EC2": "0.0000003268"})
        )

        self.assertEqual(
            report["total"],
            Decimal("0.0000003268"),
        )

    def test_preserve_tiny_service_cost_in_comparison(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "0"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "0.0000003268"})
        )

        result = compare_months(previous, current)

        self.assertEqual(
            result["difference"],
            Decimal("0.0000003268"),
        )

        ec2 = next(
            item for item in result["services"]
            if item["service"] == "EC2"
        )

        self.assertEqual(ec2["status"], "NEW")
        self.assertEqual(
            ec2["current"],
            Decimal("0.0000003268"),
        )
    def test_negative_service_amount_status(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "0"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "-0.0000000824"})
        )

        result = compare_months(previous, current)

        ec2 = next(
            item for item in result["services"]
            if item["service"] == "EC2"
        )

        self.assertEqual(ec2["status"], "NEGATIVE_NET")
        self.assertEqual(
            ec2["current"],
            Decimal("-0.0000000824"),
        )
        self.assertIsNone(ec2["percentage"])

    def test_negative_previous_amount_has_no_percentage(self):
        previous = extract_monthly_costs(
            make_response({"EC2": "-5.00"})
        )
        current = extract_monthly_costs(
            make_response({"EC2": "-2.00"})
        )

        result = compare_months(previous, current)

        self.assertIsNone(result["percentage"])

        ec2 = next(
            item for item in result["services"]
            if item["service"] == "EC2"
        )

        self.assertEqual(ec2["status"], "NEGATIVE_NET")
        self.assertIsNone(ec2["percentage"])

    def test_rejects_missing_period_dates(self):
        response = make_response({"EC2": "10.00"})
        del response["ResultsByTime"][0]["TimePeriod"]["Start"]

        with self.assertRaisesRegex(ValueError, "date"):
            extract_monthly_costs(response)

    def test_rejects_invalid_period_dates(self):
        response = make_response({"EC2": "10.00"})
        response["ResultsByTime"][0]["TimePeriod"]["Start"] = "invalid-date"

        with self.assertRaisesRegex(ValueError, "date"):
            extract_monthly_costs(response)

    def test_rejects_non_consecutive_periods(self):
        response = make_response({"EC2": "10.00"})
        second_period = make_response({"EC2": "5.00"})["ResultsByTime"][0]
        second_period["TimePeriod"] = {
            "Start": "2026-10-02",
            "End": "2026-11-01",
        }
        response["ResultsByTime"].append(second_period)

        with self.assertRaisesRegex(ValueError, "consecutive"):
            extract_monthly_costs(response)

    def test_rejects_mixed_currencies_across_periods(self):
        response = make_response({"EC2": "10.00"})
        second_period = make_response({"S3": "5.00"})["ResultsByTime"][0]
        second_period["TimePeriod"] = {
            "Start": "2026-10-01",
            "End": "2026-11-01",
        }
        second_period["Groups"][0]["Metrics"]["UnblendedCost"]["Unit"] = "EUR"
        response["ResultsByTime"].append(second_period)

        with self.assertRaisesRegex(ValueError, "currency"):
            extract_monthly_costs(response)

    def test_empty_response_periods(self):
        with self.assertRaises(ValueError):
            extract_monthly_costs({"ResultsByTime": []})


if __name__ == "__main__":
    unittest.main()
