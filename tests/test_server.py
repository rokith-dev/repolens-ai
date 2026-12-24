import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer

from repolens.core import RepositoryIndex
from repolens.server import create_handler


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        (root / "main.py").write_text("def greet(name):\n    return 'hello ' + name\n", encoding="utf-8")
        self.index = RepositoryIndex(root)
        self.index.index()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(self.index))
        self.thread = threading.Thread(target=self.server.serve_forever)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()
        self.temp.cleanup()

    def test_ask_endpoint_returns_grounded_answer(self):
        request = urllib.request.Request(
            self.base + "/api/ask",
            data=json.dumps({"query": "How does greet work?"}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            result = json.loads(response.read())
        self.assertIn("main.py", result["answer"])
        self.assertEqual(result["sources"][0]["path"], "main.py")

    def test_query_is_required(self):
        request = urllib.request.Request(
            self.base + "/api/search",
            data=b"{}",
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        self.assertEqual(error.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
