import logging
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException
from httpx import TransportError
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.repositories.supabase import SupabaseError, SupabaseRepository
from app.schemas.products import (
    ProductSearchRequest,
    ProductSearchResponse,
    ProductSearchResult,
    ProductPurchaseOption,
)
from app.services.catalog_matching import identify_product
from app.services.catalog_quantities import PHYSICAL_UNITS, search_text, unit_key
from app.services.product_embeddings import ProductEmbeddingUnavailable, embed_texts

logger = logging.getLogger(__name__)


def _purchase_option(row: dict[str, Any], requested_unit: str) -> ProductPurchaseOption | None:
    normalized = row.get("selling_quantity")
    if not normalized or normalized["status"] != "ready":
        return None
    if normalized["selling_unit"] not in {"listed_unit", unit_key(requested_unit)}:
        quantity, unit = Decimal(1), normalized["selling_unit"]
    elif normalized["quantity_unit"] in {"g", "ml"}:
        quantity = Decimal(str(normalized["quantity_per_selling_unit"]))
        unit = normalized["quantity_unit"]
    else:
        return None
    if (
        quantity >= 10_000_000 or quantity != quantity.quantize(Decimal(".001"))
        or _estimated_price(row, quantity, unit) != Decimal(str(row["price_vnd"]))
    ):
        return None
    return ProductPurchaseOption(quantity=float(quantity), unit=unit)


def _catalog_query(body: ProductSearchRequest) -> str:
    query = " ".join(body.query.split())
    if body.quantity is None or not body.unit:
        return query
    # Strip a repeated quantity only when it agrees with the separate fields.
    match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([^\W\d_]+)\s+(.+)", query)
    if (
        match and Decimal(match[1].replace(",", ".")) == body.quantity
        and unit_key(match[2]) == unit_key(body.unit)
    ):
        return match[3]
    return query


def _estimated_price(row: dict[str, Any], quantity: Decimal, unit: str) -> Decimal | None:
    normalized = row.get("selling_quantity")
    if not normalized or normalized["status"] != "ready":
        return None

    requested = unit_key(unit)
    selling_unit = normalized["selling_unit"]
    content_unit = normalized["quantity_unit"]
    listed_quantity = Decimal(str(normalized["quantity_per_selling_unit"]))
    base_unit, scale = PHYSICAL_UNITS.get(requested, (requested, 1))
    if base_unit == content_unit:
        multiplier = quantity * scale / listed_quantity
    elif requested == selling_unit and requested != "listed_unit":
        multiplier = quantity
    else:
        return None

    if row.get("price_basis") not in {"per_kg", "per_liter"} and multiplier != multiplier.to_integral_value():
        return None
    return (Decimal(str(row["price_vnd"])) * multiplier).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _fresh_weight_reference(row: dict[str, Any], quantity: Decimal, unit: str) -> Decimal | None:
    normalized = row.get("selling_quantity")
    base_unit, scale = PHYSICAL_UNITS.get(unit_key(unit), (None, 1))
    if (
        base_unit != "g" or row.get("price_basis") != "listed_package"
        or not normalized or normalized["status"] != "ready" or normalized["quantity_unit"] != "g"
    ):
        return None
    pack_weight = Decimal(str(normalized["quantity_per_selling_unit"]))
    return (Decimal(str(row["price_vnd"])) * quantity * scale / pack_weight).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP,
    )


