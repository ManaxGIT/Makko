from decimal import Decimal

import pytest

from app.services.product_catalog import _estimated_price, _matches_product


@pytest.mark.parametrize(("name", "package", "price", "quantity", "unit", "expected"), [
    ("Ức gà phi lê đông lạnh 1kg", "1kg", 105000, 2, "kg", 210000),
    ("TH Sữa Tươi Tiệt Trùng Không Đường Hộp 1L", "1L", 41100, 1, "lít", 41100),
    ("Trứng gà tươi hộp 10 quả 600g", "Hộp 10 quả 600g", 27900, 10, "quả", 27900),
    ("Ức gà 300g", "300g", 24900, 2, "kg", None),
    ("Thùng 12 hộp sữa tươi không đường 1L", "1L", 525000, 1, "lít", None),
    ("Sữa tươi không đường hộp 1L", "950ml", 41100, 1, "lít", None),
    ("Trứng gà tươi hộp 10 quả tặng 2", "10 quả", 27900, 10, "quả", None),
])
def test_exact_package_price(name, package, price, quantity, unit, expected):
    row = dict(name=name, package_size_raw=package, price_vnd=price, price_basis="listed_package")
    assert _estimated_price(row, Decimal(quantity), unit) == expected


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
    assert _matches_product(query, name) is expected
