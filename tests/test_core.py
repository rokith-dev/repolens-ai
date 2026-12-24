import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from repolens.core import RepositoryIndex


class RepositoryIndexTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repository = Path(self.temp.name)
        (self.repository / "auth.py").write_text(
            "def authenticate_user(token):\n    return verify_token(token)\n",
            encoding="utf-8",
        )
        ignored = self.repository / "node_modules"
        ignored.mkdir()
        (ignored / "auth.js").write_text("authenticate_user token", encoding="utf-8")
        self.index = RepositoryIndex(self.repository)

    def tearDown(self):
        self.temp.cleanup()

    def test_index_and_search_returns_source_citation(self):
        self.assertEqual(self.index.index(), 1)
        results = self.index.search("authenticate user token")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].citation, "auth.py:1-2")
        self.assertIn("verify_token", results[0].content)

    def test_answer_includes_matching_sources_and_fallback_is_grounded(self):
        self.index.index()
        with patch.dict("os.environ", {}, clear=True):
            result = self.index.answer("How do we authenticate a token?")
        self.assertIn("auth.py:1-2", result["answer"])
        self.assertEqual(result["sources"][0]["path"], "auth.py")

    def test_search_without_matching_terms_returns_empty(self):
        self.index.index()
        self.assertEqual(self.index.search("unrelatedxyz"), [])

    def test_configured_provider_receives_grounded_context(self):
        response = MagicMock()
        response.__enter__.return_value.read.return_value = (
            b'{"choices":[{"message":{"content":"The token is verified. [auth.py:1-2]"}}]}'
        )
        with patch.dict("os.environ", {"REPOLENS_API_KEY": "example-key"}):
            with patch("repolens.core.urllib.request.urlopen", return_value=response) as urlopen:
                answer = self.index._generate_answer("How is a token checked?", "[auth.py:1-2]\nverify_token(token)")
        self.assertIn("verified", answer)
        request = urlopen.call_args.args[0]
        self.assertTrue(request.get_header("Authorization").startswith("Bearer "))
        self.assertIn("verify_token", request.data.decode())


if __name__ == "__main__":
    unittest.main()