class ProductCatalogService:
    def __init__(self, repository: SupabaseRepository, settings: Settings):
        self.repository = repository
        self.settings = settings

    async def search(self, body: ProductSearchRequest) -> ProductSearchResponse:
        original_query = " ".join(body.query.split())
        query = _catalog_query(body)
        if not query:
            raise HTTPException(status_code=422, detail="Tên sản phẩm không được để trống.")
        if body.quantity is not None and not self.settings.product_price_suggestions_enabled:
            return ProductSearchResponse(query=original_query, results=[])
        match = identify_product(query)
        requested_by_weight = body.unit is not None and unit_key(body.unit) in {"g", "kg"}
        try:
            (embedding,) = await run_in_threadpool(
                embed_texts, [query], self.settings.product_embedding_model
            )
        except ProductEmbeddingUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

        rows = {}

        def add_matches(candidates):
            for row in candidates:
                if isinstance(row, dict) and match.matches(row["name"], row["category_names"]):
                    key = (row["source"], row["sku"], row.get("product_url"), row.get("price_vnd"))
                    if key not in rows or not rows[key].get("selling_quantity"):
                        rows[key] = row.copy()

        lookup_incomplete = False
        for term in dict.fromkeys(map(search_text, match.search_queries)):
            try:
                candidates = await self.repository.rpc_as_service(
                    "search_product_catalog_with_quantities",
                    payload={
                        "p_query_embedding": embedding,
                        "p_name_search": term,
                        "p_embedding_model": self.settings.product_embedding_model,
                        "p_limit_per_source": 10,
                    },
                )
                if not isinstance(candidates, list):
                    raise SupabaseError("Product catalog returned an invalid result")
            except (SupabaseError, TransportError) as error:
                lookup_incomplete = True
                logger.warning("Catalog search branch failed (%s)", type(error).__name__)
                continue
            add_matches(candidates)
        if body.quantity is not None and body.unit is not None and match.aliases and not match.forms and (
            not any(_estimated_price(row, body.quantity, body.unit) is not None for row in rows.values())
            or len(match.aliases) > 1
            or (
                requested_by_weight
                and any(match.supports_weight_reference(row["category_names"]) for row in rows.values())
                and not any(row["price_basis"] == "per_kg" and _estimated_price(
                    row, body.quantity, body.unit,
                ) is not None for row in rows.values())
            )
        ):
            terms = tuple(dict.fromkeys(map(search_text, match.aliases)))
            try:
                add_matches(await self.repository.select_catalog_named_candidates(
                    terms, self.settings.product_embedding_model,
                ))
            except (SupabaseError, TransportError) as error:
                lookup_incomplete = True
                logger.warning("Catalog name lookup failed (%s)", type(error).__name__)
        results: list[tuple[int, ProductSearchResult]] = []
        for row in rows.values():
            normalized = row.get("selling_quantity")
            reason = normalized.get("review_reason") if normalized else "selling_quantity_not_normalized"
            if normalized:
                row["selling_unit"] = normalized["selling_unit"]
                if normalized["status"] == "ready":
                    row["quantity_per_selling_unit"] = normalized["quantity_per_selling_unit"]
                    row["quantity_unit"] = normalized["quantity_unit"]
            if reason:
                row["review_flags"] = [*row.get("review_flags", []), reason]
            row["requested_quantity"] = (
                float(body.quantity) if body.quantity is not None else None
            )
            row["requested_unit"] = body.unit
            estimate = (
                _estimated_price(row, body.quantity, body.unit)
                if body.quantity is not None and body.unit is not None
                else None
            )
            fresh_weight = requested_by_weight and match.supports_weight_reference(row["category_names"])
            exact_quote = estimate is not None
            if not exact_quote and fresh_weight and body.quantity is not None and body.unit is not None:
                estimate = _fresh_weight_reference(row, body.quantity, body.unit)
            from_pack_weight = fresh_weight and estimate is not None and row["price_basis"] == "listed_package"
            row["estimated_total_vnd"] = float(estimate) if estimate is not None else None
            if body.unit is not None:
                row["purchase_option"] = _purchase_option(row, body.unit)
            row["price_calculation_status"] = (
                "estimated_from_pack_weight" if from_pack_weight else "calculated"
                if estimate is not None
                else "quantity_not_requested"
                if body.quantity is None
                else reason or "unit_or_price_basis_not_supported"
            )
            if estimate is not None:
                priority = (1 if exact_quote else 2) if from_pack_weight else 0
            else:
                priority = 3 if row.get("purchase_option") else 4
            results.append((priority, ProductSearchResult.model_validate(row)))
        if lookup_incomplete and not any(result.estimated_total_vnd is not None for _, result in results):
            raise HTTPException(status_code=503, detail="Makko chưa tra được đầy đủ giá cho món này. Vui lòng thử lại.")
        # Keep the candidate ranking within each group. A non-convertible SKU
        # must not push a usable SKU out of the per-source limit.
        limits: dict[str, int] = {}
        selected = []
        for _, result in sorted(results, key=lambda entry: entry[0]):
            count = limits.get(result.source, 0)
            if count < body.limit_per_source:
                limits[result.source] = count + 1
                selected.append(result)
        return ProductSearchResponse(query=original_query, results=selected)
