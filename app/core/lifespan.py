"""Application lifespan. Runs startup validation in production."""
from __future__ import annotations

from contextlib import asynccontextmanager

from app.core.config import settings
from app.core.production import production_config_errors


@asynccontextmanager
async def lifespan(application):
    if settings.app_env.lower() == "production":
        errors = production_config_errors()
        if errors:
            raise RuntimeError(
                "Production configuration is incomplete: " + "; ".join(errors)
            )
    yield