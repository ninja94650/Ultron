import tempfile
import unittest
from pathlib import Path
from core.mission_control import ActionContext,ApprovalManager,AuditLog,CheckpointStore,PermissionMode,PolicyEngine,RiskTier,StopController,ToolRegistry,ToolSpec,MissionStopped
class MissionControlTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.audit=AuditLog(Path(self.tmp.name)/"audit.db")
        self.registry=ToolRegistry((ToolSpec("read",RiskTier.READ_ONLY,"read"),ToolSpec("write",RiskTier.REVERSIBLE,"write"),ToolSpec("shell",RiskTier.SENSITIVE,"shell"),ToolSpec("critical",RiskTier.CRITICAL,"critical"),ToolSpec("cloud",RiskTier.READ_ONLY,"cloud",external_transmission=True)))
        self.policy=PolicyEngine(self.registry); self.approvals=ApprovalManager(self.audit)
    def tearDown(self): self.tmp.cleanup()
    def test_unknown_denied_and_read_allowed(self):
        self.assertTrue(self.policy.evaluate(ActionContext("read",{})).allowed); self.assertFalse(self.policy.evaluate(ActionContext("missing",{})).allowed)
    def test_mode_and_sensitive_tiers(self):
        a=ActionContext("write",{}); self.assertTrue(self.policy.evaluate(a,PermissionMode.ASSIST).allowed); self.assertTrue(self.policy.evaluate(a,PermissionMode.SAFE).requires_approval)
        self.assertTrue(self.policy.evaluate(ActionContext("shell",{}),PermissionMode.ASSIST).requires_approval)
    def test_cloud_consent(self):
        self.assertFalse(self.policy.evaluate(ActionContext("cloud",{})).allowed); self.assertTrue(self.policy.evaluate(ActionContext("cloud",{},True)).allowed)
    def test_zero_spend(self):
        with self.assertRaises(ValueError): self.registry.register(ToolSpec("charge",RiskTier.CRITICAL,"charge",spend_capable=True))
        with self.assertRaises(ValueError): PolicyEngine(self.registry,max_spend=1)
    def test_approval_exact_and_one_shot(self):
        args={"cmd":"pytest"}; req=self.approvals.request("a1","shell",args,RiskTier.SENSITIVE)
        self.assertFalse(self.approvals.approve(req.request_id,{"cmd":"bad"}))
        req=self.approvals.request("a2","shell",args,RiskTier.SENSITIVE); self.assertTrue(self.approvals.approve(req.request_id,args))
        self.assertTrue(self.approvals.consume(req.request_id,"shell",args)); self.assertFalse(self.approvals.consume(req.request_id,"shell",args))
    def test_critical_requires_typed_phrase(self):
        args={"setting":"x"}; req=self.approvals.request("c1","critical",args,RiskTier.CRITICAL)
        self.assertFalse(self.approvals.approve(req.request_id,args,"yes"))
        req=self.approvals.request("c2","critical",args,RiskTier.CRITICAL); self.assertTrue(self.approvals.approve(req.request_id,args,req.confirmation_phrase))
    def test_audit_lifecycle(self):
        req=self.approvals.request("a3","shell",{"cmd":"pytest"},RiskTier.SENSITIVE); self.approvals.deny(req.request_id)
        events=[x["event"] for x in self.audit.recent()]; self.assertIn("approval_requested",events); self.assertIn("approval_denied",events)
    def test_stop_cancels_every_adapter(self):
        calls=[]; stop=StopController(); stop.register_canceller(lambda:calls.append("worker")); stop.register_canceller(lambda:(_ for _ in ()).throw(RuntimeError()))
        stop.register_canceller(lambda:calls.append("browser")); stop.stop("escape"); self.assertEqual(calls,["worker","browser"])
        with self.assertRaises(MissionStopped): stop.raise_if_stopped()
        stop.reset_for_new_mission(); self.assertFalse(stop.stopped)
    def test_checkpoint_round_trip(self):
        store=CheckpointStore(Path(self.tmp.name)/"state.db"); store.save("m1","interrupted","developer",{"attempt":2})
        self.assertEqual(store.load("m1")["state"]["attempt"],2); self.assertTrue(store.delete("m1")); self.assertIsNone(store.load("m1"))
if __name__=="__main__": unittest.main()
