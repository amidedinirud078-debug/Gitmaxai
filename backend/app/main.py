import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .database import engine
from .api.routes import api_router
from .services.telemetry import client_ip, configure_logging, new_request_id, rate_limiter

configure_logging()
logger = logging.getLogger("opbrain")

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema changes are applied explicitly with Alembic, never at API startup.
    logger.info("OPBRAIN API starting env=%s", settings.app_env)
    yield
    await engine.dispose()
    logger.info("OPBRAIN API stopped")


app = FastAPI(title="OPBRAIN AI API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key", "Idempotency-Key", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After"],
)


@app.middleware("http")
async def security_and_request_id_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or new_request_id()
    # CSRF: reject browser mutations from origins outside the allowlist.
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and origin and origin.rstrip("/") not in settings.cors_origin_list:
        return JSONResponse({"detail": "Untrusted browser origin"}, status_code=403,
                            headers={"X-Request-ID": request_id})
    path = request.url.path
    if path.startswith("/api/v1") and path not in {"/api/v1/health", "/api/v1/system/health", "/api/v1/github/webhooks"}:
        try:
            rate_limiter.check(f"api:{client_ip(request)}", max(settings.rate_limit_per_minute * 10, 600))
        except Exception as exc:  # HTTPException from rate limiter
            detail = getattr(exc, "detail", "Rate limit exceeded")
            headers = getattr(exc, "headers", None) or {}
            headers["X-Request-ID"] = request_id
            return JSONResponse({"detail": detail}, status_code=429, headers=headers)
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/api/"):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response


app.include_router(api_router, prefix="/api/v1")


@app.get("/")
async def root():
    return {"name": "OPBRAIN AI", "api": "/api/v1", "health": "/api/v1/health", "docs": "/docs"}
