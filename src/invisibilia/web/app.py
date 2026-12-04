"""The web application."""

from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from .. import engine as removal_engine
from .. import registry, settings
from ..config import Config, load_config, prepare_data_dir
from ..crypto import init_cipher, load_master_key
from ..db import make_engine, make_session_factory, session_scope
from ..models import Broker
from . import admin, views
from .common import HERE, Redirect, csrf_protect, redirect, templates

log = logging.getLogger("invisibilia")

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; "
        "font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class Scheduler(threading.Thread):
    """Runs the removal engine in the background."""

    def __init__(self, factory: sessionmaker[Session], seconds: int):
        super().__init__(name="invisibilia-scheduler", daemon=True)
        self.factory = factory
        self.seconds = seconds
        self._stop = threading.Event()

    def run(self) -> None:
        while not self._stop.wait(self.seconds):
            try:
                with session_scope(self.factory) as session:
                    removal_engine.tick(session)
            except Exception:  # keep the loop alive whatever happens
                log.exception("Scheduler tick failed")

    def stop(self) -> None:
        self._stop.set()


def ensure_registry(session: Session) -> None:
    """Load the bundled broker list on first run, and when a newer one ships."""
    bundled = registry.load_bundled()
    stamp = f"{bundled['source']['edition']}/{bundled['source']['retrieved']}"
    state = settings.get(session, "registry")
    have = session.scalar(select(func.count(Broker.id)).where(Broker.source == registry.CA_SOURCE))
    if not have or (state.get("bundled") != stamp and not state.get("user_imported")):
        registry.sync_brokers(session, bundled)
        settings.put(session, "registry", {**bundled["source"], "bundled": stamp})


def create_app(config: Config | None = None) -> FastAPI:
    config = config or load_config()
    prepare_data_dir(config)
    cipher = init_cipher(load_master_key(config.key_path, config.secret_key))
    factory = make_session_factory(make_engine(config.db_path))
    with session_scope(factory) as session:
        ensure_registry(session)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        scheduler = None
        if config.scheduler_enabled:
            scheduler = Scheduler(factory, config.tick_seconds)
            scheduler.start()
        yield
        if scheduler:
            scheduler.stop()

    app = FastAPI(
        title="Invisibilia",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        dependencies=[Depends(csrf_protect)],
    )
    app.state.session_factory = factory
    app.state.config = config
    app.state.login_failures = {}

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            if name == "Cache-Control" and request.url.path.startswith("/static/"):
                continue
            response.headers.setdefault(name, value)
        return response

    app.add_middleware(
        SessionMiddleware,
        secret_key=cipher.session_secret(),
        session_cookie="invisibilia",
        same_site="lax",
        https_only=config.secure_cookies,
        max_age=14 * 24 * 3600,
    )
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")

    @app.exception_handler(Redirect)
    async def _redirect(request: Request, exc: Redirect):
        return redirect(exc.url)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        titles = {403: "That didn’t go through", 404: "Not found"}
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "title": titles.get(exc.status_code, "Something went wrong"),
                "detail": "There is no page at this address."
                if exc.detail == "Not Found"
                else exc.detail,
            },
            status_code=exc.status_code,
        )

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> PlainTextResponse:
        return PlainTextResponse("ok")

    app.include_router(admin.public)
    app.include_router(admin.router)
    app.include_router(views.router)
    return app
