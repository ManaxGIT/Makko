import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.repositories.supabase import SupabaseRepository
from app.schemas.products import (
    ProductSearchRequest,
    ProductSearchResponse,
    ProductSearchResult,
)
from app.services.product_embeddings import ProductEmbeddingUnavailable, embed_texts


def _search_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.strip().lower().replace("đ", "d"))
    return " ".join(
        "".join(char for char in decomposed if unicodedata.category(char) != "Mn").split()
    )


def _unit_key(value: str | None) -> str:
    if not value:
        return ""
    key = "".join(char for char in _search_text(value) if char.isalnum())
    return {
        "kilogram": "kg",
        "kilograms": "kg",
        "kilo": "kg",
        "kilos": "kg",
        "gram": "g",
        "grams": "g",
        "gramme": "g",
        "grammes": "g",
        "gam": "g",
        "gr": "g",
        "liter": "l",
        "litre": "l",
        "lit": "l",
        "liters": "l",
        "litres": "l",
        "milliliter": "ml",
        "milliliters": "ml",
        "millilitre": "ml",
        "millilitres": "ml",
        "trung": "qua",
    }.get(key, key)


def _words(value: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", _search_text(value)))


def _matches_product(query: str, name: str) -> bool:
    phrase, title = _words(query), _words(name)
    if phrase == "sua tuoi khong duong":
        return (
            bool(re.search(r"\bsua tuoi\b.*\bkhong duong\b", title))
            and not re.search(r"\b(sua chua|sua bot|it duong|co duong)\b", title)
        )
    if not phrase or f" {phrase} " not in f" {title} ":
        return False
    # A prepared dish or a different cut can mention the requested ingredient.
    if phrase == "uc ga":
        return not re.search(
            r"\b(sun|salad|an lien|nuong|chien|xong khoi|tam uop|cha|xuc xich|nguyen xuong|co xuong)\b", title
        )
    if phrase == "trung ga":
        return not re.search(r"\b(non|nuong|chien|bot|muoi|an lien|long do|long trang)\b", title)
    return True


_MEASURES = {
    "kg": ("mass", 1000), "g": ("mass", 1),
    "l": ("volume", 1000), "ml": ("volume", 1), "qua": ("count", 1),
}
_SIZE = re.compile(r"(?<![\w.,/-])(\d+(?:[.,]\d+)?)\s*(kg|gram|gam|gr|g|ml|lit|l|qua|trung)\b")
_MULTIPACK = re.compile(
    r"\b(?:loc|thung|combo|bo)\s+\d+\b|\d+\s*(?:x|\*|×)\s*\d+"
    r"|\b(?:[2-9]|\d{2,})\s*(?:hop|goi|chai|lon|vi|khay)\b"
)

def _package_amount(row: dict[str, Any], unit: str) -> Decimal | None:
    dimension, scale = _MEASURES[unit]
    if row.get("quantity_status") in {"ambiguous", "conflict", "variable"}:
        return None
    if row.get("measure_role_status") == "not_verified_for_price_conversion":
        return None
    amounts = set()
    for value in (row["name"], row.get("package_size_raw") or "", row.get("unit") or ""):
        text = _search_text(value)
        if _MULTIPACK.search(text) or re.search(r"\d\s*(?:-|–|~|\+|/)\s*\d|\btang\s+\d", text):
            return None
        for match in _SIZE.finditer(text):
            kind, factor = _MEASURES[_unit_key(match[2])]
            if kind == dimension:
                amounts.add(Decimal(match[1].replace(",", ".")) * factor)
    if len(amounts) != 1:
        return None
    return amounts.pop() / scale


def _estimated_price(row: dict[str, Any], quantity: Decimal, unit: str) -> Decimal | None:
    basis = row.get("price_basis")
    requested_unit = _unit_key(unit)
    listed_units = {
        _unit_key(row.get("selling_unit")),
        _unit_key(row.get("unit")),
    } - {""}
    price = Decimal(str(row["price_vnd"]))

    if basis == "per_kg" and row.get("measure_role_status") == "explicit_source_price_unit":
        if requested_unit == "kg":
            multiplier = quantity
        elif requested_unit == "g":
            multiplier = quantity / Decimal(1000)
        else:
            return None
    elif basis == "per_liter" and row.get("measure_role_status") == "explicit_source_price_unit":
        if requested_unit == "l":
            multiplier = quantity
        elif requested_unit == "ml":
            multiplier = quantity / Decimal(1000)
        else:
            return None
    elif basis in {"listed_package", "per_selling_unit", "listed_count"}:
        pack = _package_amount(row, requested_unit) if requested_unit in _MEASURES else None
        if pack is not None and pack > 0:
            multiplier = quantity / pack
        elif requested_unit in listed_units and requested_unit not in _MEASURES:
            multiplier = quantity
        else:
            return None
        if multiplier != multiplier.to_integral_value():
            return None
    else:
        return None

    return (price * multiplier).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ProductCatalogService:
    def __init__(self, repository: SupabaseRepository, settings: Settings):
        self.repository = repository
        self.settings = settings

    async def search(self, body: ProductSearchRequest) -> ProductSearchResponse:
        query = " ".join(body.query.split())
        if not query:
            raise HTTPException(status_code=422, detail="Tên sản phẩm không được để trống.")
        try:
            (embedding,) = await run_in_threadpool(
                embed_texts, [query], self.settings.product_embedding_model
            )
        except ProductEmbeddingUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

        rows = await self.repository.rpc_as_service(
            "search_product_catalog",
            payload={
                "p_query_embedding": embedding,
                "p_name_search": _search_text(query),
                "p_embedding_model": self.settings.product_embedding_model,
                "p_limit_per_source": 10,
            },
        )
        if not isinstance(rows, list):
            raise HTTPException(status_code=502, detail="Dữ liệu tìm sản phẩm trả về không hợp lệ.")
        results = []
        source_counts: dict[str, int] = {}
        for row in rows:
            if not isinstance(row, dict) or not _matches_product(query, row["name"]):
                continue
            source = row["source"]
            if source_counts.get(source, 0) >= body.limit_per_source:
                continue
            source_counts[source] = source_counts.get(source, 0) + 1
            row["requested_quantity"] = (
                float(body.quantity) if body.quantity is not None else None
            )
            row["requested_unit"] = body.unit
            estimate = (
                _estimated_price(row, body.quantity, body.unit)
                if body.quantity is not None and body.unit is not None
                else None
            )
            row["estimated_total_vnd"] = float(estimate) if estimate is not None else None
            row["price_calculation_status"] = (
                "calculated"
                if estimate is not None
                else "quantity_not_requested"
                if body.quantity is None
                else "unit_or_price_basis_not_supported"
            )
            results.append(ProductSearchResult.model_validate(row))
        return ProductSearchResponse(query=query, results=results)
