from datetime import datetime
from decimal import Decimal

from pydantic import Field, model_validator

from app.schemas.common import ApiModel


class ProductSearchRequest(ApiModel):
    query: str = Field(min_length=1, max_length=160)
    limit_per_source: int = Field(default=5, ge=1, le=10)
    quantity: Decimal | None = Field(default=None, gt=0, max_digits=10, decimal_places=3)
    unit: str | None = Field(default=None, min_length=1, max_length=30)

    @model_validator(mode="after")
    def quantity_and_unit_are_paired(self):
        if (self.quantity is None) != (self.unit is None):
            raise ValueError("quantity and unit must be provided together")
        if self.unit is not None:
            self.unit = self.unit.strip()
            if not self.unit:
                raise ValueError("unit cannot be blank")
        return self


class ProductPurchaseOption(ApiModel):
    quantity: float
    unit: str


class ProductSearchResult(ApiModel):
    source: str
    sku: str
    name: str
    brand: str | None
    category_names: list[str]
    unit: str | None
    selling_unit: str | None
    quantity_per_selling_unit: float | None = None
    quantity_unit: str | None = None
    package_size_raw: str | None
    price_vnd: float
    price_basis: str
    price_scope: str | None
    collected_at: datetime | None
    image_url: str | None
    product_url: str | None
    quantity_status: str | None
    measure_role_status: str | None
    review_flags: list[str]
    vector_similarity: float | None
    requested_quantity: float | None
    requested_unit: str | None
    estimated_total_vnd: float | None
    price_calculation_status: str
    purchase_option: ProductPurchaseOption | None = None


class ProductSearchResponse(ApiModel):
    query: str
    results: list[ProductSearchResult]
