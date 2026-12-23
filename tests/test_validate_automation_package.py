from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


SDK_ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = SDK_ROOT / "validate_automation_package.py"


class AutomationPackageValidatorCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="ledge9-package-")
        self.package = Path(self.temp_dir.name) / "demo-package"
        (self.package / "fixtures").mkdir(parents=True)
        (self.package / "evals").mkdir()
        self.write_yaml(
            "automation.yaml",
            {
                "schema_version": "v1",
                "id": "demo.faq-reply",
                "version": "0.1.0",
                "name": "Demo FAQ Reply",
                "description": "Replies to a demo FAQ.",
                "triggers": [
                    {
                        "kind": "connector.event",
                        "source": "demo-messenger",
                        "event_type": "message.received",
                    }
                ],
                "required_capabilities": ["messenger:send"],
                "outbound_policy": {"default_approval_mode": "dry_run"},
            },
        )
        self.write_yaml(
            "workflow.yaml",
            {
                "schema_version": "v1",
                "steps": [
                    {
                        "id": "propose_reply",
                        "kind": "action.propose",
                        "capability": "messenger:send",
                        "risk_level": "low",
                        "inputs": {
                            "target": "{{ trigger.payload.recipient }}",
                            "text": "Demo reply",
                            "idempotency_key": "reply:{{ trigger.event_id }}",
                        },
                    }
                ],
            },
        )
        self.write_json(
            "fixtures/message.json",
            {
                "event_id": "evt-demo-001",
                "tenant_id": "demo-workspace",
                "source": "demo-messenger",
                "event_type": "message.received",
                "payload": {"recipient": "demo-recipient"},
            },
        )
        self.write_yaml(
            "evals/cases.yaml",
            {
                "schema_version": "v1",
                "cases": [
                    {
                        "id": "reply-proposal",
                        "fixture": "fixtures/message.json",
                        "expect": {
                            "proposed_actions": [
                                {
                                    "capability": "messenger:send",
                                    "risk_level": "low",
                                    "target": "demo-recipient",
                                    "idempotency_key": "reply:evt-demo-001",
                                }
                            ]
                        },
                    }
                ],
            },
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def write_yaml(self, relative_path: str, value: dict) -> None:
        path = self.package / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(value, sort_keys=False), encoding="utf-8")

    def write_json(self, relative_path: str, value: dict) -> None:
        path = self.package / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def run_validator(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(VALIDATOR), str(self.package)],
            check=False,
            capture_output=True,
            text=True,
        )

    def read_yaml(self, relative_path: str) -> dict:
        return yaml.safe_load((self.package / relative_path).read_text(encoding="utf-8"))

    def test_valid_package_passes(self) -> None:
        result = self.run_validator()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)
        self.assertIn("Validated 1 package(s)", result.stdout)

    def test_fixture_with_non_matching_trigger_fails(self) -> None:
        manifest = self.read_yaml("automation.yaml")
        manifest["triggers"][0]["source"] = "other-source"
        self.write_yaml("automation.yaml", manifest)

        result = self.run_validator()

        self.assertEqual(result.returncode, 1)
        self.assertIn("does not match any manifest trigger", result.stderr)

    def test_missing_fixture_fails(self) -> None:
        evals = self.read_yaml("evals/cases.yaml")
        evals["cases"][0]["fixture"] = "fixtures/missing.json"
        self.write_yaml("evals/cases.yaml", evals)

        result = self.run_validator()

        self.assertEqual(result.returncode, 1)
        self.assertIn("file does not exist: fixtures/missing.json", result.stderr)

    def test_eval_action_mismatch_fails(self) -> None:
        evals = self.read_yaml("evals/cases.yaml")
        evals["cases"][0]["expect"]["proposed_actions"][0]["target"] = "wrong-recipient"
        self.write_yaml("evals/cases.yaml", evals)

        result = self.run_validator()

        self.assertEqual(result.returncode, 1)
        self.assertIn("target mismatch", result.stderr)


if __name__ == "__main__":
    unittest.main()
