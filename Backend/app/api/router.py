"""Aggregate API router."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.routes import analysis, auth, health, reports, uploads

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(analysis.router)
api_router.include_router(reports.router)
api_router.include_router(uploads.router)
