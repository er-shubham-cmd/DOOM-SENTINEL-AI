from fastapi import APIRouter

from app.api import (
    ai_routes,
    analyze,
    auth,
    bugs,
    dashboard_routes,
    history_routes,
    performance_routes,
    patch_routes,
    reports_routes,
    security_routes,
    tests_routes,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(analyze.router)
api_router.include_router(bugs.router)
api_router.include_router(ai_routes.router)
api_router.include_router(security_routes.router)
api_router.include_router(performance_routes.router)
api_router.include_router(tests_routes.router)
api_router.include_router(reports_routes.router)
api_router.include_router(history_routes.router)
api_router.include_router(dashboard_routes.router)
api_router.include_router(patch_routes.router)
