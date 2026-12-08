from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.guardian import RiskTier, ToolPolicy
from core.tool_registry import ExecutionContext
from mission_control_api import create_app


class MissionControlApiTests(unittest.TestCase):
    def test_short_session_token_is_rejected(self) -> None:
        with self.assertRaises(RuntimeError):
            create_app("too-short")

    def test_authenticated_loopback_api_enforces_mode_and_action_policy(self) -> None:
        token = "t" * 64
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"ULTRON_DATA_DIR": tmp, "ULTRON_MAX_SPEND": "0"},
            clear=False,
        ):
            app = create_app(token)

            def screen_handler(arguments: dict, context: ExecutionContext) -> dict:
                context.checkpoint()
                return {"sent": True, "monitor": arguments.get("monitor")}

            app.state.registry.register(
                ToolPolicy(
                    tool_id="vision.analyze",
                    description="Analyze the selected screen",
                    risk_tier=RiskTier.READ_ONLY,
                    external_transmission=True,
                    required_capabilities=("screen",),
                ),
                screen_handler,
            )
            with TestClient(app) as client:
                self.assertEqual(client.get("/health").status_code, 200)
                self.assertEqual(client.get("/api/state").status_code, 401)
                self.assertEqual(
                    client.get(
                        "/api/state",
                        headers={"X-ULTRON-Token": token, "Origin": "https://attacker.example"},
                    ).status_code,
                    403,
                )
                state = client.get("/api/state", headers={"X-ULTRON-Token": token})
                self.assertEqual(state.status_code, 200)
                self.assertEqual(state.json()["mode"], "safe")
                self.assertFalse(state.json()["inference"]["paid_fallback"])

                changed = client.put(
                    "/api/mode",
                    headers={"X-ULTRON-Token": token},
                    json={"mode": "assist"},
                )
                self.assertEqual(changed.json()["mode"], "assist")

                action = client.post(
                    "/api/actions",
                    headers={"X-ULTRON-Token": token},
                    json={"tool_id": "system.status", "arguments": {}},
                )
                self.assertEqual(action.status_code, 200)
                self.assertEqual(action.json()["status"], "completed")
                self.assertEqual(action.json()["result"]["spend_limit_usd"], "0")

                mismatched_grant = client.post(
                    "/api/consent",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "capability": "screen",
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 1},
                        "purpose": "Analyze the selected screen",
                    },
                ).json()["consent_id"]
                mismatched_action = client.post(
                    "/api/actions",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 2},
                        "capability": "screen",
                        "consent_id": mismatched_grant,
                    },
                )
                self.assertEqual(mismatched_action.json()["status"], "blocked")
                mismatched_replay = client.post(
                    "/api/actions",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 1},
                        "capability": "screen",
                        "consent_id": mismatched_grant,
                    },
                )
                self.assertEqual(mismatched_replay.json()["status"], "blocked")

                consent = client.post(
                    "/api/consent",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "capability": "screen",
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 1},
                        "purpose": "Analyze the selected screen",
                    },
                )
                self.assertEqual(consent.status_code, 200)
                consent_id = consent.json()["consent_id"]
                screen_action = client.post(
                    "/api/actions",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 1},
                        "capability": "screen",
                        "consent_id": consent_id,
                    },
                )
                self.assertEqual(screen_action.json()["status"], "completed")
                self.assertEqual(screen_action.json()["result"]["monitor"], 1)
                replay = client.post(
                    "/api/actions",
                    headers={"X-ULTRON-Token": token},
                    json={
                        "tool_id": "vision.analyze",
                        "arguments": {"monitor": 1},
                        "capability": "screen",
                        "consent_id": consent_id,
                    },
                )
                self.assertEqual(replay.json()["status"], "blocked")

                audit = client.get("/api/audit", headers={"X-ULTRON-Token": token})
                self.assertEqual(audit.status_code, 200)
                self.assertTrue(audit.json()["chain_valid"])


if __name__ == "__main__":
    unittest.main()
