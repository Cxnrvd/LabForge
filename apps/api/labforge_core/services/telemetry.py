"""What this API has done lately: request times, errors, how long builds take to start. In memory only."""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from dataclasses import dataclass

WINDOW_S = 900.0
_MAX = 4000
_ID = re.compile(r"/\d+(?=/|$)")


@dataclass
class Sample:
    at: float
    method: str
    path: str
    status: int
    ms: float


_lock = threading.Lock()
_samples: deque[Sample] = deque(maxlen=_MAX)
_started = time.time()
_beats: dict[str, float] = {}


def route_of(path: str) -> str:
    return _ID.sub("/{id}", path)


def record(method: str, path: str, status: int, ms: float) -> None:
    if path.endswith("/metrics"):
        return
    with _lock:
        _samples.append(Sample(time.time(), method, route_of(path), status, ms))


def heartbeat(name: str) -> None:
    with _lock:
        _beats[name] = time.time()


def heartbeats() -> dict[str, float]:
    with _lock:
        return dict(_beats)


def _recent(now: float | None = None) -> list[Sample]:
    cut = (now or time.time()) - WINDOW_S
    with _lock:
        return [s for s in _samples if s.at >= cut]


def _pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def summary() -> dict[str, float | int | None]:
    rows = _recent()
    ms = [s.ms for s in rows]
    builds = [s.ms for s in rows if s.method == "POST" and s.path.endswith("/labs/build") and s.status < 400]
    return {
        "window_s": int(WINDOW_S),
        "requests": len(rows),
        "latency_median_ms": round(_pct(ms, 0.5), 1) if ms else None,
        "latency_p95_ms": round(_pct(ms, 0.95), 1) if ms else None,
        "error_rate": round(sum(1 for s in rows if s.status >= 500) / len(rows), 4) if rows else None,
        "build_start_ms": round(_pct(builds, 0.5), 1) if builds else None,
        "uptime_s": int(time.time() - _started),
    }


def slowest(n: int = 15) -> list[dict[str, object]]:
    rows = sorted(_recent(), key=lambda s: s.ms, reverse=True)[:n]
    return [{"at": s.at, "method": s.method, "path": s.path, "status": s.status, "ms": round(s.ms, 1)} for s in rows]


def prometheus() -> str:
    rows = _recent()
    by: dict[tuple[str, str, int], list[float]] = {}
    for s in rows:
        by.setdefault((s.method, s.path, s.status), []).append(s.ms)
    out = [
        "# HELP labforge_requests Requests in the last 15 minutes.",
        "# TYPE labforge_requests gauge",
    ]
    for (m, p, st), v in sorted(by.items()):
        out.append(f'labforge_requests{{method="{m}",route="{p}",status="{st}"}} {len(v)}')
    out += [
        "# HELP labforge_request_duration_ms_p95 95th percentile request time in ms, last 15 minutes.",
        "# TYPE labforge_request_duration_ms_p95 gauge",
        f"labforge_request_duration_ms_p95 {_pct([s.ms for s in rows], 0.95) if rows else 0}",
        "# HELP labforge_uptime_seconds Seconds since the API started.",
        "# TYPE labforge_uptime_seconds gauge",
        f"labforge_uptime_seconds {int(time.time() - _started)}",
    ]
    return "\n".join(out) + "\n"


def reset() -> None:
    with _lock:
        _samples.clear()
        _beats.clear()


class TelemetryMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        t0 = time.perf_counter()
        status = 500

        async def tap(message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, tap)
        finally:
            record(scope["method"], scope["path"], status, (time.perf_counter() - t0) * 1000)
