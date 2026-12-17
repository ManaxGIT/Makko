#!/usr/bin/env python3
"""Validate and slim the normalized product snapshot before embeddings or database import."""

import argparse
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

API_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = API_ROOT.parent.parent
sys.path.insert(0, str(API_ROOT))

from app.services.product_embeddings import build_product_embedding_text  # noqa: E402


PREPROCESSING_VERSION = "product_catalog.v1"
DEFAULT_INPUT = (
    REPOSITORY_ROOT
    / "tools/makko-normalized-20261105-v1/products_normalized.jsonl"
)
DEFAULT_OUTPUT = (
    REPOSITORY_ROOT
    / "tools/makko-product-catalog-v1/products_prepared.jsonl"
)
DB_FIELDS = (
    "record_key",
    "source",
    "sku",
    "terminal_code",
    "terminal_id",
    "name",
    "name_search",
    "brand",
    "category_names",
    "unit",
    "selling_unit",
    "package_size_raw",
    "price_vnd",
    "price_basis",
    "price_scope",
    "quantity_status",
    "measure_role_status",
    "review_flags",
    "collected_at",
    "image_url",
    "url",
)


def prepare(row: dict[str, Any], line_number: int) -> dict[str, Any]:
    for key in ("record_key", "source", "sku", "name", "name_search", "price_vnd"):
        if row.get(key) is None or (isinstance(row.get(key), str) and not row[key].strip()):
            raise ValueError(f"line {line_number}: missing required field {key}")
    try:
        price = Decimal(str(row["price_vnd"]))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"line {line_number}: invalid price_vnd") from error
    if not price.is_finite() or price <= 0:
        raise ValueError(f"line {line_number}: price_vnd must be finite and positive")
    if not isinstance(row.get("category_names") or [], list):
        raise ValueError(f"line {line_number}: category_names must be a list")
    if not isinstance(row.get("review_flags") or [], list):
        raise ValueError(f"line {line_number}: review_flags must be a list")

    result = {key: row.get(key) for key in DB_FIELDS}
    result["sku"] = str(row["sku"])
    result["price_vnd"] = int(price) if price == price.to_integral_value() else float(price)
    result["category_names"] = row.get("category_names") or []
    result["review_flags"] = row.get("review_flags") or []
    result["embedding_text"] = build_product_embedding_text(result)
    result["preprocessing_version"] = PREPROCESSING_VERSION
    result["normalization_version"] = row.get("normalization_version")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    if not args.input.is_file():
        parser.error(f"Input dataset not found: {args.input}")
    manifest_path = args.output.with_name("manifest.json")
    if args.output.exists() or manifest_path.exists():
        parser.error("Output file or manifest already exists; choose a new --output path")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    input_hash = hashlib.sha256()
    output_hash = hashlib.sha256()
    source_counts: Counter[str] = Counter()
    seen_keys: set[str] = set()
    total = 0
    with args.input.open("rb") as source, args.output.open("x", encoding="utf-8") as target:
        for line_number, raw_line in enumerate(source, start=1):
            input_hash.update(raw_line)
            try:
                row = json.loads(raw_line)
            except json.JSONDecodeError as error:
                raise ValueError(f"line {line_number}: invalid JSON") from error
            if not isinstance(row, dict):
                raise ValueError(f"line {line_number}: expected a JSON object")
            prepared = prepare(row, line_number)
            if prepared["record_key"] in seen_keys:
                raise ValueError(f"line {line_number}: duplicate record_key")
            seen_keys.add(prepared["record_key"])
            encoded = (json.dumps(prepared, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            target.write(encoded.decode("utf-8"))
            output_hash.update(encoded)
            source_counts[prepared["source"]] += 1
            total += 1

    manifest = {
        "preprocessing_version": PREPROCESSING_VERSION,
        "input": str(args.input),
        "input_sha256": input_hash.hexdigest(),
        "output": str(args.output),
        "output_sha256": output_hash.hexdigest(),
        "records": total,
        "records_by_source": dict(sorted(source_counts.items())),
        "price_policy": "price_vnd is preserved from the normalized source snapshot",
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
