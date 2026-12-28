"""Loopback-only editor with automatic validation and a fixed output directory."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import json
import secrets
from . import eventlog
from .http_request import read_body, discard_body
from .corrections import digest

from .connection_editor import render_editor
from .corrections import validate_and_export


def make_server(context, ledger, geometry, out, port=8765):
    out = Path(out)
    if out.exists():
        raise ValueError("Output directory already exists")
    token = secrets.token_urlsafe(32)
    page = render_editor(context, ledger, geometry, {"token": token}).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass  # Do not log drawing data or session tokens.

        def reply(self, status, data, content_type="application/json"):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def trusted_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",
                                                f"localhost:{self.server.server_port}")

        def do_GET(self):
            if not self.trusted_host():
                return self.reply(403, {"error":"Invalid host"})
            if self.path != "/":
                return self.reply(404, {"error":"Not found"})
            self.reply(200, page, "text/html; charset=utf-8")

        def do_POST(self):
            if (not self.trusted_host() or not secrets.compare_digest(
                    self.headers.get("X-Review-Token", ""), token)):
                discard_body(self, 1024*1024)
                return self.reply(403, {"error":"Invalid local review session"})
            if self.path not in ("/validate", "/apply"):
                discard_body(self, 1024*1024)
                return self.reply(404, {"error":"Not found"})
            try:
                body = read_body(self, 1024*1024)
                if self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected JSON")
                proposal = json.loads(body)
                if not isinstance(proposal, dict) or not proposal.get("actions"):
                    raise ValueError("At least one review action is required")
                result = validate_and_export(context, proposal, out if self.path == "/apply" else None)
                if self.path=="/apply":
                    eventlog.audit("corrections_applied",action="apply-corrections",base_sha256=digest(context),output_written=True)
                eventlog.emit("single_drawing_review_completed",action="apply-corrections" if self.path=="/apply" else "validate-corrections")
                self.reply(200, {"result":result, "saved":self.path == "/apply"})
            except Exception as exc:
                eventlog.emit("single_drawing_review_failed","ERROR",error_type=type(exc).__name__)
                self.reply(400, {"error":str(exc)})

    return HTTPServer(("127.0.0.1", port), Handler)


def serve_editor(context, ledger, geometry, out, port=8765):
    with make_server(context, ledger, geometry, out, port) as server:
        print(f"Open http://127.0.0.1:{server.server_port}/ in a browser. Press Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
