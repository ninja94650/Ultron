from __future__ import annotations

import inspect
import tempfile
import threading
import unittest
from decimal import Decimal
from pathlib import Path

from core.audit_log import AuditLog
from core.guardian import ApprovalKind, GuardianPolicy, OperationMode, RiskTier, ToolPolicy
from core.mission_graph import MissionGraphRuntime, _redact
from core.orchestrator import _MissionRunner
from core.tool_registry import ExecutionContext, ToolRegistry


class GuardianPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.guardian = GuardianPolicy()

    def policy(self, tier: RiskTier, **kwargs) -> ToolPolicy:
        return ToolPolicy(tool_id="test.action", description="Test action", risk_tier=tier, **kwargs)

    def test_tier_zero_runs_without_prompt_in_both_modes(self) -> None:
        for mode in OperationMode:
            result = self.guardian.evaluate(self.policy(RiskTier.READ_ONLY), mode)
            self.assertEqual(result.kind, ApprovalKind.NONE)

    def test_reversible_tier_one_differs_by_mode(self) -> None:
        policy = self.policy(RiskTier.REVERSIBLE, reversible=True)
        self.assertEqual(self.guardian.evaluate(policy, OperationMode.ASSIST).kind, ApprovalKind.NONE)
        self.assertEqual(self.guardian.evaluate(policy, OperationMode.SAFE).kind, ApprovalKind.APPROVAL)

    def test_tier_two_always_requires_approval(self) -> None:
        policy = self.policy(RiskTier.SENSITIVE, reversible=True)
        for mode in OperationMode:
            self.assertEqual(self.guardian.evaluate(policy, mode).kind, ApprovalKind.APPROVAL)

    def test_tier_three_requires_exact_confirmation(self) -> None:
        decision = self.guardian.evaluate(self.policy(RiskTier.CRITICAL), OperationMode.ASSIST)
        self.assertEqual(decision.kind, ApprovalKind.TYPED_CONFIRMATION)
        self.assertFalse(self.guardian.validate_confirmation(decision, "confirm"))
        self.assertTrue(self.guardian.validate_confirmation(decision, "CONFIRM"))

    def test_zero_spend_is_a_hard_block(self) -> None:
        policy = self.policy(RiskTier.READ_ONLY, estimated_cost_usd=Decimal("0.01"))
        decision = self.guardian.evaluate(policy, OperationMode.ASSIST)
        self.assertEqual(decision.kind, ApprovalKind.BLOCKED)

    def test_private_data_transmission_needs_explicit_consent(self) -> None:
        policy = self.policy(
            RiskTier.READ_ONLY,
            external_transmission=True,
            required_capabilities=("external_transmission",),
        )
        self.assertEqual(
            self.guardian.evaluate(policy, OperationMode.ASSIST, capability="external_transmission").kind,
            ApprovalKind.BLOCKED,
        )
        self.assertEqual(
            self.guardian.evaluate(
                policy,
                OperationMode.ASSIST,
                consent_granted=True,
                capability="external_transmission",
            ).kind,
            ApprovalKind.NONE,
        )

    def test_external_tool_must_declare_exact_consent_capability(self) -> None:
        with self.assertRaises(ValueError):
            self.policy(RiskTier.READ_ONLY, external_transmission=True)


    def test_screen_capture_needs_explicit_consent_even_when_read_only(self) -> None:
        policy = self.policy(RiskTier.READ_ONLY, required_capabilities=("screen",))
        self.assertEqual(
            self.guardian.evaluate(policy, OperationMode.ASSIST, capability="screen").kind,
            ApprovalKind.BLOCKED,
        )


class LegacyExecutionSafetyTests(unittest.TestCase):
    def test_legacy_runner_does_not_execute_generated_code_on_host(self) -> None:
        source = inspect.getsource(_MissionRunner.test_runner)
        self.assertNotIn("subprocess.run", source)
        self.assertIn("not executed", source.lower())


class ApprovalRedactionTests(unittest.TestCase):
    def test_sensitive_argument_keys_and_inline_credentials_are_redacted(self) -> None:
        value = _redact(
            {
                "apiKey": "do-not-show",
                "command": "tool --api_key=inline-secret Bearer abcdefghijklmnopqrstuvwxyz123456",
            }
        )
        rendered = str(value)
        for secret in ("do-not-show", "inline-secret", "abcdefghijklmnopqrstuvwxyz123456"):
            self.assertNotIn(secret, rendered)
        self.assertIn("[REDACTED]", rendered)


class AuditLogTests(unittest.TestCase):
    def test_concurrent_appends_preserve_a_single_hash_chain(self) -> None:
        from concurrent.futures import ThreadPoolExecutor

        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLog(Path(tmp) / "audit.sqlite3")
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda index: audit.append("parallel_event", {"index": index}), range(40)))
            self.assertTrue(audit.verify_chain())
            self.assertEqual(len(audit.list_events(limit=100)), 40)

    def test_append_only_chain_verifies_and_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            audit = AuditLog(Path(tmp) / "audit.sqlite3")
            audit.append("action_requested", {"tool_id": "test.read"})
            audit.append("action_completed", {"ok": True})
            self.assertTrue(audit.verify_chain())
            with audit._connection() as conn:
                conn.execute("UPDATE audit_events SET payload_json = '{}' WHERE id = 1")
            self.assertFalse(audit.verify_chain())


