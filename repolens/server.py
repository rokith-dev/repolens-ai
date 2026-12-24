"""Local HTTP interface for the RepoLens repository intelligence service."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .core import RepositoryIndex

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>RepoLens AI</title>
  <style>
    body { font: 16px system-ui, sans-serif; max-width: 860px; margin: 3rem auto; padding: 0 1rem; color: #172033; }
    h1 { margin-bottom: .25rem; } .muted { color: #5d687b; }
    form { display: flex; gap: .5rem; margin: 1.5rem 0; }
    input { flex: 1; padding: .8rem; border: 1px solid #aeb8c7; border-radius: 6px; }
    button { padding: .7rem 1rem; border: 0; border-radius: 6px; color: white; background: #3157c8; cursor: pointer; }
    pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 1rem; background: #f2f5fa; border-radius: 6px; }
    li { margin: .4rem 0; }
  </style>
</head>
<body>
  <h1>RepoLens AI</h1>
  <p class="muted">Ask questions about the indexed repository, or search for code.</p>
  <button id="index">Index repository</button> <span id="status" class="muted"></span>
  <form id="question"><input id="query" placeholder="How is authentication handled?" required>
    <button>Ask</button><button type="button" id="search">Search</button></form>
  <h2>Answer</h2><pre id="answer">Index the repository, then ask a question.</pre>
  <h2>Sources</h2><ul id="sources"></ul>
  <script>
    const status = document.querySelector('#status');
    const answer = document.querySelector('#answer');
    const sources = document.querySelector('#sources');
    async function request(path, body) {
      const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Request failed');
      return result;
    }
    document.querySelector('#index').onclick = async () => {
      status.textContent = 'Indexing…';
      try { const result = await request('/api/index', {}); status.textContent = `Indexed ${result.chunks} code chunks.`; }
      catch (error) { status.textContent = error.message; }
    };
    async function submit(path) {
      answer.textContent = 'Working…'; sources.replaceChildren();
      try {
        const result = await request(path, {query: document.querySelector('#query').value});
        answer.textContent = result.answer || '';
        for (const source of result.sources || []) {
          const item = document.createElement('li');
          item.textContent = `${source.path}:${source.start_line}-${source.end_line}`;
          sources.append(item);
        }
        if (result.results) {
          for (const source of result.results) {
            const item = document.createElement('li');
            item.textContent = `${source.path}:${source.start_line}-${source.end_line} (score ${source.score})`;
            sources.append(item);
          }
        }
      } catch (error) { answer.textContent = error.message; }
    }
    document.querySelector('#question').onsubmit = event => { event.preventDefault(); submit('/api/ask'); };
    document.querySelector('#search').onclick = () => submit('/api/search');
  </script>
</body>
</html>"""


def create_handler(index: RepositoryIndex) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if urlparse(self.path).path != "/":
                self.send_error(404)
                return
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            route = urlparse(self.path).path
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length < 0 or length > 16_384:
                    self._json({"error": "Request body must be 16 KB or smaller."}, 413)
                    return
                payload = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(payload, dict):
                    raise ValueError("JSON request body must be an object.")
                if route == "/api/index":
                    result = {"chunks": index.index()}
                elif route in {"/api/search", "/api/ask"}:
                    query = payload.get("query")
                    if not isinstance(query, str) or not query.strip():
                        raise ValueError("A non-empty query is required.")
                    if route == "/api/search":
                        result = {
                            "results": [
                                {**chunk.__dict__, "citation": chunk.citation}
                                for chunk in index.search(query)
                            ]
                        }
                    else:
                        result = index.answer(query)
                else:
                    self._json({"error": "Not found."}, 404)
                    return
                self._json(result)
            except (ValueError, json.JSONDecodeError) as error:
                self._json({"error": str(error)}, 400)
            except Exception:
                self._json({"error": "The request could not be completed."}, 500)

        def _json(self, data: object, status: int = 200) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve(index: RepositoryIndex, host: str = "127.0.0.1", port: int = 8000) -> None:
    server = ThreadingHTTPServer((host, port), create_handler(index))
    print(f"RepoLens is available at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
