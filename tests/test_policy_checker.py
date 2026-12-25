
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from policies.policy_checker import check_infracost_policies


class InfracostPolicyTests(unittest.TestCase):

    def make_report(self, finops=None, tagging=None):
        return {
            "projects": [
                {
                    "finops_results": finops or [],
                    "tagging_results": tagging or [],
                }
            ]
        }

    def test_clean_report_passes(self):
        report = self.make_report()

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_public_ipv4_violation_fails(self):
        report = self.make_report(
            finops=[
                {
                    "policy_name": "Disable public IPv4",
                    "policy_slug": "aws-ec2-disable-associate-public-ipv4",
                    "failing_resources": [
                        {"name": "aws_instance.app"}
                    ],
                }
            ]
        )

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(len(errors), 1)
        self.assertIn("Security policy", errors[0])
        self.assertEqual(warnings, [])

    def test_tagging_violation_fails(self):
        report = self.make_report(
            tagging=[
                {
                    "policy_name": "FinOps tags",
                    "failing_resources": [
                        {"address": "aws_instance.app"}
                    ],
                }
            ]
        )

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(len(errors), 1)
        self.assertIn("Tagging policy", errors[0])
        self.assertEqual(warnings, [])

    def test_graviton_recommendation_warns(self):
        report = self.make_report(
            finops=[
                {
                    "policy_name": "Consider using Graviton",
                    "policy_slug": "aws-use-graviton-ec2-instance",
                    "failing_resources": [
                        {"name": "aws_instance.app"}
                    ],
                }
            ]
        )

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("recommendation", warnings[0])

    def test_empty_failing_resources_do_not_trigger_warning(self):
        report = self.make_report(
            finops=[
                {
                    "policy_name": "Graviton recommendation",
                    "policy_slug": "aws-use-graviton-ec2-instance",
                    "failing_resources": [],
                }
            ]
        )

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_missing_projects_fails(self):
        report = {"projects": []}

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(len(errors), 1)
        self.assertIn("no projects", errors[0])
        self.assertEqual(warnings, [])

    def test_invalid_finops_results_fails(self):
        report = {
            "projects": [
                {"finops_results": "invalid"}
            ]
        }

        errors, warnings = check_infracost_policies(report)

        self.assertEqual(len(errors), 1)
        self.assertIn("Invalid Infracost FinOps", errors[0])
        self.assertEqual(warnings, [])


if __name__ == "__main__":
    unittest.main()
