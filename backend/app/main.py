from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers import analytics, auth, jobs, products, settings as settings_router, shopify, templates
from app.security import rate_limiter
from app.seed import seed_initial_data
from app.services.job_runner import recover_interrupted_jobs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.storage_path  # Ensure storage subdirectories exist
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        settings_router.load_persisted_settings_into_runtime(db)
        recover_interrupted_jobs()
        seed_initial_data(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="ListingFlow AI — Shopify Product Listing Automation API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def apply_rate_limit_and_security_headers(request: Request, call_next):
    client_ip = request.client.host if request.client else "local"
    if request.url.path.startswith("/api/"):
        rate_limiter.check(client_ip)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


app.mount("/media", StaticFiles(directory=str(settings.storage_path)), name="media")

app.include_router(auth.router)
app.include_router(products.router)
app.include_router(jobs.router)
app.include_router(shopify.router)
app.include_router(templates.router)
app.include_router(analytics.router)
app.include_router(settings_router.router)


@app.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "ListingFlow AI Backend",
        "demo_mode": settings.demo_mode,
        "ai_provider": settings.ai_provider,
        "shopify_mode": settings.shopify_mode,
        "output_canvas": f"{settings.output_canvas_size}x{settings.output_canvas_size}",
    }
