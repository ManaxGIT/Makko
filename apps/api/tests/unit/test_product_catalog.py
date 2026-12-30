from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import ReadTimeout

from app.schemas.products import ProductSearchRequest
from app.services import product_catalog
from app.services.catalog_matching import identify_product
from app.services.product_catalog import (
    ProductCatalogService, _catalog_query, _estimated_price, _purchase_option,
)
from app.services.catalog_quantities import normalize_selling_quantity


@pytest.mark.parametrize(("query", "name", "categories", "expected"), [
    ("giá đỗ", "Giá Sống Trường An Gói 200G", ["Thực phẩm tươi sống"], True),
    ("giá đỗ", "Giá treo inox", ["Đồ dùng bếp"], False),
    ("thịt heo xay", "Thịt heo xay kg", ["Thịt heo"], True),
    ("thịt heo xay", "Thịt heo xay đông lạnh 300g", ["Thịt, hải sản đông lạnh"], False),
    ("cá hộp", "Cá Ngừ Dầu Ottogi Hộp 135G", ["Thủy sản hộp"], True),
    ("cá hộp", "Cá ngừ bò kg", ["Hải sản tươi"], False),
    ("cá thu cắt lát", "Cá Thu Cắt Khoanh Đóng Vỉ (Kg)", ["Thực phẩm tươi sống"], True),
    ("cá thu cắt lát", "Cá Thu Chay An Nhiên 500G", ["Bách hóa"], False),
    ("mì ăn liền", "Mì Kokomi Đại sườn 90g", ["Mì gói ăn liền"], True),
    ("mì ăn liền", "Mì Hảo Hảo tôm chua cay ly 67g", ["Mì ăn liền"], False),
    ("sữa tươi", "Sữa tươi Vinamilk có đường 1 lít", ["Sữa"], True),
    ("sữa tươi", "Sữa tươi thạch NuVi", ["Sữa"], False),
    ("nước mắm", "Nước mắm Knorr chai 500ml", ["Nước mắm"], True),
    ("nước mắm", "Bánh tráng vị nước mắm", ["Bách hóa"], False),
    ("đường", "Đường Trắng Nasu Gói 1Kg", ["Bách hóa"], True),
    ("đường", "Đường Phèn Biên Hòa 500g", ["Gia vị nêm"], False),
    ("pin AA", "Pin AA Choice L Vỉ 4 Viên", ["Pin"], True),
    ("pin AA", "Pin AAA Choice L Vỉ 4 Viên", ["Pin"], False),
    ("kem đánh răng", "Giá treo kem đánh răng", ["Bách hóa"], False),
    ("nước suối", "Nước khoáng i-on Pocari Sweat 900ml", ["Nước khoáng"], False),
    ("nước suối", "Nước khoáng La Vie 500ml", ["Nước khoáng"], True),
    ("bàn chải đánh răng", "Bàn chải đánh răng cho bé Oral-Clean Kiddie", ["Bàn chải đánh răng"], False),
    ("đậu phộng", "Đậu Phộng Tân Tân Phô Mai Lon 200G", ["Bách hóa"], False),
])
def test_reviewed_identity_requires_compatible_listing_and_category(query, name, categories, expected):
    assert identify_product(query).matches(name, categories) is expected


@pytest.mark.parametrize(("query", "quantity", "unit", "expected"), [
    ("2 kg ức gà", 2, "kg", "ức gà"),
    ("1 lít sữa tươi không đường", 1, "lít", "sữa tươi không đường"),
    ("10 quả trứng gà", 10, "quả", "trứng gà"),
    ("2 kg ức gà", 1, "kg", "2 kg ức gà"),
    ("Sữa tươi hộp 1 lít", 1, "lít", "Sữa tươi hộp 1 lít"),
])
def test_catalog_query_repeated_quantity(query, quantity, unit, expected):
    assert _catalog_query(ProductSearchRequest(query=query, quantity=quantity, unit=unit)) == expected


@pytest.mark.parametrize(("selling_unit", "amount", "base_unit", "price", "quantity", "unit", "expected"), [
    ("listed_unit", 1000, "g", 105000, 2, "kg", 210000),
    ("hop", 1000, "ml", 41100, 1, "lít", 41100),
    ("listed_unit", 300, "g", 24900, 2, "kg", None),
    ("hop", 1000, "ml", 41100, 1, "chai", None),
    ("loc", 720, "ml", 30000, 1.44, "lít", 60000),
    ("qua", 10, "qua", 27900, 10, "quả", 27900),
    ("goi", 4, "goi", 30000, 4, "gói", 30000),
])
def test_exact_package_price(selling_unit, amount, base_unit, price, quantity, unit, expected):
    row = dict(price_vnd=price, price_basis="listed_package", selling_quantity={
        "status": "ready",
        "selling_unit": selling_unit,
        "quantity_unit": base_unit,
        "quantity_per_selling_unit": amount,
    })
    assert _estimated_price(row, Decimal(str(quantity)), unit) == expected


