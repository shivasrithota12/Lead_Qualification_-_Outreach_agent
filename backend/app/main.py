"""
FastAPI application entry point.

Start the dev server:
    uvicorn app.main:app --reload --port 8000

Interactive docs:
    http://localhost:8000/docs
    http://localhost:8000/redoc
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.database.base import Base
from app.database.session import engine


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Run startup / shutdown logic around the app's lifetime.
    On startup: create all DB tables that don't yet exist.
    (For production, use Alembic migrations instead.)
    """
    # Import all models so SQLAlchemy registers them on Base.metadata
    import app.models  # noqa: F401

    try:
        Base.metadata.create_all(bind=engine)
    except Exception as exc:  # noqa: BLE001
        # During testing without PostgreSQL the create_all will fail; that's fine —
        # tests either use SQLite (via dependency overrides) or mock the DB entirely.
        import logging  # noqa: PLC0415
        logging.getLogger(__name__).warning(
            "DB table creation skipped at startup (no connection): %s", exc
        )
    yield
    # -- shutdown logic goes here if needed --


# ── App instance ──────────────────────────────────────────────────────────────
app = FastAPI(
    title=settings.APP_TITLE,
    version=settings.APP_VERSION,
    description=(
        "AI-powered lead qualification and personalized outreach platform. "
        "Scores leads with GPT-4o and generates tailored emails."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ──────────────────────────────────────────────────────────────────────
# Allow all origins in development. Tighten this for production by listing
# only your frontend domain(s) in allow_origins.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routers ───────────────────────────────────────────────────────────────────
# Imported after app creation to avoid circular imports.
# Uncomment each router as it is implemented.

from app.api import auth, leads, email_drafts, pipeline, analytics  # noqa: E402

app.include_router(auth.router)
app.include_router(leads.router)
app.include_router(email_drafts.router)
app.include_router(pipeline.router)
app.include_router(analytics.router)


# ── Health check ──────────────────────────────────────────────────────────────
@app.get("/health", tags=["health"], summary="Health check")
def health_check():
    """
    Returns a simple JSON payload confirming the API is reachable.
    Used by Docker Compose and load balancers.
    """
    return {"status": "ok", "version": settings.APP_VERSION}
