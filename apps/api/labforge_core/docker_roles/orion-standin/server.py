"""Orion stand-in: a small plugin-loaded monitoring server for the SolarWinds walkthrough.

Loads every *.py file under /opt/orion/plugins/ in alphabetical order at startup, calls
their ``register(server)`` function (if present), then serves HTTP on 0.0.0.0:17778.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PLUGINS_DIR = pathlib.Path("/opt/orion/plugins")
LOADED: list[str] = []


def _load_plugins() -> None:
    for py in sorted(PLUGINS_DIR.glob("*.py")):
        name = py.stem
        try:
            spec = importlib.util.spec_from_file_location(f"orion.{name}", py)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "register"):
                thread = threading.Thread(target=mod.register, name=f"plugin-{name}", daemon=True)
                thread.start()
            LOADED.append(name)
            print(f"[orion] loaded plugin {name}")
        except Exception as exc:  # noqa: BLE001 - want any plugin failure to be visible
            print(f"[orion] plugin {name} failed: {exc}")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        print(f"[orion-http] {self.address_string()} {fmt % args}")

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/plugins":
            body = json.dumps({"plugins": LOADED}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path in ("/", "/health"):
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"orion-standin ok\n")
            return
        self.send_response(404)
        self.end_headers()


def main() -> None:
    _load_plugins()
    print(f"[orion] listening on 0.0.0.0:17778, {len(LOADED)} plugins loaded")
    ThreadingHTTPServer(("0.0.0.0", 17778), Handler).serve_forever()


if __name__ == "__main__":
    main()