def test_egg_box_uses_count_instead_of_weight():
    row = dict(source="aeon", name="TOPVALU Trứng Gà Tươi Hộp 10 Quả 600g",
               package_size_raw="Hộp 10 Quả 600g", quantity_status="ambiguous", price_vnd=27900)
    row["selling_quantity"] = normalize_selling_quantity(row)
    assert row["selling_quantity"]["selling_unit"] == "hop"
    assert row["selling_quantity"]["quantity_per_selling_unit"] == 10
    assert _estimated_price(row, Decimal(1), "hộp") == 27900
    assert _estimated_price(row, Decimal(10), "quả") == 27900
    assert _estimated_price(row, Decimal(1), "kg") is None


def test_purchase_option_only_returns_a_verified_full_selling_unit():
    row = dict(price_vnd=26500, price_basis="per_selling_unit", selling_quantity={
        "status": "ready", "selling_unit": "qua", "quantity_per_selling_unit": 1,
        "quantity_unit": "qua",
    })
    assert _estimated_price(row, Decimal(600), "g") is None
    option = _purchase_option(row, "g")
    assert option and (option.quantity, option.unit) == (1, "qua")
    assert _estimated_price(row, Decimal(1), "quả") == 26500
    row["selling_quantity"]["status"] = "conflict"
    assert _purchase_option(row, "g") is None


@pytest.mark.asyncio
async def test_search_exposes_the_pack_quantity_used_for_the_estimate(monkeypatch):
    row = dict(
        source="bhx", sku="egg", name="Trứng gà tươi hộp 10 quả", brand=None,
        category_names=[], unit="hộp", selling_unit=None, package_size_raw="Hộp 10 quả",
        price_vnd=24000, price_basis="listed_package", price_scope=None, collected_at=None,
        image_url=None, product_url=None, quantity_status=None, measure_role_status=None,
        review_flags=[], vector_similarity=0.9,
        selling_quantity={
            "status": "ready", "selling_unit": "hop", "quantity_unit": "qua",
            "quantity_per_selling_unit": 10, "review_reason": None,
        },
    )
    monkeypatch.setattr(product_catalog, "embed_texts", lambda *_: [[1.0]])
    repository = SimpleNamespace(rpc_as_service=AsyncMock(return_value=[row]))
    result = await ProductCatalogService(
        repository, SimpleNamespace(product_embedding_model="test", product_price_suggestions_enabled=True),
    ).search(ProductSearchRequest(query="Trứng gà", quantity=1, unit="hộp"))
    listing = result.model_dump(by_alias=True)["results"][0]
    assert listing["estimatedTotalVnd"] == 24000
    assert listing["sellingUnit"] == "hop"
    assert listing["quantityPerSellingUnit"] == 10
    assert listing["quantityUnit"] == "qua"


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "name", "category"), [
    ("sườn non", "Sườn non heo", "Thịt heo"),
    ("cà chua", "Cà chua", "Rau củ"),
])
async def test_search_prefers_per_kg_over_exact_packs(monkeypatch, query, name, category):
    row = dict(
        source="coop", sku="loose", name=f"{name} kg", brand=None,
        category_names=[category], unit="kg", selling_unit="kg", package_size_raw=None,
        price_vnd=300000, price_basis="per_kg", price_scope=None, collected_at=None,
        image_url=None, product_url=None, quantity_status=None, measure_role_status=None,
        review_flags=[], vector_similarity=0.9,
        selling_quantity={
            "status": "ready", "selling_unit": "kg", "quantity_unit": "g",
            "quantity_per_selling_unit": 1000, "review_reason": None,
        },
    )
    pack = dict(row, source="aeon", sku="pack", name=f"{name} 300 g", price_vnd=100000,
                price_basis="listed_package", selling_quantity={
                    "status": "ready", "selling_unit": "listed_unit", "quantity_unit": "g",
                    "quantity_per_selling_unit": 300, "review_reason": None,
                })
    monkeypatch.setattr(product_catalog, "embed_texts", lambda *_: [[1.0]])
    repository = SimpleNamespace(
        rpc_as_service=AsyncMock(return_value=[pack]),
        select_catalog_named_candidates=AsyncMock(return_value=[row]),
    )
    result = await ProductCatalogService(
        repository, SimpleNamespace(product_embedding_model="test", product_price_suggestions_enabled=True),
    ).search(ProductSearchRequest(query=query, quantity=600, unit="g"))
    listing = result.results[0]
    assert listing.estimated_total_vnd == 180000
    assert listing.purchase_option and (listing.purchase_option.quantity, listing.purchase_option.unit) == (1, "kg")
    assert listing.price_vnd == 300000
    assert result.results[1].estimated_total_vnd == 200000
    assert result.results[1].price_calculation_status == "estimated_from_pack_weight"


