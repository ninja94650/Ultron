import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from core.mission_control.bridge import LoopbackBridge


def request(url, token=None, method="GET"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    req = urllib.request.Request(url, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=2) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


class BridgeContractTests(unittest.TestCase):
    def test_authentication_and_route_allowlist(self):
        token = "a" * 64
        bridge = LoopbackBridge(token, 0, lambda: {"engine": "running"}, lambda: {"stopped": True})
        server = ThreadingHTTPServer(("127.0.0.1", 0), bridge._handler)
        bridge._port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{bridge._port}"
        try:
            self.assertEqual(request(base + "/v1/status")[0], 401)
            status, payload = request(base + "/v1/status", token)
            self.assertEqual(status, 200)
            self.assertEqual(payload["status"]["engine"], "running")
            self.assertEqual(request(base + "/v1/arbitrary", token)[0], 404)
            self.assertEqual(request(base + "/v1/status?x=1", token)[0], 404)
            self.assertTrue(request(base + "/v1/stop", token, "POST")[1]["result"]["stopped"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
