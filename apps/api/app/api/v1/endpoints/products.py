from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.dependencies.auth import get_current_user
from app.dependencies.repositories import get_repository
from app.models.user import CurrentUser
from app.repositories.supabase import SupabaseRepository
from app.schemas.products import ProductSearchRequest, ProductSearchResponse
from app.services.product_catalog import ProductCatalogService

router = APIRouter(prefix="/products", tags=["products"])


@router.post("/search", response_model=ProductSearchResponse, response_model_by_alias=True)
async def search_products(
    body: ProductSearchRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    repository: Annotated[SupabaseRepository, Depends(get_repository)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ProductSearchResponse:
    del user  # Authentication gates access; the catalog itself is shared and read-only.
    return await ProductCatalogService(repository, settings).search(body)