@pytest.mark.asyncio
async def test_search_reports_lookup_failure_when_no_price_is_available(monkeypatch):
    monkeypatch.setattr(product_catalog, "embed_texts", lambda *_: [[1.0]])
    repository = SimpleNamespace(
        rpc_as_service=AsyncMock(side_effect=[ReadTimeout("lookup"), []]),
        select_catalog_named_candidates=AsyncMock(return_value=[]),
    )
    with pytest.raises(HTTPException) as error:
        await ProductCatalogService(
            repository, SimpleNamespace(product_embedding_model="test", product_price_suggestions_enabled=True),
        ).search(ProductSearchRequest(query="sườn non", quantity=600, unit="g"))
    assert error.value.status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "name", "categories", "quantity", "status", "expected", "calculation"), [
    ("sườn non", "Sườn non heo 500 g", ["Thịt heo"], 600, "ready", 180000, "estimated_from_pack_weight"),
    ("sườn non", "Sườn non heo 500 g", ["Thịt heo"], 1000, "ready", 300000, "estimated_from_pack_weight"),
    ("sườn non", "Sườn non heo 500 g", ["Thịt heo"], 600, "conflict", None, "selling_quantity_conflict"),
    ("Bánh quy 500 g", "Bánh quy 500 g", ["Bánh quy"], 600, "ready", None, "unit_or_price_basis_not_supported"),
    ("Bánh quy 500 g", "Bánh quy 500 g", ["Bánh quy"], 1000, "ready", 300000, "calculated"),
    ("Cà chua", "Cà chua tươi", [], 600, "ready", None, "unit_or_price_basis_not_supported"),
])
async def test_price_reference_requires_verified_fresh_identity_and_pack_weight(
    monkeypatch, query, name, categories, quantity, status, expected, calculation,
):
    row = dict(
        source="lotte", sku="item", name=name, brand=None, category_names=categories,
        unit=None, selling_unit=None, package_size_raw="500 g",
        price_vnd=150000, price_basis="listed_package", price_scope=None, collected_at=None,
        image_url=None, product_url=None, quantity_status=None, measure_role_status=None,
        review_flags=[], vector_similarity=0.9,
        selling_quantity={
            "status": status, "selling_unit": "listed_unit", "quantity_unit": "g",
            "quantity_per_selling_unit": 500,
            "review_reason": "selling_quantity_conflict" if status == "conflict" else None,
        },
    )
    monkeypatch.setattr(product_catalog, "embed_texts", lambda *_: [[1.0]])
    repository = SimpleNamespace(
        rpc_as_service=AsyncMock(return_value=[row]),
        select_catalog_named_candidates=AsyncMock(return_value=[]),
    )
    response = await ProductCatalogService(
        repository, SimpleNamespace(product_embedding_model="test", product_price_suggestions_enabled=True),
    ).search(ProductSearchRequest(query=query, quantity=quantity, unit="g"))
    result = response.results[0]
    assert result.estimated_total_vnd == expected
    assert result.price_calculation_status == calculation


@pytest.mark.parametrize(("changes", "reason"), [
    ({"package_size_raw": "Hộp 950ml"}, "selling_quantity_conflict"),
    ({"name": "Thùng 12 hộp sữa 1L"}, "selling_quantity_multipack_unverified"),
    ({"name": "Bình giữ nhiệt 1L"}, "selling_quantity_measure_role_unverified"),
    ({"name": "Sữa hộp 1L tặng 2"}, "selling_quantity_variable_or_bundle"),
])
def test_normalization_does_not_price_unreliable_packs(changes, reason):
    row = dict(source="aeon", name="Sữa hộp 1L", price_vnd=41100, quantity_kind="volume_ml",
               quantity_value_base=1000, quantity_status="resolved")
    row.update(changes)
    row["selling_quantity"] = normalize_selling_quantity(row)
    assert row["selling_quantity"]["review_reason"] == reason
    assert row["selling_quantity"]["quantity_per_selling_unit"] is None
    assert _estimated_price(row, Decimal(1), "hộp") is None


