"""Сквозной прогон с локальной заглушкой вместо модели: ключ и интернет не нужны."""
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from src.insights import build_items
from src.llm import make_summary
from src.rules import build_facts, detect_signals, read_rows


class FakeModel(BaseHTTPRequestHandler):
    reply_text = "{}"

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        body = {"choices": [{"message": {"content": self.reply_text}}]}
        payload = json.dumps(body).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeModel)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        rows, cls.dates = read_rows("data/sales.csv")
        cls.facts = build_facts(rows)
        cls.items = build_items(cls.facts, detect_signals(cls.facts))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        os.environ["LLM_API_KEY"] = "test-key"
        os.environ["LLM_BASE_URL"] = f"http://127.0.0.1:{self.server.server_port}/v1"

    def tearDown(self):
        for key in ("LLM_API_KEY", "LLM_BASE_URL"):
            os.environ.pop(key, None)

    def run_summary(self):
        return make_summary(self.facts, self.items, self.dates, log=lambda *_: None)

    def test_good_reply_is_used(self):
        FakeModel.reply_text = json.dumps(
            {"summary": "Сводка за 08.10. LAMP-01: остатка на 2 дня, под риском 31 500 ₽/день."},
            ensure_ascii=False)
        text, source = self.run_summary()
        self.assertEqual(source, "llm")
        self.assertIn("LAMP-01", text)

    def test_invented_number_falls_back_to_template(self):
        FakeModel.reply_text = json.dumps(
            {"summary": "Сводка за 08.10. LAMP-01: маржа упала на 47%, снижайте цену."},
            ensure_ascii=False)
        text, source = self.run_summary()
        self.assertEqual(source, "template")
        self.assertIn("Сначала это", text)


if __name__ == "__main__":
    unittest.main()
