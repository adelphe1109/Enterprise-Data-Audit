from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse
from app.api.datasets import router as datasets_router
from app.api.data_sources import router as data_sources_router
from app.api.profiles import router as profiles_route
from app.api.rules import router as rules_router
from app.api.audits import router as audits_router
from app.api.dashboard import router as dashboard_router
from app.core.exceptions import AuditError

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.health import router as health_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.infrastructure.db.session import engine

settings = get_settings()
configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # --- démarrage ---
    Path(settings.storage_root).mkdir(parents=True, exist_ok=True)
    if settings.environment == "production" and not settings.fernet_key:
        raise RuntimeError("FERNET_KEY est obligatoire en production.")
    yield
    # --- arrêt ---
    engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(datasets_router)
app.include_router(data_sources_router)
app.include_router(profiles_route)
app.include_router(rules_router)
app.include_router(audits_router)
app.include_router(dashboard_router)

@app.get("/", tags=["root"])
def root() -> dict[str, str]:
    return {"service": settings.app_name, "docs": "/docs"}

@app.exception_handler(AuditError)
async def audit_error_handler(request: Request, exc: AuditError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})