def test_missing_quantity_never_falls_back_to_raw_selling_unit():
    row = dict(source="coop", name="Bánh gói", unit="Gói", price_vnd=5000)
    assert _estimated_price(row, Decimal(1), "gói") is None
    row["selling_quantity"] = normalize_selling_quantity(row)
    assert row["selling_quantity"]["review_reason"] == "selling_quantity_missing"
    assert _estimated_price(row, Decimal(1), "gói") is None


@pytest.mark.parametrize(("query", "name", "expected"), [
    ("ức gà", "Gân bò Úc kg", False),
    ("ức gà", "Salad ức gà", False),
    ("ức gà", "Ức gà phi lê CP 1kg", True),
    ("sữa tươi không đường", "TH Sữa Tươi Tiệt Trùng Không Đường Hộp 1L", True),
    ("sữa tươi không đường", "Sữa tươi có đường 1L", False),
    ("trứng gà", "Trứng gà nướng 6 quả", False),
    ("trứng gà", "Trứng gà tươi hộp 10 quả 600g", True),
])
def test_product_matches(query, name, expected):
    assert identify_product(query).matches(name, ["Thực phẩm tươi sống"]) is expected


@pytest.mark.parametrize(("query", "name", "categories", "expected"), [
    ("thơm", "Thơm sấy dẻo kg – K990", ["Bánh, kẹo, snack", "Trái cây sấy"], False),
    ("thơm", "Khóm (Thơm) 9 Phẻ 1.2kg", ["Trái Cây", "Trái Cây Khác"], True),
    ("khóm", "Dứa Đài Loan", ["Trái cây"], True),
    ("thơm", "Dưa lưới 1 kg", ["Trái cây"], False),
    ("thơm", "Dừa xiêm xanh", ["Trái cây"], False),
    ("thơm", "Cá dứa 1 nắng", ["Thủy hải sản"], False),
    ("thơm", "Thơm trái 1 quả", [], False),
    ("thơm sấy dẻo", "Thơm sấy dẻo kg – K990", ["Bánh, kẹo, snack", "Trái cây sấy"], True),
    ("thơm sấy dẻo", "Thơm trái còn vỏ", ["Trái cây"], False),
    ("sườn non", "Sườn non tẩm ướp kg", ["Thức ăn tẩm ướp"], False),
    ("sườn non", "Sườn non chay 150g", ["Thực phẩm khô"], False),
    ("sườn non", "Sườn non heo kg", ["Thịt, hải sản đông lạnh"], False),
    ("sườn non", "Sườn non bò Mỹ", ["Thịt bò"], False),
    ("sườn non", "Vĩnh Tân Sườn Non Sụn 400g", ["Thịt heo"], False),
    ("ức gà đông lạnh", "Ức gà phi lê đông lạnh C.P 1kg", ["Thịt gà"], True),
    ("ức gà phi lê", "Ức gà có xương", ["Thịt gà"], False),
    ("cà chua", "Cà chua cô đặc 210g", ["Đồ hộp"], False),
    ("cà chua", "Bột cà chua", ["Rau củ"], False),
    ("cá hồi", "Cá hồi xông khói", ["Thủy hải sản"], False),
    ("cá hồi", "Đầu Cá Hồi Cao Cấp (Kg)", ["Thực phẩm tươi sống"], False),
    ("cá hồi", "AVN Lườn Cá Hồi 300g", ["Thủy hải sản"], False),
    ("cá hồi", "Cá Hồi Na Uy Phi Lê Thân 300G", ["Thủy Sản Tươi Sống"], True),
    ("thơm", "Tấm Thơm 1Kg", ["Thực phẩm tươi sống"], False),
    ("thơm", "Tỏi Thơm Hải Dương Túi 300G", ["Thực phẩm tươi sống"], False),
    ("trứng gà", "Trứng gà vỉ 10 quả", ["Trứng"], True),
    ("trứng gà", "Trứng gà ta tiềm", ["Trứng"], False),
    ("táo", "Bánh vị táo", [], False),
    ("Nước suối Aquafina 500ml", "Nước suối Aquafina 500ml", [], True),
])
def test_identity_and_form_must_agree(query, name, categories, expected):
    assert identify_product(query).matches(name, categories) is expected


@pytest.mark.asyncio
async def test_price_suggestions_can_be_disabled_without_exposing_amounts():
    repository = SimpleNamespace(rpc_as_service=AsyncMock())
    result = await ProductCatalogService(
        repository, SimpleNamespace(product_price_suggestions_enabled=False),
    ).search(ProductSearchRequest(query="thơm", quantity=600, unit="g"))
    assert result.results == []
    repository.rpc_as_service.assert_not_awaited()
