"""Benchmark Makko's authenticated HTTP price search against the saved service run."""

import argparse
import asyncio
import csv
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException

from check_prices import (
    DIRECTORY, INPUT_COLUMNS, PRICED, RESULT_COLUMNS, ProductSearchRequest,
    read_input, check_row, write_report,
)
from app.schemas.products import ProductSearchResponse

class HttpPriceSearch:
    def __init__(self, client):
        self.client = client

    async def search(self, body: ProductSearchRequest):
        response = await self.client.post(
            "/api/v1/products/search",
            json={"query": body.query, "quantity": str(body.quantity), "unit": body.unit},
        )
        if response.is_error:
            raise HTTPException(status_code=response.status_code)
        return ProductSearchResponse.model_validate(response.json())


async def benchmark(rows, api_url, token, workers):
    slots = asyncio.Semaphore(workers)
    completed = 0
    async with httpx.AsyncClient(
        base_url=api_url, headers={"Authorization": f"Bearer {token}"}, timeout=90,
    ) as client:
        denied = await client.post("/api/v1/products/search", headers={"Authorization": ""}, json={
            "query": "Cà chua", "quantity": "500", "unit": "gram",
        })
        if denied.status_code != 401:
            raise RuntimeError(f"Kiểm tra truy cập không có token trả HTTP {denied.status_code}.")
        search = HttpPriceSearch(client)

        async def run(row):
            nonlocal completed
            async with slots:
                result = await check_row(search, row)
                if result["Chi tiết"] in {"HTTP 401", "HTTP 403"}:
                    raise RuntimeError("API từ chối token của phiên kiểm thử.")
                completed += 1
                if completed % 10 == 0 or completed == len(rows):
                    print(f"HTTP {completed}/{len(rows)} món", flush=True)
                return result

        start = perf_counter()
        results = await asyncio.gather(*(run(row) for row in rows))
        return results, perf_counter() - start


def compare(folder, baseline, results, http_seconds):
    with next(baseline.glob("*-co-gia.csv")).open(encoding="utf-8-sig", newline="") as file:
        previous = list(csv.DictReader(file))
    if [tuple(r[k] for k in INPUT_COLUMNS) for r in previous] != [
        tuple(r[k] for k in INPUT_COLUMNS) for r in results
    ]:
        raise ValueError("Lượt đối chiếu có danh sách đầu vào khác.")
    old_summary = (baseline / "thong-ke.md").read_text()
    previous_seconds = float(re.search(r"Thời gian chạy tra cứu ([\d.]+) giây", old_summary)[1])
    old_count = Counter(row["Trạng thái"] for row in previous)
    new_count = Counter(row["Trạng thái"] for row in results)
    old_priced = sum(old_count[status] for status in PRICED)
    new_priced = sum(new_count[status] for status in PRICED)
    gained = sum(not a["Số tiền (VND)"] and bool(b["Số tiền (VND)"]) for a, b in zip(previous, results))
    lost = sum(bool(a["Số tiền (VND)"]) and not b["Số tiền (VND)"] for a, b in zip(previous, results))
    lines = [
        "# So sánh tra giá qua HTTP và gọi service", "",
        f"Lượt service đối chiếu nằm trong `{baseline.name}`. Lượt HTTP gửi cùng ba trường như ứng dụng và dùng Bearer token thật. Cả hai đọc catalog Supabase.", "",
        "| Chỉ số | Gọi service | Qua HTTP |", "|---|---:|---:|",
        f"| Có giá hoặc giá ước tính | {old_priced}/{len(results)} | {new_priced}/{len(results)} |",
        f"| Thời gian tra cứu (giây) | {previous_seconds:.2f} | {http_seconds:.2f} |",
    ]
    for status in ("Có giá", "Giá ước tính", "Chưa tìm được giá", "Lỗi tra cứu"):
        lines.append(f"| {status} | {old_count[status]} | {new_count[status]} |")
    lines += ["", f"Có {gained} món mới có giá và {lost} món mất giá giữa hai lượt.",
              "Thời gian HTTP đo trên máy chạy API, gồm xác thực mỗi request, xử lý và nhận phản hồi. Cả hai lượt chạy ba tác vụ song song. Lượt service đã lưu có ba dòng được kiểm tra bổ sung, ngoài mốc thời gian chính. Chênh lệch thời gian giữa hai lượt còn chịu ảnh hưởng của tải Supabase và trạng thái nạp mô hình.", "",
              "## Các dòng đổi trạng thái hoặc giá", "",
              "| Món | Service | HTTP | SKU service | SKU HTTP |", "|---|---|---|---|---|"]
    for old, new in zip(previous, results):
        if all(old[k] == str(new[k] or "") for k in ("Trạng thái", "Số tiền (VND)", "SKU", "Nguồn")):
            continue
        name = " · ".join(new[k] for k in INPUT_COLUMNS)
        cells = [name, old["Số tiền (VND)"] or old["Trạng thái"],
                 new["Số tiền (VND)"] or new["Trạng thái"], old["SKU"], new["SKU"]]
        lines.append("| " + " | ".join(str(value).replace("|", "\\|") for value in cells) + " |")
    (folder / "so-sanh-http-voi-service.md").write_text("\n".join(lines) + "\n")


async def run(args, token):
    fields, rows = read_input(args.input)
    started = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    results, elapsed = await benchmark(rows, args.api_url, token, args.workers)
    output_root = DIRECTORY / "ket-qua"
    output_root.mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix=started.strftime("%Y%m%d-%H%M%S-http-"), dir=output_root))
    with (folder / f"{args.input.stem}-co-gia.csv").open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=[*fields, *RESULT_COLUMNS])
        writer.writeheader()
        writer.writerows(results)
    write_report(folder, results, elapsed, started, args.workers)
    if args.baseline:
        compare(folder, args.baseline, results, elapsed)
    print(folder, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument("--input", type=Path, default=DIRECTORY / "danh-sach-di-cho-co-so-luong.csv")
    parser.add_argument("--baseline", type=Path, help="Thư mục kết quả cũ để đối chiếu.")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    token = os.environ.get("MAKKO_PRICE_TEST_ACCESS_TOKEN")
    if not token or args.workers < 1:
        parser.error("Cần MAKKO_PRICE_TEST_ACCESS_TOKEN và --workers lớn hơn 0.")
    asyncio.run(run(args, token))


if __name__ == "__main__":
    main()
