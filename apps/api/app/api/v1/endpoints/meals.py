from typing import Annotated

import httpx
from anyio import to_thread
from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.config import Settings, get_settings
from app.dependencies.auth import get_current_user
from app.models.user import CurrentUser
from app.schemas.meals import LocalMealPreview, LocalMealSuggestions, MealPreferences, MealSuggestions
from app.services.local_meals import InvalidPantry
from app.services.meals import MealService

router = APIRouter(prefix='/meals', tags=['meals'])
local_router = APIRouter(prefix='/meals')
e5_router = APIRouter(prefix='/meals', tags=['meals'])


@router.post('/suggestions', response_model=MealSuggestions, response_model_by_alias=True)
async def suggest_meals(
    body: MealPreferences,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MealSuggestions:
    async with httpx.AsyncClient() as client:
        return await MealService(settings, client).suggest(body)


@local_router.post('/e5-preview', include_in_schema=False, response_model_exclude_unset=True)
async def preview_local_meals(body: LocalMealPreview, request: Request) -> LocalMealSuggestions:
    if request.client is None or request.client.host not in {'127.0.0.1', '::1'}:
        raise HTTPException(404, 'Không tìm thấy đường dẫn.')
    return await run_e5(body, request)


@e5_router.post('/e5-suggestions', response_model_exclude_unset=True)
async def suggest_e5_meals(
    body: LocalMealPreview,
    request: Request,
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> LocalMealSuggestions:
    return await run_e5(body, request)


async def run_e5(body: LocalMealPreview, request: Request) -> LocalMealSuggestions:
    service = request.app.state.local_meals
    if service is None:
        raise HTTPException(503, 'Chưa nạp được mô hình hoặc chỉ mục E5 local.')
    try:
        return await to_thread.run_sync(service.suggest, body, limiter=request.app.state.local_meal_limiter)
    except InvalidPantry as error:
        raise HTTPException(422, str(error)) from error