class MissionGraphTests(unittest.TestCase):
    def make_runtime(self, tmp: str):
        registry = ToolRegistry()
        calls: list[dict] = []

        def handler(arguments: dict, context: ExecutionContext) -> dict:
            context.checkpoint()
            calls.append(arguments)
            return {"ok": True, "value": arguments.get("value")}

        registry.register(
            ToolPolicy(
                tool_id="test.sensitive",
                description="A test-only sensitive action",
                risk_tier=RiskTier.SENSITIVE,
            ),
            handler,
        )
        registry.register(
            ToolPolicy(
                tool_id="test.critical",
                description="A test-only critical action",
                risk_tier=RiskTier.CRITICAL,
                confirmation_phrase="DELETE TEST DATA",
            ),
            handler,
        )
        audit = AuditLog(Path(tmp) / "audit.sqlite3")
        runtime = MissionGraphRuntime(
            registry,
            GuardianPolicy(),
            audit,
            checkpoint_path=Path(tmp) / "checkpoints.sqlite3",
        )
        return runtime, calls

    def test_tier_two_interrupts_then_resumes_after_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, calls = self.make_runtime(tmp)
            try:
                result = runtime.start_action(
                    "action-sensitive",
                    "test.sensitive",
                    {"value": "approved"},
                    OperationMode.ASSIST,
                )
                self.assertEqual(result["status"], "awaiting_approval")
                self.assertEqual(len(runtime.list_pending_approvals()), 1)
                completed = runtime.resume_action("action-sensitive", approved=True)
                self.assertEqual(completed["status"], "completed")
                self.assertEqual(calls, [{"value": "approved"}])
            finally:
                runtime.close()

    def test_tier_three_rejects_wrong_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, calls = self.make_runtime(tmp)
            try:
                result = runtime.start_action(
                    "action-critical",
                    "test.critical",
                    {"value": "must-not-run"},
                    OperationMode.ASSIST,
                )
                self.assertEqual(result["status"], "awaiting_approval")
                rejected = runtime.resume_action(
                    "action-critical",
                    approved=True,
                    confirmation="CONFIRM",
                )
                self.assertEqual(rejected["status"], "denied")
                self.assertEqual(calls, [])
            finally:
                runtime.close()

    def test_tier_three_accepts_action_bound_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, calls = self.make_runtime(tmp)
            try:
                result = runtime.start_action(
                    "action-bound-confirm",
                    "test.critical",
                    {"value": "confirmed"},
                    OperationMode.SAFE,
                )
                self.assertEqual(result["status"], "awaiting_approval")
                phrase = runtime.list_pending_approvals()[0]["confirmation_phrase"]
                self.assertEqual(phrase, "DELETE TEST DATA ONFIRM")
                completed = runtime.resume_action(
                    "action-bound-confirm",
                    approved=True,
                    confirmation=phrase,
                )
                self.assertEqual(completed["status"], "completed")
                self.assertEqual(calls, [{"value": "confirmed"}])
            finally:
                runtime.close()

    def test_pending_approval_is_recovered_from_sqlite_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, calls = self.make_runtime(tmp)
            audit = runtime.audit
            checkpoint_path = runtime.checkpoint_path
            runtime.start_action(
                "action-recovery",
                "test.sensitive",
                {"value": "after-restart"},
                OperationMode.SAFE,
            )
            runtime._connection.close()
            recovered = MissionGraphRuntime(
                runtime.registry,
                GuardianPolicy(),
                audit,
                checkpoint_path=checkpoint_path,
            )
            try:
                self.assertEqual(len(recovered.list_pending_approvals()), 1)
                completed = recovered.resume_action("action-recovery", approved=True)
                self.assertEqual(completed["status"], "completed")
                self.assertEqual(calls, [{"value": "after-restart"}])
            finally:
                recovered.close()

    def test_global_stop_signals_running_tool_before_it_can_finish(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = ToolRegistry()
            started = threading.Event()
            release = threading.Event()

            def slow_handler(_arguments: dict, context: ExecutionContext) -> dict:
                started.set()
                release.wait(timeout=5)
                context.checkpoint()
                return {"unexpected": "completed"}

            registry.register(
                ToolPolicy(
                    tool_id="test.slow",
                    description="Cooperative stop test",
                    risk_tier=RiskTier.REVERSIBLE,
                    reversible=True,
                ),
                slow_handler,
            )
            runtime = MissionGraphRuntime(
                registry,
                GuardianPolicy(),
                AuditLog(Path(tmp) / "audit.sqlite3"),
                checkpoint_path=Path(tmp) / "checkpoints.sqlite3",
            )
            result: dict = {}
            worker = threading.Thread(
                target=lambda: result.update(
                    runtime.start_action("action-running-stop", "test.slow", {}, OperationMode.ASSIST)
                )
            )
            try:
                worker.start()
                self.assertTrue(started.wait(timeout=3))
                stop_result = runtime.stop_all()
                self.assertEqual(stop_result["active_actions_signalled"], 1)
                self.assertEqual(stop_result["pending_approvals_cancelled"], 0)
                release.set()
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(result["status"], "cancelled")
            finally:
                release.set()
                worker.join(timeout=5)
                runtime.close()

    def test_global_stop_invalidates_pending_approval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runtime, calls = self.make_runtime(tmp)
            try:
                runtime.start_action(
                    "action-stop",
                    "test.sensitive",
                    {"value": "must-not-run"},
                    OperationMode.SAFE,
                )
                stop_result = runtime.stop_all()
                self.assertEqual(stop_result["pending_approvals_cancelled"], 1)
                self.assertEqual(runtime.list_pending_approvals(), [])
                with self.assertRaises(KeyError):
                    runtime.resume_action("action-stop", approved=True)
                self.assertEqual(calls, [])
            finally:
                runtime.close()


if __name__ == "__main__":
    unittest.main()
