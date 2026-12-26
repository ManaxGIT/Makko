from uuid import UUID

from fastapi import HTTPException

from app.repositories.supabase import SupabaseRepository
from app.schemas.purchase_prices import SavedPurchasePrice, SavePurchasePrices


class PurchasePriceService:
    def __init__(self, repository: SupabaseRepository):
        self.repository = repository

    async def fetch(
        self, request_id: UUID, user_id: UUID, body: SavePurchasePrices | None = None
    ) -> list[SavedPurchasePrice]:
        if body and len({item.item_id for item in body.items}) != len(body.items):
            raise HTTPException(422, "Mỗi món chỉ được gửi một lần.")
        rows = await self.repository.rpc_as_service(
            "completed_order_purchase_prices_for_shopper",
            payload={
                "target_request_id": str(request_id),
                "shopper_id": str(user_id),
                "submitted_prices": [item.model_dump(mode="json") for item in body.items] if body else None,
            },
        )
        if isinstance(rows, dict):
            if rows.get("error") == "purchase_prices_unavailable":
                raise HTTPException(404, "Không tìm thấy đơn đã hoàn thành của bạn.")
            if rows.get("error") == "invalid_purchase_prices":
                raise HTTPException(422, "Danh sách món không hợp lệ.")
        if not isinstance(rows, list):
            raise HTTPException(502, "Không đọc được dữ liệu giá đã mua.")
        return [SavedPurchasePrice.model_validate(row) for row in rows]
