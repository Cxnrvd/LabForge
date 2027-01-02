"""LabForge FastAPI application."""

from __future__ import annotations

import logging
import os
import sys
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from labforge_core.api.audit_middleware import AuditMiddleware
from labforge_core.api.browser_guard import BrowserGuardMiddleware
from labforge_core.api.routers import (
    audit as audit_router,
)
from labforge_core.api.routers import (
    certs,
    cleanup,
    coverage,
    cves,
    doctor,
    generate,
    health_checks,
    host,
    hub,
    images,
    importer,
    labs,
    packs,
    roles,
    scenarios,
    selftest,
    summary,
    system,
    tabletop,
    templates,
    topologies,
    vendors,
    vmnet,
    walkthroughs,
    workshops,
)
from labforge_core.api.routers import lab_insights as lab_insights_router
from labforge_core.api.routers import settings as settings_router
from labforge_core.logging_setup import configure_logging
from labforge_core.models import create_db_and_tables, get_session
from labforge_core.provisioners.role_registry import load_plugins as _load_role_plugins
from labforge_core.services import app_settings, events, role_files, vmware_list
from labforge_core.services import health_checks as health_checks_service
from labforge_core.services import lab_insights as lab_insights_service
from labforge_core.services.build_runner import reattach_daemons, reconcile_orphan_builds
from labforge_core.services.telemetry import TelemetryMiddleware
from labforge_core.settings import get_settings

configure_logging()
_LOGGER = logging.getLogger("labforge.api")

# Eagerly load any role-installer plugins so the generator sees them on
# the first request, not the second.
_load_role_plugins()
role_files.register_all()


_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}  # 0.0.0.0 is handled separately


def _detected_bind_host() -> str:
    """Inspect argv for the uvicorn ``--host`` flag.

    Uvicorn binds before our lifespan runs, so this is the only signal
    we have. Returns the default (``127.0.0.1``) when no flag is set.
    """
    args = sys.argv
    for i, arg in enumerate(args):
        if arg == "--host" and i + 1 < len(args):
            return args[i + 1].strip()
        if arg.startswith("--host="):
            return arg.split("=", 1)[1].strip()
    return "127.0.0.1"


def _is_safe_dev_bind(host: str) -> bool:
    """Loopback addresses are safe to expose with auth disabled.

    ``0.0.0.0`` listens on every interface — that is explicitly unsafe
    when LABFORGE_AGENT_TOKEN is unset, so we treat it as non-loopback.
    """
    return host in {"127.0.0.1", "localhost", "::1"}


def _enforce_auth_or_loopback() -> None:
    """Refuse to bind on non-loopback interfaces without an agent token.

    Without LABFORGE_AGENT_TOKEN every write endpoint is open. Reachable
    from the network that is an unauthenticated remote-code-execution
    surface (POST /labs/build runs arbitrary topologies through
    `vagrant up`), so we fail closed rather than just warning.
    """
    settings = get_settings()
    if settings.agent_token:
        return
    host = _detected_bind_host()
    if _is_safe_dev_bind(host):
        _LOGGER.critical(
            "auth_disabled",
            extra={
                "msg_detail": (
                    f"LABFORGE_AGENT_TOKEN is unset and the API is bound to {host} — "
                    "write endpoints are open. Set this env var before exposing the "
                    "API to anything beyond loopback."
                )
            },
        )
        return
    msg = (
        f"Refusing to start: bound to {host!r} but LABFORGE_AGENT_TOKEN is "
        "unset. Either set the token or bind to 127.0.0.1."
    )
    _LOGGER.critical("auth_required_for_non_loopback", extra={"msg_detail": msg})
    raise SystemExit(msg)


_enforce_auth_or_loopback()


def _warm_images() -> None:
    with suppress(Exception):
        from labforge_core.services import images

        images.list_images()


@asynccontextmanager
async def _lifespan(_: FastAPI) -> AsyncIterator[None]:
    # FastAPI runs every sync route in AnyIO's default threadpool, which starts at 40
    # workers. On a loaded Docker Desktop host each `docker compose ps / down / rm`
    # subprocess takes several seconds, and delete_lab holds a worker for up to three
    # minutes inside teardown. One operator with half a dozen labs plus the Launch
    # dialog's background polling drains those 40 slots in under an hour; new requests
    # then queue indefinitely and the API looks dead from the outside even though the
    # process is alive. Lift the ceiling to 200 so a Docker stall can't starve the
    # request loop.
    with suppress(Exception):
        from anyio import to_thread as _to_thread

        _to_thread.current_default_thread_limiter().total_tokens = 200
    create_db_and_tables()
    # Reconcile any builds whose host process died between API restarts.
    # Without this, a lab can sit in `building` forever after a crash.
    try:
        session_gen = get_session()
        session = next(session_gen)
        try:
            reconcile_orphan_builds(session)
            reattach_daemons(session)
        finally:
            with suppress(StopIteration):
                next(session_gen)
    except Exception as exc:
        _LOGGER.warning("reconcile_failed", extra={"error": str(exc)})
    health_checks_service.reconcile()
    stop = threading.Event()
    health = threading.Thread(
        target=health_checks_service.scheduler_loop, args=(stop,), name="health-scheduler", daemon=True
    )
    health.start()
    # Warm the image catalog so the first visit to the Images page or the Launch dialog is fast.
    threading.Thread(target=_warm_images, name="warm-images", daemon=True).start()
    # Take the machines of deleted labs out of VMware's list while its window is closed.
    threading.Thread(target=vmware_list.clean_at_start, name="vmware-list", daemon=True).start()
    # Turn lab status changes into events (bell, webhooks) and delete old stopped labs when asked to.
    watcher = events.start_watcher(stop)
    idle = threading.Thread(
        target=lab_insights_service.idle_loop,
        args=(stop, lab_insights_router.pause_idle_lab),
        name="idle-pause",
        daemon=True,
    )
    idle.start()
    yield
    # These read the database. One that is still at it when Python ends can crash the whole process.
    stop.set()
    for thread in (health, watcher, idle):
        thread.join(timeout=3)


