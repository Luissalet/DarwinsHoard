"""FastAPI application factory: request guard, API routers, static UI (guard, error envelope, PWA and SPA come from
Hoard Link)."""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError

from . import APP_ID, SERVICE, __version__
from .api import ROUTERS
from .config import Config
from .errors import DarwinError
from . import family_materials, family_proposals
from .hoard_link import fam_known, fam_open, fam_proposals, fam_related, family
from .hoard_link.agentkit import format_issues, issues_of
from .hoard_link.guard import install_guard
from .hoard_link.related_element import RELATED_JS
from .hoard_link.service import health_router, install_error_handlers, install_pwa, install_spa
from .services import Services

STATIC_DIR = Path(__file__).resolve().parent / "static"
#: the memory scope of every discovery: the related panel never asks in another one
RELATED_SCOPE = {"sphere": "personal"}
RELATED_TIMEOUT = 4.0
_DISCOVERY_URI = re.compile(r"hoard://darwin/source/([1-9][0-9]{0,17})")


def _related_discovery(request: Request, uri: str, limit: str):
    if not uri:
        return fam_related.related(scope=RELATED_SCOPE)
    match = _DISCOVERY_URI.fullmatch(uri)
    source = request.app.state.services.store.source(int(match[1])) if match else None
    if not source or (source.get("meta") or {}).get("private") or (source.get("meta") or {}).get("archived"):
        return fam_related.declined()
    title = source["title"] or source["repo"]
    if len(fam_related.query_for(title)["terms"]) < 2:
        return fam_related.related(scope=RELATED_SCOPE)
    return fam_related.related(uri=uri, title=title, scope=RELATED_SCOPE, exclude_app=APP_ID,
                               timeout_s=RELATED_TIMEOUT, limit=limit)


def _known_scope(request: Request):
    """Every discovery lives in the personal sphere, whatever the page sends."""
    return RELATED_SCOPE


def create_app(config: Config | None = None, services: Services | None = None, background: bool = True) -> FastAPI:
    config = config or (services.config if services else Config.from_env())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        svc = services or Services(config)
        app.state.services = svc
        svc.start(background=background)
        logging.getLogger("darwin").info("Darwin's Hoard %s - data in %s", __version__, config.data_dir)
        try:
            yield
        finally:
            svc.stop()

    app = FastAPI(title="Darwin's Hoard", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.config = config
    app.state.proposals = family_proposals.build(config.data_dir, lambda: app.state.services)
    family.configure(APP_ID, str(config.data_dir), token_file=str(config.token_path))
    install_guard(app, port_getter=lambda: config.port, allowed_env="DARWIN_ALLOWED_HOSTS", allowed_hosts=config.allowed_hosts)
    install_error_handlers(app)

    @app.exception_handler(DarwinError)
    async def darwin_error(_: Request, exc: DarwinError):
        return JSONResponse(exc.to_dict(), status_code=exc.status)

    @app.exception_handler(ValidationError)
    async def model_error(_: Request, exc: ValidationError):
        return JSONResponse({"error": format_issues(exc), "code": "invalid_arguments", "issues": issues_of(exc)}, status_code=400)

    @app.exception_handler(ValueError)
    async def value_error(_: Request, exc: ValueError):
        return JSONResponse({"error": str(exc), "code": "invalid"}, status_code=400)

    app.include_router(health_router(SERVICE, __version__, extra=lambda: _health(app)))
    for router in ROUTERS:
        app.include_router(router)
    install_pwa(app, name="Darwin's Hoard", short_name="Darwin", theme="#151a16", background="#151a16", cache="darwins-hoard-assets",
                lang="es", static_dir=STATIC_DIR, version=__version__)
    # Related across the family (the discovery detail): every discovery lives in the personal sphere (the memory
    # importer's rule), so the scope is fixed here whatever the page sends; Darwin itself is left out.
    @app.get(fam_related.RELATED_PATH, include_in_schema=False)
    def related_discovery(request: Request, uri: str = "", limit: str = "6"):
        return JSONResponse(_related_discovery(request, uri, limit), headers={"Cache-Control": "no-store"})

    @app.get(fam_related.RELATED_PATH + fam_related.OPEN_SUFFIX, include_in_schema=False)
    def related_open(uri: str = "", locator: str = ""):
        return fam_related.open_target(uri, locator or None, timeout_s=RELATED_TIMEOUT)

    @app.get(fam_related.SCRIPT_PATH, include_in_schema=False)
    def related_script():
        return Response(RELATED_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    # Family links: hoard://app/type/id written in a discovery (summary, captures, proposals) open the exact place in its app.
    fam_open.install_fastapi(app)
    fam_known.install_fastapi(app, scope=_known_scope)
    family_materials.install(app, lambda: app.state.services)
    fam_proposals.install_fastapi(app, app.state.proposals)
    install_spa(app, STATIC_DIR)
    return app


def _health(app: FastAPI) -> dict:
    svc = getattr(app.state, "services", None)
    return svc.health() if svc else {}
