import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from http.server import ThreadingHTTPServer
from unittest.mock import patch

import server
from server import Handler, demo_copy


class DemoCopyTests(unittest.TestCase):
    def test_includes_product_and_verified_benefits(self):
        copy = demo_copy(
            {
                "product": "手冲咖啡礼盒",
                "audience": "咖啡新手",
                "benefits": "云南中度烘焙豆",
                "platform": "小红书",
                "tone": "真诚自然",
            }
        )
        self.assertIn("手冲咖啡礼盒", copy)
        self.assertIn("云南中度烘焙豆", copy)
        self.assertIn("小红书", copy)
        self.assertIn("发布前", copy)

    def test_uses_safe_defaults_for_optional_fields(self):
        copy = demo_copy({"product": "手工皂"})
        self.assertIn("手工皂", copy)
        self.assertIn("注重品质与实用性的顾客", copy)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def post_json(self, path, value):
        connection = HTTPConnection("127.0.0.1", self.port)
        body = json.dumps(value).encode("utf-8")
        connection.request(
            "POST", path, body=body, headers={"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        result = json.loads(response.read())
        connection.close()
        return response.status, result

    def test_generation_requires_product(self):
        status, result = self.post_json("/api/generate", {"product": " "})
        self.assertEqual(status, 400)
        self.assertIn("商品", result["error"])

    def test_generation_returns_demo_without_api_key(self):
        status, result = self.post_json(
            "/api/generate", {"product": "手工皂", "benefits": "植物油配方"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(result["mode"], "demo")
        self.assertIn("手工皂", result["content"])

    def test_rejects_oversized_fields(self):
        status, result = self.post_json(
            "/api/generate", {"product": "a" * 2001}
        )
        self.assertEqual(status, 400)
        self.assertIn("字段过长", result["error"])

    def test_reports_invalid_model_json(self):
        class InvalidResponse:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                return b"not-json"

        with patch.object(server, "API_KEY", "test-key"), patch.object(
            server, "urlopen", return_value=InvalidResponse()
        ):
            with self.assertRaisesRegex(RuntimeError, "无效 JSON"):
                server.generate_copy({"product": "手工皂"})


if __name__ == "__main__":
    unittest.main()
