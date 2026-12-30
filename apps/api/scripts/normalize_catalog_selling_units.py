#!/usr/bin/env python3
"""Export selling quantities and optionally upsert their metadata into Supabase."""

import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

API_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services.catalog_quantities import normalize_selling_quantity  # noqa: E402


def export(inputs: list[Path], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=False)
    counts: Counter[tuple[str, str]] = Counter()
    reasons: Counter[str] = Counter()
    seen: set[str] = set()
    fields = [
        "source", "sku", "record_key", "product_url", "source_unit", "source_package_size",
        "status", "review_reason", "selling_unit", "quantity_per_selling_unit", "quantity_unit",
    ]
    with (output / "selling_quantities.jsonl").open("w", encoding="utf-8") as target, (
        output / "selling_quantity_review.csv"
    ).open("w", encoding="utf-8-sig", newline="") as report:
        writer = csv.DictWriter(report, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for path in inputs:
            with path.open(encoding="utf-8") as stream:
                for line in stream:
                    row = json.loads(line)
                    key = row["record_key"]
                    if key in seen:
                        raise ValueError(f"Duplicate catalog record_key: {key}")
                    seen.add(key)
                    normalized = normalize_selling_quantity(row)
                    metadata = {
                        "record_key": key,
                        "source_price_vnd": row["price_vnd"],
                        "source_collected_at": row["collected_at"],
                        **normalized,
                    }
                    target.write(json.dumps(metadata, ensure_ascii=False, allow_nan=False) + "\n")
                    counts[row["source"], normalized["status"]] += 1
                    if normalized["review_reason"]:
                        reasons[normalized["review_reason"]] += 1
                        issue = {
                            "source": row["source"], "sku": row["sku"], "product_url": row.get("url"),
                            "source_unit": row.get("unit"), "source_package_size": row.get("package_size_raw"),
                            **metadata,
                        }
                        writer.writerow({
                            k: "'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                            for k, v in issue.items()
                        })
    summary = {
        "inputs": [str(p) for p in inputs], "records": len(seen),
        "by_source": {
            source: {status: n for (s, status), n in counts.items() if s == source}
            for source in sorted({s for s, _ in counts})
        },
        "review_reasons": dict(reasons),
    }
    (output / "manifest.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


def apply(path: Path, expected_host: str) -> None:
    from import_product_catalog import batches

    settings = get_settings()
    if settings.supabase_url.host != expected_host:
        raise ValueError("Configured Supabase host does not match --expected-host")
    headers = {
        "apikey": settings.supabase_secret_key,
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }
    written = 0
    endpoint = "/rest/v1/product_catalog_selling_quantities"
    with httpx.Client(base_url=str(settings.supabase_url), headers=headers, timeout=30) as client:
        for rows in batches(path, 500):
            for attempt in range(3):
                try:
                    response = client.post(endpoint, params={"on_conflict": "record_key"}, json=rows)
                    if response.is_success:
                        break
                    if response.status_code not in {429, 500, 502, 503, 504} or attempt == 2:
                        raise RuntimeError(f"Write failed after {written} rows: {response.status_code} {response.text[:450]}")
                except httpx.TransportError:
                    if attempt == 2:
                        raise
                time.sleep(3 * (attempt + 1))
            written += len(rows)
            if written % 5000 == 0:
                print(f"Upserted {written} selling quantities", flush=True)
    print(f"Upserted {written} selling quantities")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("export")
    build.add_argument("--input", type=Path, required=True, action="append")
    build.add_argument("--output", type=Path, required=True)
    upload = commands.add_parser("apply")
    upload.add_argument("--input", type=Path, required=True)
    upload.add_argument("--expected-host", required=True)
    args = parser.parse_args()
    if args.action == "export":
        export(args.input, args.output)
    else:
        apply(args.input, args.expected_host)


if __name__ == "__main__":
    main()
