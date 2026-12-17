#!/usr/bin/env python3
"""Create local BGE-M3 embeddings and upsert a prepared product JSONL snapshot."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

API_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = API_ROOT.parent.parent
sys.path.insert(0, str(API_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services.product_embeddings import embed_texts  # noqa: E402


DEFAULT_INPUT = (
    REPOSITORY_ROOT
    / "tools/makko-product-catalog-v1/products_prepared.jsonl"
)


def catalog_row(row: dict[str, Any], embedding: list[float], model_name: str) -> dict[str, Any]:
    return {
        "record_key": row["record_key"],
        "source": row["source"],
        "sku": str(row["sku"]),
        "terminal_code": row.get("terminal_code"),
        "terminal_id": row.get("terminal_id"),
        "name": row["name"],
        "name_search": row["name_search"],
        "brand": row.get("brand"),
        "category_names": row.get("category_names") or [],
        "unit": row.get("unit"),
        "selling_unit": row.get("selling_unit"),
        "package_size_raw": row.get("package_size_raw"),
        "price_vnd": row["price_vnd"],
        "price_basis": row.get("price_basis") or "unknown",
        "price_scope": row.get("price_scope"),
        "quantity_status": row.get("quantity_status"),
        "measure_role_status": row.get("measure_role_status"),
        "review_flags": row.get("review_flags") or [],
        "collected_at": row.get("collected_at"),
        "image_url": row.get("image_url"),
        "product_url": row.get("url"),
        "embedding_model": model_name,
        "embedding": embedding,
    }


def batches(path: Path, batch_size: int):
    batch = []
    with path.open(encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            try:
                batch.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"Invalid JSON on line {line_number}") from error
            if len(batch) == batch_size:
                yield batch
                batch = []
    if batch:
        yield batch


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--batch-size", type=int, default=24)
    args = parser.parse_args()
    if args.batch_size < 1 or args.batch_size > 100:
        parser.error("--batch-size must be between 1 and 100")
    if not args.input.is_file():
        parser.error(f"Dataset not found: {args.input}")

    settings = get_settings()
    base_url = str(settings.supabase_url).rstrip("/")
    headers = {
        "apikey": settings.supabase_secret_key,
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    total = 0
    with httpx.Client(base_url=base_url, timeout=60) as client:
        for source_rows in batches(args.input, args.batch_size):
            if any(not isinstance(row.get("embedding_text"), str) for row in source_rows):
                raise ValueError("Input is not prepared; run prepare_product_catalog.py first.")
            texts = [row["embedding_text"] for row in source_rows]
            embeddings = embed_texts(texts, settings.product_embedding_model)
            payload = [
                catalog_row(row, embedding, settings.product_embedding_model)
                for row, embedding in zip(source_rows, embeddings, strict=True)
            ]
            response = client.post(
                "/rest/v1/product_catalog?on_conflict=record_key",
                headers=headers,
                json=payload,
            )
            if response.is_error:
                raise RuntimeError(
                    f"Product catalog upsert failed ({response.status_code}); "
                    "check the API error in the Supabase logs."
                )
            total += len(payload)
            print(f"Upserted {total} product records")

    print(f"Import complete: {total} records from {args.input}")


if __name__ == "__main__":
    main()
