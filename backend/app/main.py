from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import engine
from .api.routes import api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schema changes are applied explicitly with Alembic, never at API startup.
    yield
    await engine.dispose()


app = FastAPI(title="OPBRAIN AI API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(api_router, prefix="/api/v1")


@app.get("/")
async def root():
    return {"name": "OPBRAIN AI", "api": "/api/v1", "docs": "/docs"}
