import json
import unittest

from desktop_app.bridge import MAX_LINE, parse_request


class DesktopBridgeProtocolTests(unittest.TestCase):
    def test_accepts_object_request(self):
        message = parse_request(json.dumps({"command": "status.get", "payload": {}}))
        self.assertEqual(message["command"], "status.get")

    def test_rejects_non_object_json(self):
        with self.assertRaisesRegex(ValueError, "JSON object"):
            parse_request("[]")

    def test_rejects_oversized_request(self):
        with self.assertRaisesRegex(ValueError, "allowed size"):
            parse_request(" " * (MAX_LINE + 1))

    def test_rejects_invalid_json(self):
        with self.assertRaises(json.JSONDecodeError):
            parse_request("{broken")


if __name__ == "__main__":
    unittest.main()
