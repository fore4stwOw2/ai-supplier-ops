import http.client
import json
import threading
import unittest

from app import create_server, example


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, method, path, body=None, **headers):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers.setdefault("Host", self.server.host)
        if body is not None:
            headers.setdefault("Content-Type", "application/json")
            headers["Content-Length"] = str(len(body))
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response, data

    def test_static_security_headers_and_head(self):
        response, _ = self.request("GET", "/")
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Server"), "LensOps/1.0")
        self.assertEqual(response.getheader("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
        self.assertIn("default-src 'self'", response.getheader("Content-Security-Policy"))
        head, data = self.request("HEAD", "/")
        self.assertEqual(head.status, 200)
        self.assertEqual(data, b"")

    def test_host_origin_and_invalid_json(self):
        response, _ = self.request("GET", "/api", Host="evil.test")
        self.assertEqual(response.status, 403)
        body = json.dumps({"action": "reset", "version": self.server.workspace.version})
        response, _ = self.request("POST", "/api", body, Origin="http://evil.test")
        self.assertEqual(response.status, 403)
        response, raw = self.request("POST", "/api", "{", Origin=f"http://{self.server.host}")
        self.assertEqual(response.status, 400)
        self.assertEqual(json.loads(raw)["error"], "请检查输入格式或刷新页面")

    def test_request_size_and_version_conflict(self):
        oversized = "x" * (128 * 1024 + 1)
        response, _ = self.request("POST", "/api", oversized, Origin=f"http://{self.server.host}")
        self.assertEqual(response.status, 400)
        response, raw = self.request(
            "POST",
            "/api",
            json.dumps({"action": "preview", "csv": example("quotes.csv"), "version": "stale"}),
            Origin=f"http://{self.server.host}",
        )
        self.assertEqual(response.status, 400)
        self.assertEqual(json.loads(raw)["error"], "数据已变动，请刷新页面并重新预览")


if __name__ == "__main__":
    unittest.main()