app = FastAPI(
    title="LabForge API",
    version="0.1.0",
    description="Backend for the LabForge virtual-lab builder.",
    lifespan=_lifespan,
)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    # Explicit allowlist instead of "*" — every browser-driven verb the
    # web app actually issues. Add new verbs here when new endpoints
    # require them; "*" interacts badly with allow_credentials=True
    # under spec, and surfaces accidentally-exposed methods.
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin"],
)


@app.middleware("http")
async def _remember_port(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Lab heartbeat daemons call back to this API: note the port it is really served on."""
    server = request.scope.get("server")
    if server and server[1]:
        os.environ.setdefault("LABFORGE_API_PORT", str(server[1]))
    return await call_next(request)


# Paths reachable without a token even when one is configured: the meta /
# health endpoints and the OpenAPI docs. Everything else under /api/v1 is
# guarded here, app-wide, so a new route cannot be left open by forgetting
# a per-route dependency (B3). WebSocket handshakes are not http requests
# and run their own require_agent_token_ws check in the endpoint.
_PUBLIC_PATHS = frozenset({
    "/", "/health", "/api/v1/health",
    "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc",
})


@app.middleware("http")
async def _require_token(request: Request, call_next):  # type: ignore[no-untyped-def]
    from labforge_core.api.security import authorize_token

    path = request.url.path
    if (
        request.method != "OPTIONS"
        and path.startswith(API_PREFIX)
        and path not in _PUBLIC_PATHS
    ):
        try:
            authorize_token(request.method, path, request.headers.get("authorization"))
        except HTTPException as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content=exc.detail if isinstance(exc.detail, dict) else {"detail": exc.detail},
                headers=exc.headers or None,
            )
    return await call_next(request)


app.add_middleware(AuditMiddleware)
app.add_middleware(TelemetryMiddleware)


# Added last so it runs first, before CORS and routing.
app.add_middleware(
    BrowserGuardMiddleware,
    allowed_hosts=settings.allowed_hosts,
    allowed_origins=settings.cors_origins,
)


@app.exception_handler(RequestValidationError)
async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    parts: list[str] = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err.get("loc", ()) if p != "body" and not isinstance(p, int))
        msg = str(err.get("msg", "Invalid value")).removeprefix("Value error, ")
        parts.append(f"{field}: {msg}" if field else msg)
    return JSONResponse(
        status_code=422,
        content={"detail": "; ".join(parts) or "Invalid request", "code": "validation_error"},
    )


@app.get("/", tags=["meta"])
def root() -> dict[str, str]:
    return {"service": "labforge-api", "version": "0.1.0"}


def _health_payload() -> dict[str, object]:
    return {
        "status": "ok",
        "version": "0.1.0",
        "auth_required": bool(settings.agent_token),
        "nvd_key_set": bool(app_settings.nvd_api_key()),
    }


@app.get("/health", tags=["meta"])
def health() -> dict[str, object]:
    return _health_payload()


API_PREFIX = "/api/v1"


@app.get(f"{API_PREFIX}/health", tags=["meta"])
def health_v1() -> dict[str, object]:
    """Same as /health, but reachable through the Next.js /api/v1 proxy."""
    return _health_payload()



app.include_router(topologies.router, prefix=API_PREFIX)
app.include_router(templates.router, prefix=API_PREFIX)
app.include_router(vendors.router, prefix=API_PREFIX)
app.include_router(roles.router, prefix=API_PREFIX)
app.include_router(importer.router, prefix=API_PREFIX)
app.include_router(certs.router, prefix=API_PREFIX)
app.include_router(generate.router, prefix=API_PREFIX)
app.include_router(cves.router, prefix=API_PREFIX)
app.include_router(packs.router, prefix=API_PREFIX)
app.include_router(scenarios.router, prefix=API_PREFIX)
app.include_router(labs.router, prefix=API_PREFIX)
app.include_router(lab_insights_router.router, prefix=API_PREFIX)
app.include_router(host.router, prefix=API_PREFIX)
app.include_router(images.router, prefix=API_PREFIX)
app.include_router(audit_router.router, prefix=API_PREFIX)
app.include_router(coverage.router, prefix=API_PREFIX)
app.include_router(cleanup.router, prefix=API_PREFIX)
app.include_router(selftest.router, prefix=API_PREFIX)
app.include_router(workshops.router, prefix=API_PREFIX)
app.include_router(tabletop.router, prefix=API_PREFIX)
app.include_router(health_checks.router, prefix=API_PREFIX)
app.include_router(doctor.router, prefix=API_PREFIX)
app.include_router(settings_router.router, prefix=API_PREFIX)
app.include_router(summary.router, prefix=API_PREFIX)
for _hub_router in (
    hub.sources_router, hub.tokens_router, hub.events_router, hub.limits_router, hub.storage_router, hub.providers_router,
):
    app.include_router(_hub_router, prefix=API_PREFIX)
app.include_router(system.router, prefix=API_PREFIX)
app.include_router(vmnet.router, prefix=API_PREFIX)
app.include_router(walkthroughs.router, prefix=API_PREFIX)
