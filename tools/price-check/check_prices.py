"""Run Makko's price matching against a shopping-list CSV."""

import argparse
import asyncio
import csv
import math
import statistics
import sys
from collections import Counter
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter
from zoneinfo import ZoneInfo

import httpx
from fastapi import HTTPException
from pydantic import ValidationError

DIRECTORY = Path(__file__).resolve().parent
API_DIR = DIRECTORY.parents[1] / "apps" / "api"
sys.path.insert(0, str(API_DIR))

from app.core.config import Settings
from app.repositories.supabase import SupabaseRepository
from app.schemas.products import ProductSearchRequest
from app.services.product_catalog import ProductCatalogService

INPUT_COLUMNS = ("Tên", "Số lượng", "Đơn vị mua")
RESULT_COLUMNS = (
    "Số tiền (VND)", "Trạng thái", "Nguồn", "SKU", "Sản phẩm khớp",
    "Giá niêm yết (VND)", "Đơn vị bán", "Lượng trong đơn vị bán", "Đơn vị của lượng",
    "URL sản phẩm", "Thời gian tra (giây)", "Số lần tra", "Chi tiết",
    "Số quy cách khác", "Quy cách khác",
)
PRICED = {"Có giá", "Giá ước tính"}

UNIT_LABELS = {
    "qua": "quả", "hop": "hộp", "goi": "gói", "bich": "bịch", "tui": "túi",
    "hu": "hũ", "tuyp": "tuýp", "khay": "khay", "vi": "vỉ", "gio": "giỏ",
    "thung": "thùng", "loc": "lốc", "bo": "bộ", "cai": "cái", "chiec": "chiếc",
    "mieng": "miếng", "vien": "viên", "cuon": "cuộn", "doi": "đôi", "cay": "cây",
    "phan": "phần", "l": "lít", "chai": "chai", "lon": "lon", "con": "con",
}


def valid_price(value):
    return value is not None and math.isfinite(value) and value > 0


def format_purchase_options(results):
    options = []
    for item in results:
        option = item.purchase_option
        if option is None or not valid_price(option.quantity) or not valid_price(item.price_vnd):
            continue
        unit = UNIT_LABELS.get(option.unit, option.unit)
        label = f"{item.name} · {item.source} · SKU {item.sku} · {item.price_vnd:g} VND cho {option.quantity:g} {unit}"
        if valid_price(item.estimated_total_vnd):
            estimate = "Giá ước tính khi giữ lượng" if item.price_calculation_status == "estimated_from_pack_weight" else "Giá khi giữ lượng"
            label += f" · {estimate} {item.estimated_total_vnd:.2f} VND"
        options.append(label)
    return options


