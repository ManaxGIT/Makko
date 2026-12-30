from contextlib import asynccontextmanager
from collections.abc import AsyncIterator
import logging

import httpx
from anyio import CapacityLimiter, to_thread
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import router
from app.api.v1.endpoints.meals import e5_router, local_router
from app.core.config import get_settings
from app.repositories.supabase import SupabaseError
from app.services.local_meals import LocalMealService

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if settings.meal_e5_preview_enabled or settings.meal_e5_internal_enabled:
        app.state.local_meal_limiter = CapacityLimiter(1)
        try:
            app.state.local_meals = await to_thread.run_sync(LocalMealService)
        except (ImportError, KeyError, OSError, RuntimeError, ValueError):
            logger.exception('Could not initialize the local E5 meal preview')
            app.state.local_meals = None
    async with httpx.AsyncClient(
        base_url=str(settings.supabase_url).rstrip("/"), timeout=10
    ) as client:
        app.state.http = client
        yield


app = FastAPI(title="Makko API", version="0.1.0", lifespan=lifespan)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(router)
if settings.meal_e5_preview_enabled:
    app.include_router(local_router, prefix=router.prefix)
if settings.meal_e5_internal_enabled:
    app.include_router(e5_router, prefix=router.prefix)


@app.exception_handler(SupabaseError)
async def handle_supabase_error(_: Request, error: SupabaseError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content={"detail": str(error)})


@app.exception_handler(LookupError)
async def handle_not_found(_: Request, error: LookupError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(error)})
