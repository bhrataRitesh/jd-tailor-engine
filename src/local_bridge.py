"""
Zero-Dependency Local HTTP Tailor Bridge Server (127.0.0.1:8765).
Pairs with the Chrome Bookmarklet (`extension/bookmarklet.js`) so while browsing
any job site manually, 1 click extracts JD -> compiles 1-page PDF in <400ms ->
copies PDF path to macOS clipboard -> shows a clean No-Slop UI toast with 0 LLM tokens.
"""

import json
import subprocess
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict

from .ledger_db import LedgerDB
from .question_solver import DeterministicQuestionSolver
from .tailor import REPO_ROOT, tailor_resume_for_jd

OUTPUT_ROOT = (REPO_ROOT / "output").resolve()


def _copy_to_clipboard_mac(text: str) -> bool:
    try:
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
        return True
    except Exception:
        return False


class TailorBridgeHandler(BaseHTTPRequestHandler):
    db: LedgerDB = None  # injected at server boot
    solver: DeterministicQuestionSolver = None

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self._send_json(200, {"ok": True})

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            self._send_json(200, {"status": "ok", "stats": self.db.get_summary_stats()})
            return

        if parsed.path == "/reveal":
            qs = urllib.parse.parse_qs(parsed.query)
            raw_path = qs.get("path", [""])[0]
            if not raw_path:
                self._send_json(400, {"error": "Missing path parameter"})
                return
            candidate = Path(raw_path).resolve()
            # Security boundary: only reveal PDFs inside repo output directory
            if OUTPUT_ROOT not in candidate.parents or not candidate.exists():
                self._send_json(403, {"error": "Access denied outside repo output directory"})
                return
            subprocess.Popen(["open", "-R", str(candidate)])
            self._send_json(200, {"revealed": str(candidate)})
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            self._send_json(400, {"error": "Invalid JSON body"})
            return

        try:
            if self.path == "/tailor":
                jd_text = body.get("jd", "")
                if not jd_text.strip():
                    self._send_json(400, {"error": "Empty job description text"})
                    return
                track = body.get("track", "auto")
                company = body.get("company", "")
                role = body.get("role") or None
                copy_clip = bool(body.get("copy_clipboard", True))

                result = tailor_resume_for_jd(jd_text=jd_text, track=track, role=role, company=company)
                if copy_clip:
                    result["clipboard_copied"] = _copy_to_clipboard_mac(result["pdf_path"])
                self._send_json(200, result)
                return

            if self.path == "/solve-question":
                q = body.get("question", "")
                ftype = body.get("field_type", "text")
                options = body.get("options")
                ans, source = self.solver.solve(q, ftype, options)
                self._send_json(200, {"answer": ans, "source": source})
                return

            self._send_json(404, {"error": "Not found"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def log_message(self, format: str, *args: Any) -> None:
        # Concise request logs
        print(f"[Bridge] {self.address_string()} - {format % args}")


def run_bridge_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    db = LedgerDB()
    TailorBridgeHandler.db = db
    TailorBridgeHandler.solver = DeterministicQuestionSolver(db=db)
    server = ThreadingHTTPServer((host, port), TailorBridgeHandler)
    print(f"[*] Zero-Token Tailor Bridge running at http://{host}:{port}")
    print("[*] Endpoints: POST /tailor, POST /solve-question, GET /health, GET /reveal?path=...")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Shutting down bridge server.")
        server.server_close()
