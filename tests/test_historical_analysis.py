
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

    def test_empty_response_periods(self):
        with self.assertRaises(ValueError):
            extract_monthly_costs({"ResultsByTime": []})


if __name__ == "__main__":
    unittest.main()
