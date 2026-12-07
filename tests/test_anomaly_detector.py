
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

    def test_require_historical_data(self):
        with self.assertRaises(ValueError):
            detect_anomalies([], make_month({"EC2": "10"}))


if __name__ == "__main__":
    unittest.main()
