
import unittest
from decimal import Decimal

from anomaly_detector import detect_anomalies
from historical_analysis import extract_monthly_costs


def make_month(costs):
    response = {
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

    return extract_monthly_costs(response)


class AnomalyDetectorTests(unittest.TestCase):

    def test_detect_unusual_increase(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "12"}),
        ]
        current = make_month({"EC2": "30"})

        result = detect_anomalies(previous, current)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["service"], "EC2")
        self.assertEqual(result[0]["severity"], "HIGH")

    def test_detect_new_service(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "12"}),
        ]
        current = make_month({
            "EC2": "12",
            "Lambda": "10",
        })

        result = detect_anomalies(previous, current)

        new_service = next(
            item for item in result
            if item["service"] == "Lambda"
        )

        self.assertEqual(new_service["reason"], "NEW_SERVICE")
        self.assertEqual(new_service["severity"], "HIGH")

    def test_ignore_small_increase(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "12"}),
        ]
        current = make_month({"EC2": "13"})

        result = detect_anomalies(previous, current)

        self.assertEqual(result, [])

    def test_ignore_decrease(self):
        previous = [
            make_month({"EC2": "20"}),
            make_month({"EC2": "22"}),
        ]
        current = make_month({"EC2": "10"})

        result = detect_anomalies(previous, current)

        self.assertEqual(result, [])

    def test_median_baseline_resists_historical_outlier(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "12"}),
            make_month({"EC2": "100"}),
        ]
        current = make_month({"EC2": "30"})

        result = detect_anomalies(previous, current)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["baseline"], Decimal("12"))
        self.assertEqual(result[0]["increase"], Decimal("18"))
        self.assertEqual(result[0]["reason"], "UNUSUAL_INCREASE")

    def test_negative_historical_value_excluded_from_baseline(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "-5"}),
            make_month({"EC2": "12"}),
        ]
        current = make_month({"EC2": "30"})

        result = detect_anomalies(previous, current)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["baseline"], Decimal("11"))

    def test_negative_only_history_is_not_new_service(self):
        previous = [
            make_month({"EC2": "-5"}),
            make_month({"EC2": "-2"}),
        ]
        current = make_month({"EC2": "20"})

        result = detect_anomalies(previous, current)

        self.assertEqual(result, [])

    def test_negative_current_amount_does_not_trigger_anomaly(self):
        previous = [
            make_month({"EC2": "10"}),
            make_month({"EC2": "12"}),
        ]
        current = make_month({"EC2": "-8"})

        result = detect_anomalies(previous, current)

        self.assertEqual(result, [])

    def test_reject_negative_percentage_threshold(self):
        previous = [make_month({"EC2": "10"})]
        current = make_month({"EC2": "20"})

        with self.assertRaises(ValueError):
            detect_anomalies(
                previous, current,
                percentage_threshold=Decimal("-1")
            )

    def test_reject_negative_minimum_increase(self):
        previous = [make_month({"EC2": "10"})]
        current = make_month({"EC2": "20"})

        with self.assertRaises(ValueError):
            detect_anomalies(
                previous, current,
                minimum_increase=Decimal("-1")
            )

    def test_reject_non_numeric_threshold(self):
        previous = [make_month({"EC2": "10"})]
        current = make_month({"EC2": "20"})

        with self.assertRaises(ValueError):
            detect_anomalies(
                previous, current,
                percentage_threshold="invalid"
            )

    def test_reject_non_finite_threshold(self):
        previous = [make_month({"EC2": "10"})]
        current = make_month({"EC2": "20"})

        with self.assertRaises(ValueError):
            detect_anomalies(
                previous, current,
                percentage_threshold=Decimal("NaN")
            )

    def test_require_historical_data(self):
        with self.assertRaises(ValueError):
            detect_anomalies([], make_month({"EC2": "10"}))
    def test_anomalies_are_sorted_deterministically(self):
        previous = [
            make_month({
                "EC2": "10",
                "S3": "10",
                "Lambda": "10",
            })
        ]

        current = make_month({
            "EC2": "25",
            "S3": "25",
            "Lambda": "30",
        })

        anomalies = detect_anomalies(previous, current)

        self.assertEqual(
            [item["service"] for item in anomalies],
            ["Lambda", "EC2", "S3"],
        )

if __name__ == "__main__":
    unittest.main()
