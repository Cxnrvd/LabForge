"""Benign C2 stand-in for walkthrough labs.

Serves a single friendly string on every path and appends every request as one text line
to /var/log/c2.log, including /beacon GETs from a Sunburst-shape plugin or any other
victim role. The point is a log file students can grep without tailing /dev/stdout.
"""

from __future__ import annotations

from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG_PATH = "/var/log/c2.log"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        return  # stay quiet on stderr; we have our own log

    def _log(self) -> None:
        if self.path == "/healthz":
            return  # LabForge's own checks are not evidence
        line = (
            f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}"
            f" {self.address_string()} {self.command} {self.path}\n"
        )
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass

    def do_GET(self) -> None:  # noqa: N802
        self._log()
        body = b"thanks for beaconing, student\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        self._log()
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


def main() -> None:
    print(f"[benign-c2] listening on 0.0.0.0:80, logging to {LOG_PATH}")
    ThreadingHTTPServer(("0.0.0.0", 80), Handler).serve_forever()


if __name__ == "__main__":
    main()
