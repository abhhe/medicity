from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api import (
    assistant,
    auth,
    batches,
    dashboard,
    facilities,
    inventory,
    medicines,
    predictions,
    procurement,
    redistribution,
    reports,
    simulation,
    transfers,
)
from app.core.config import get_settings
from app.core.security import limiter
from app.database.base import Base
from app.database.session import SessionLocal, engine, get_db
from app.models import Prediction
from app.services.intelligence_service import run_predictions
from app.utils.seed import seed_database

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure tables exist in local dev if alembic wasn't run manually, then seed if empty
    try:
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()
        try:
            seed_database(db, force_reset=False)
            if db.query(Prediction).count() == 0:
                run_predictions(db)
        finally:
            db.close()
    except Exception:
        pass
    yield


app = FastAPI(
    title=settings.APP_NAME,
    description="Predictive Healthcare Medicine Supply Intelligence Network",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
if settings.ENVIRONMENT == "production":
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)

# Register API routers
for router_module in [
    auth,
    dashboard,
    facilities,
    medicines,
    inventory,
    batches,
    predictions,
    redistribution,
    transfers,
    procurement,
    simulation,
    assistant,
    reports,
]:
    app.include_router(router_module.router)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {"status": "healthy", "database": "connected", "app": settings.APP_NAME}
    except Exception as exc:
        return JSONResponse(
            status_code=503,
            content={"status": "unhealthy", "database": "error", "detail": str(exc)},
        )


# Serve React production build when present
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.exists() and (FRONTEND_DIST / "index.html").exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(request: Request, full_path: str):
        if full_path.startswith("api/") or full_path in ("health", "docs", "openapi.json", "redoc"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
