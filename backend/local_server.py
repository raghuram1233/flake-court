"""Run Flake Court on your own machine, with the same API as the AWS version.

    python backend/local_server.py            # AI fix via Bedrock (needs AWS credentials)
    python backend/local_server.py --offline  # no AWS: built-in demo fix, clearly labelled "not AI"
    python backend/local_server.py --ollama   # no AWS: AI fix with a local open-source model (Ollama)

Serves the built website from frontend/dist if it exists: open http://localhost:8000
"""

import argparse
import json
import mimetypes
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from flakecourt import runner, service
from flakecourt.store import MemoryStore

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
store = MemoryStore()
pool = ThreadPoolExecutor(max_workers=max(4, (os.cpu_count() or 4)))


def launch(run_id: str, conds: list[dict]):
    def go():
        futures = [pool.submit(service.execute_one, store, run_id, i, c) for i, c in enumerate(conds)]
        for f in futures:
            f.result()
        service.finish(store, run_id)

    threading.Thread(target=go, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("access-control-allow-origin", "*")
        self.send_header("access-control-allow-headers", "content-type")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/projects":
            return self._send(200, runner.list_projects())
        if m := re.fullmatch(r"/runs/(\w+)", path):
            run = service.get_run(store, m[1])
            return self._send(200, run) if run else self._send(404, {"error": "not found"})
        file = (DIST / path.lstrip("/")).resolve()
        if not file.is_file() or DIST.resolve() not in file.parents:
            file = DIST / "index.html"
        if not file.is_file():
            return self._send(404, {"error": "build the site first: cd frontend && npm run build"})
        self._send(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("content-length") or 0)) or b"{}")
            if path == "/runs":
                meta = service.start_run(store, launch, body.get("project", ""), body.get("target", "tests"),
                                         n=body.get("n", 100))
                return self._send(201, {"run_id": meta["run_id"]})
            if m := re.fullmatch(r"/runs/(\w+)/fix", path):
                meta = store.get_meta(m[1])
                if not meta:
                    return self._send(404, {"error": "not found"})
                if meta.get("fix_status") == "working":
                    return self._send(409, {"error": "already fixing"})
                store.update_run(m[1], fix_status="working", fix_error=None)
                threading.Thread(target=service.do_fix, args=(store, launch, m[1]), daemon=True).start()
                return self._send(202, {"fix_status": "working"})
        except (ValueError, json.JSONDecodeError) as e:
            return self._send(400, {"error": str(e)})
        self._send(404, {"error": "no such route"})


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--offline", action="store_true", help="use the built-in demo fix instead of Bedrock")
    ap.add_argument("--ollama", nargs="?", const="qwen2.5-coder:7b", metavar="MODEL",
                    help="AI fix with a local open-source model through Ollama (default qwen2.5-coder:7b)")
    args = ap.parse_args()
    mode = "Bedrock fix"
    if args.offline:
        os.environ["FLAKE_OFFLINE_FIX"] = "1"
        mode = "offline fix mode"
    elif args.ollama:
        os.environ["FLAKE_AI"] = "ollama"
        os.environ["OLLAMA_MODEL"] = args.ollama
        mode = f"AI fix: Ollama {args.ollama}"
    print(f"Flake Court running at http://localhost:{args.port}  ({mode})")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
