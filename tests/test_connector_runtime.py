import unittest
from core.builtin_connectors import get_resource,list_resources
from core.connector_gateway import ConnectorGateway,GatewayDenied,InvocationContext,redact
from core.connector_worker import DisposableWorker,WorkerError
from core.tool_registry import ManifestError,ToolRegistry

def sample():
 return {"schema_version":1,"tool_id":"demo.connector","name":"Demo","version":"1.0.0",
 "publisher":"tests","source":"https://example.org/demo","license":"MIT","package_sha256":"a"*64,
 "transport":"isolated_worker","endpoints":[],"operations":[{"operation_id":"read.item","description":"Read item",
 "risk_tier":1,"capabilities":["public_data.read"],"input_schema":{"type":"object","properties":{"item":{"type":"string"}},"required":["item"],"additionalProperties":False},
 "output_schema":{"type":"object","properties":{"value":{"type":"string"}},"required":["value"],"additionalProperties":False},
 "data_categories":["D0"],"idempotent":True}]}
class Adapter:
 def invoke(self,operation_id,arguments,context:InvocationContext): return {"value":arguments["item"]}

class RuntimeTests(unittest.TestCase):
 def test_registry_quarantines_and_rejects_duplicate(self):
  reg=ToolRegistry(); item=reg.register(sample()); self.assertEqual(item.lifecycle,"quarantined")
  with self.assertRaises(ManifestError): reg.register(sample())
 def test_invalid_http_source_rejected(self):
  raw=sample(); raw["source"]="http://bad.test"
  with self.assertRaises(ManifestError): ToolRegistry().register(raw)
 def test_gateway_deny_by_default_then_read(self):
  tool=ToolRegistry().register(sample()); gw=ConnectorGateway(); gw.attach_adapter(tool.tool_id,Adapter())
  with self.assertRaises(GatewayDenied): gw.invoke(tool,"read.item",{"item":"x"})
  gw.enable(tool.tool_id,user_confirmed=True)
  self.assertEqual(gw.invoke(tool,"read.item",{"item":"x"}),{"value":"x"})
 def test_gateway_rejects_extra_input(self):
  tool=ToolRegistry().register(sample()); gw=ConnectorGateway(); gw.attach_adapter(tool.tool_id,Adapter()); gw.enable(tool.tool_id,user_confirmed=True)
  with self.assertRaises(ManifestError): gw.invoke(tool,"read.item",{"item":"x","extra":1})
 def test_sensitive_tier_requires_one_time_argument_bound_approval(self):
  raw=sample(); raw["operations"][0]["risk_tier"]=2; tool=ToolRegistry().register(raw)
  gw=ConnectorGateway(); gw.attach_adapter(tool.tool_id,Adapter()); gw.enable(tool.tool_id,user_confirmed=True)
  args={"item":"x"}; token=gw.issue_approval(tool,tool.operations[0],args,user_confirmed=True)
  self.assertEqual(gw.invoke(tool,"read.item",args,approval_token=token),{"value":"x"})
  with self.assertRaises(GatewayDenied): gw.invoke(tool,"read.item",args,approval_token=token)
 def test_tier_four_is_prohibited(self):
  raw=sample(); raw["operations"][0]["risk_tier"]=4; tool=ToolRegistry().register(raw)
  with self.assertRaises(GatewayDenied): ConnectorGateway().issue_approval(tool,tool.operations[0],{"item":"x"},user_confirmed=True)
 def test_redaction(self):
  safe=redact({"api_key":"secret","note":"Bearer token-value"})
  self.assertEqual(safe["api_key"],"[REDACTED]"); self.assertIn("[REDACTED]",safe["note"])
 def test_worker_disabled_by_default(self):
  with self.assertRaises(WorkerError): DisposableWorker().run("core.connector_worker_entry",{"action":"health"})
 def test_nine_resource_catalogue(self):
  self.assertEqual(len(list_resources()),9); self.assertEqual(get_resource("vslabs-ai").status,"quarantined_unverified")
if __name__=="__main__": unittest.main()
