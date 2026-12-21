"""HTTP front end (standard library only)."""
import gc
import json
import os
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .engine import Engine, Raw, err

MAX_BODY = 1024 * 1024 * 1024


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "exposure/1"
    engine = None
    wbufsize = 65536

    def log_message(self, fmt, *args):      # keep the container log quiet
        pass

    def _serve(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > MAX_BODY:
            status, obj = err(422, "validation_failed", "bad Content-Length")
            raw = b""
        else:
            raw = self.rfile.read(length) if length else b""
            parts = urlsplit(self.path)
            headers = {k.lower(): v for k, v in self.headers.items()}
            query = parse_qs(parts.query, keep_blank_values=True)
            try:
                status, obj = self.engine.handle(self.command, parts.path, query, headers, raw)
            except Exception:       # never leak a stack trace; keep serving
                import traceback
                traceback.print_exc()
                status, obj = err(500, "internal_error", "internal error")
        if isinstance(obj, Raw):
            payload, ctype = obj.body, obj.content_type
        else:
            payload = b"" if obj is None else json.dumps(obj, separators=(",", ":")).encode()
            ctype = "application/json"
        self.send_response(status)
        if status != 204:
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(payload)))
        else:
            self.send_header("Content-Length", "0")
        self.end_headers()
        if status != 204 and self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _serve


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 256
    allow_reuse_address = True

    def server_bind(self):
        super().server_bind()
        self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)


def tune_gc():
    """The state is millions of long-lived objects: a full collection pauses every request for
    about a second. Move what is loaded out of the collector and make full passes very rare
    (the code builds no reference cycles that matter)."""
    gc.collect()
    gc.freeze()
    gc.set_threshold(100000, 50, 100000)


def main():
    port = int(os.environ.get("PORT", "8080"))
    data_dir = os.environ.get("DATA_DIR", "/data")
    try:
        engine = Engine(data_dir, fsync=os.environ.get("FSYNC", "1") != "0")
    except OSError:
        data_dir = os.path.join(os.getcwd(), "data")
        engine = Engine(data_dir, fsync=os.environ.get("FSYNC", "1") != "0")
    Handler.engine = engine
    tune_gc()
    server = Server(("0.0.0.0", port), Handler)
    print("exposure listening on %d, data in %s" % (port, data_dir), file=sys.stderr, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