def read_input(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames or []
        if not set(INPUT_COLUMNS).issubset(fields) or len(set(fields)) != len(fields):
            raise ValueError("CSV cần có ba cột Tên, Số lượng và Đơn vị mua với tiêu đề duy nhất.")
        if set(fields).intersection(RESULT_COLUMNS):
            raise ValueError("Hãy dùng CSV gốc, chưa có các cột kết quả.")
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise ValueError("Có dòng CSV thừa hoặc thiếu cột.")
        return fields, rows


async def check_row(service, row):
    start = perf_counter()
    output = dict.fromkeys(RESULT_COLUMNS, "")
    output["Số quy cách khác"] = 0
    attempts = 0
    try:
        body = ProductSearchRequest(
            query=row["Tên"].strip(),
            quantity=row["Số lượng"].strip().replace(",", "."),
            unit=row["Đơn vị mua"].strip(),
        )
    except ValidationError as error:
        output.update({"Trạng thái": "Đầu vào không hợp lệ", "Chi tiết": ", ".join(
            ".".join(map(str, issue["loc"])) for issue in error.errors()
        )})
    else:
        for attempts in (1, 2):
            try:
                response = await service.search(body)
            except (HTTPException, httpx.TransportError) as error:
                status = error.status_code if isinstance(error, HTTPException) else None
                if attempts == 1 and (status is None or status in {502, 503, 504}):
                    await asyncio.sleep(0.5)
                    continue
                output.update({"Trạng thái": "Lỗi tra cứu", "Chi tiết": f"HTTP {status}" if status else type(error).__name__})
            else:
                options = format_purchase_options(response.results)
                output["Số quy cách khác"] = len(options)
                output["Quy cách khác"] = "\n".join(options)
                listing = next((item for item in response.results if valid_price(item.estimated_total_vnd)), None)
                if listing is None:
                    output["Trạng thái"] = "Chưa tìm được giá"
                    output["Chi tiết"] = ", ".join(dict.fromkeys(
                        item.price_calculation_status for item in response.results
                    )) or "Không có sản phẩm khớp"
                else:
                    output.update({
                        "Số tiền (VND)": int(Decimal(str(listing.estimated_total_vnd)).quantize(
                            Decimal("1"), rounding=ROUND_HALF_UP,
                        )),
                        "Trạng thái": "Giá ước tính" if listing.price_calculation_status == "estimated_from_pack_weight" else "Có giá",
                        "Nguồn": listing.source,
                        "SKU": listing.sku,
                        "Sản phẩm khớp": listing.name,
                        "Giá niêm yết (VND)": listing.price_vnd,
                        "Đơn vị bán": listing.selling_unit,
                        "Lượng trong đơn vị bán": listing.quantity_per_selling_unit,
                        "Đơn vị của lượng": listing.quantity_unit,
                        "URL sản phẩm": listing.product_url,
                        "Chi tiết": listing.price_calculation_status,
                    })
            break
    output["Thời gian tra (giây)"] = round(perf_counter() - start, 3)
    output["Số lần tra"] = attempts
    return {**row, **output}


async def check_rows(rows, workers):
    settings = Settings(_env_file=API_DIR / ".env")
    if not settings.product_price_suggestions_enabled:
        raise ValueError("Cần bật PRODUCT_PRICE_SUGGESTIONS_ENABLED trong cấu hình API.")
    slots = asyncio.Semaphore(workers)
    checked = 0
    async with httpx.AsyncClient(base_url=str(settings.supabase_url), timeout=10) as client:
        repository = SupabaseRepository(client, settings.supabase_secret_key, settings.supabase_publishable_key)
        service = ProductCatalogService(repository, settings)

        async def run(row):
            nonlocal checked
            async with slots:
                result = await check_row(service, row)
                checked += 1
                if checked % 10 == 0 or checked == len(rows):
                    print(f"Đã kiểm tra {checked}/{len(rows)} món", flush=True)
                return result

        return await asyncio.gather(*(run(row) for row in rows))


def write_report(folder, rows, wall_time, started, workers):
    statuses = Counter(row["Trạng thái"] for row in rows)
    priced = [row for row in rows if row["Trạng thái"] in PRICED]
    sources = Counter(row["Nguồn"] for row in priced)
    times = sorted(row["Thời gian tra (giây)"] for row in rows if row["Số lần tra"])
    attempted = sum(row["Số lần tra"] for row in rows)
    coverage = 100 * len(priced) / len(rows) if rows else 0
    with_options = [row for row in rows if row["Số quy cách khác"]]
    missing_with_options = sum(row["Trạng thái"] == "Chưa tìm được giá" for row in with_options)
    lines = [
        "# Thống kê kiểm thử giá Makko", "",
        f"- Bắt đầu lúc {started.isoformat(timespec='seconds')}.",
        f"- Đọc {len(rows)} dòng, {workers} tác vụ song song.",
        f"- Có giá ở {len(priced)}/{len(rows)} dòng ({coverage:.1f}%).",
        f"- Có quy cách khác ở {len(with_options)} dòng, trong đó {missing_with_options} dòng chưa có giá cho lượng ban đầu.",
        f"- Thời gian chạy tra cứu {wall_time:.2f} giây, tính cả thời gian nạp mô hình.",
        f"- Lượt gọi bộ tra giá {attempted}, gồm {sum(row['Số lần tra'] == 2 for row in rows)} dòng phải thử lại.",
    ]
    if times:
        percentile_95 = times[math.ceil(len(times) * .95) - 1]
        lines.append(f"- Thời gian mỗi dòng, trung vị {statistics.median(times):.3f} giây, p95 {percentile_95:.3f} giây, chậm nhất {times[-1]:.3f} giây.")
    lines += ["", "## Theo trạng thái", "", "| Trạng thái | Số dòng |", "|---|---:|"]
    for status in ("Có giá", "Giá ước tính", "Chưa tìm được giá", "Lỗi tra cứu", "Đầu vào không hợp lệ"):
        lines.append(f"| {status} | {statuses[status]} |")
    lines += ["", "## Nguồn của giá được chọn", "", "| Nguồn | Số dòng |", "|---|---:|"]
    for source in ("aeon", "bhx", "coop", "emart", "lotte"):
        lines.append(f"| {source} | {sources[source]} |")
    lines += ["", "Nguồn là nơi cung cấp kết quả đầu tiên có giá hợp lệ theo thứ tự của Makko.", ""]
    (folder / "thong-ke.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, default=DIRECTORY / "danh-sach-di-cho-co-so-luong.csv")
    parser.add_argument("--workers", type=int, default=3, help="Số dòng tra song song, mặc định 3.")
    parser.add_argument("--limit", type=int, help="Chỉ kiểm tra N dòng đầu.")
    args = parser.parse_args()
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--workers và --limit cần lớn hơn 0.")
    fields, rows = read_input(args.input)
    rows = rows[:args.limit]
    started = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    start = perf_counter()
    results = asyncio.run(check_rows(rows, args.workers))
    wall_time = perf_counter() - start
    results_dir = DIRECTORY / "ket-qua"
    results_dir.mkdir(exist_ok=True)
    folder = Path(mkdtemp(prefix=started.strftime("%Y%m%d-%H%M%S-"), dir=results_dir))
    with (folder / f"{args.input.stem}-co-gia.csv").open("x", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=[*fields, *RESULT_COLUMNS])
        writer.writeheader()
        writer.writerows(results)
    write_report(folder, results, wall_time, started, args.workers)
    print(folder, flush=True)


if __name__ == "__main__":
    main()
