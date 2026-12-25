from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from app.schemas.common import ApiModel

Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Unit = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]


class PurchasePrice(ApiModel):
    item_id: UUID
    actual_name: Description
    actual_quantity: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    actual_unit: Unit
    package_description: Description | None = None
    paid_amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    purchase_place: Description


class SavedPurchasePrice(PurchasePrice):
    review_flags: list[str]


class SavePurchasePrices(ApiModel):
    items: list[PurchasePrice] = Field(min_length=1, max_length=100)
