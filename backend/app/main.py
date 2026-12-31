"""FastAPI application entrypoint for ReplyFlow Instagram Comment-to-DM SaaS (MongoDB Atlas)."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.automations import router as automations_router
from app.api.dashboard import router as dashboard_router
from app.api.instagram import router as instagram_router
from app.core.config import get_settings
from app.core.database import close_db, init_db
from app.core.rate_limit import RateLimitMiddleware
from app.services.background_workers import polling_worker_loop, token_refresh_worker_loop
from app.webhooks.instagram import router as webhooks_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.validate_runtime_secrets()

    if settings.environment != "test":
        init_db()

    stop_event = asyncio.Event()
    tasks: list[asyncio.Task] = []

    if settings.enable_background_workers and settings.environment != "test":
        tasks.append(asyncio.create_task(polling_worker_loop(stop_event)))
        tasks.append(asyncio.create_task(token_refresh_worker_loop(stop_event)))
        logger.info("Background workers started (polling fallback + token refresh).")

    try:
        yield
    finally:
        stop_event.set()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if settings.environment != "test":
            close_db()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="ReplyFlow API — Instagram Comment-to-DM SaaS",
        version="2.0.0",
        description=(
            "Multi-user FastAPI + MongoDB Atlas backend for official Meta Instagram OAuth, "
            "Reels fetching, webhook & polling comment detection, and Private Replies API automation."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Authorization"],
    )
    app.add_middleware(RateLimitMiddleware)

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if settings.environment == "production":
            response.headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content={"detail": "An internal server error occurred."},
        )

    @app.get("/health", tags=["Health"])
    @app.get("/api/health", tags=["Health"])
    def health():
        return {"status": "ok", "service": "replyflow-api", "database": "mongodb"}

    app.include_router(auth_router)
    app.include_router(instagram_router)
    app.include_router(automations_router)
    app.include_router(dashboard_router)
    app.include_router(webhooks_router)

    return app


app = create_app()
