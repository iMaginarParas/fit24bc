from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.routers import catalog, orders, addresses, coupons, auth, maps

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.VERSION,
    description="Production-grade REST API for IRON 1 Professional Ironing & Fabric Care (TumbleDry alternative) with Supabase integration",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Enable CORS for Flutter Web, Android emulator (10.0.2.2), iOS simulator, and localhost
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register Routers
app.include_router(catalog.router, prefix=settings.API_PREFIX)
app.include_router(orders.router, prefix=settings.API_PREFIX)
app.include_router(addresses.router, prefix=settings.API_PREFIX)
app.include_router(coupons.router, prefix=settings.API_PREFIX)
app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(maps.router, prefix=settings.API_PREFIX)


@app.get("/")
def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "online",
        "docs": "/docs",
        "api_prefix": settings.API_PREFIX
    }

from fastapi.responses import FileResponse
import os

@app.get("/privacy")
def privacy_policy():
    path = os.path.join(os.path.dirname(__file__), "privacy_policy.html")
    return FileResponse(path, media_type="text/html")

@app.get("/health")
def health():
    return {"status": "healthy", "service": "IRON 1 Backend"}
