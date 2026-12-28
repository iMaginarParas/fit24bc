from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.routers import catalog, orders, addresses, coupons, auth, maps, driver, vendor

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

from app.routers import catalog, orders, addresses, coupons, auth, maps, driver, vendor, admin, notifications
from app.services.push_service import push_service
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
import os

# Register Routers
app.include_router(catalog.router, prefix=settings.API_PREFIX)
app.include_router(orders.router, prefix=settings.API_PREFIX)
app.include_router(addresses.router, prefix=settings.API_PREFIX)
app.include_router(coupons.router, prefix=settings.API_PREFIX)
app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(maps.router, prefix=settings.API_PREFIX)
app.include_router(driver.router, prefix=settings.API_PREFIX)
app.include_router(vendor.router, prefix=settings.API_PREFIX)
app.include_router(admin.router, prefix=settings.API_PREFIX)
app.include_router(notifications.router, prefix=settings.API_PREFIX)

# Mount Admin Dashboard Web App (prefer bundled backend/admin for container deploys, else repo root ../admin)
_bundled_admin = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "admin"))
_repo_admin = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "admin"))
admin_dir = _bundled_admin if os.path.exists(_bundled_admin) else _repo_admin
if os.path.exists(admin_dir):
    app.mount("/admin", StaticFiles(directory=admin_dir, html=True), name="admin")


@app.get("/")
def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.VERSION,
        "status": "online",
        "docs": "/docs",
        "admin_portal": "/admin",
        "api_prefix": settings.API_PREFIX
    }

@app.get("/privacy")
def privacy_policy():
    path = os.path.join(os.path.dirname(__file__), "privacy_policy.html")
    return FileResponse(path, media_type="text/html")

@app.get("/health")
def health():
    from app.database import get_database_status
    db_status = get_database_status()
    return {
        "status": "healthy",
        "service": "IRON 1 Backend",
        "database": db_status.get("mode", "unknown"),
        "supabase_reachable": db_status.get("supabase_reachable", False),
        "fcm_configured": push_service.is_configured(),
    }
