"""Build catalog price quantities from evidence in the normalized source snapshot."""

import re
import unicodedata
from decimal import Decimal
from typing import Any


def search_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value.strip().lower().replace("đ", "d"))
    return " ".join(
        "".join(char for char in decomposed if unicodedata.category(char) != "Mn").split()
    )


UNIT_ALIASES = {
    **dict.fromkeys(("kilogram", "kilograms", "kilo", "kilos"), "kg"),
    **dict.fromkeys(("gram", "grams", "gramme", "grammes", "gam", "gr"), "g"),
    **dict.fromkeys(("liter", "litre", "lit", "liters", "litres"), "l"),
    **dict.fromkeys(("milliliter", "milliliters", "millilitre", "millilitres"), "ml"),
    "trung": "qua",
    "trai": "qua",
}
PHYSICAL_UNITS = {"kg": ("g", 1000), "g": ("g", 1), "l": ("ml", 1000), "ml": ("ml", 1)}
PACKAGES = "hop|goi|chai|lon|bich|tui|hu|tuyp|khay|vi|gio|thung|loc|bo|ly|to|binh|can|xo"
OUTER_PACKAGES = {"thung", "loc", "bo"}
PIECES = "qua|trung|trai|cai|chiec|con|mieng|vien|cuon|doi|cay|phan|bo rau|bo"
COUNT_UNITS = frozenset(PIECES.split("|")) - {"trung", "bo rau"}
NUMBER = r"\d+(?:[.,]\d+)?"
MEASURE = re.compile(rf"(?<![\w.,/-])({NUMBER})\s*(kg|gram|gam|gr|g|ml|lit|l)\b")
INNER_COUNT = re.compile(rf"(?<![\d.,])(\d+)\s*({PIECES})\b")
NAMED_PACKAGE = re.compile(rf"\b({PACKAGES})\s+({NUMBER})\s*(?:{PIECES}|kg|g|gr|gam|ml|lit|l)\b")
OUTER_PACK = re.compile(r"\b(thung|loc)\s+(\d+)\b")
VARYING = re.compile(
    r"\b(?:tang\s+\d|kem\s+\d|combo|tuy\s+chon)\b|[±~]"
    rf"|{NUMBER}\s*(?:kg|g|ml|lit|l)?\s*[-–—+/]\s*{NUMBER}\s*(?:kg|g|ml|lit|l|qua|trung)\b"
)
CAPACITY_CATEGORIES = re.compile(
    r"\b(dien gia dung|phu kien nha bep|nha cua doi song|nha cua va doi song|"
    r"nha cua - doi song|thoi trang|do choi|dung cu nha bep|do dung nha bep)\b"
)
CAPACITY_NAMES = re.compile(
    r"\b(binh giu nhiet|binh nuoc|binh dung|hop dung|may xay|noi com|"
    r"noi chien|am dun|ca dong|ly thuy tinh|chen|chao)\b"
)


def unit_key(value: str | None) -> str:
    key = "".join(char for char in search_text(value or "") if char.isalnum())
    return UNIT_ALIASES.get(key, key)


def _result(
    status: str, reason: str | None, selling_unit: str | None = None,
    amount: Decimal | None = None, quantity_unit: str | None = None,
) -> dict[str, Any]:
    return {
        "status": status,
        "review_reason": reason,
        "selling_unit": selling_unit,
        "quantity_per_selling_unit": float(amount) if amount is not None else None,
        "quantity_unit": quantity_unit,
    }


def _source_selling_unit(row: dict[str, Any], label: str) -> str | None:
    # LOTTE's internal unit can be Kg for a fixed-weight product. It isn't a price unit.
    if row["source"] == "lotte":
        return None
    match = re.fullmatch(
        rf"({PACKAGES}|{PIECES})(?:\s*\(\d+\)|\s+{NUMBER}\s*(?:{PIECES}|kg|g|ml|lit|l))?",
        label,
    )
    return unit_key(match[1]) if match else None


def _measure(match: re.Match[str]) -> tuple[str, Decimal]:
    unit, factor = PHYSICAL_UNITS[unit_key(match[2])]
    return unit, Decimal(match[1].replace(",", ".")) * factor


def normalize_selling_quantity(row: dict[str, Any]) -> dict[str, Any]:
    name, detail, label = (
        search_text(str(row.get(field) or "")) for field in ("name", "package_size_raw", "unit")
    )
    selling_unit = _source_selling_unit(row, label)
    basis, original_status = row.get("price_basis"), row.get("quantity_status")
    flags = row.get("review_flags") or []
    if original_status == "conflict" or "auxiliary_unit_price_differs" in flags:
        return _result("conflict", "selling_quantity_conflict")
    if "multiple_price_observations" in flags:
        return _result("conflict", "selling_price_multiple_observations")
    if basis in {"per_kg", "per_liter"} and row.get("measure_role_status") == "explicit_source_price_unit":
        return _result("ready", None, *(
            ("kg", Decimal(1000), "g") if basis == "per_kg" else ("l", Decimal(1000), "ml")
        ))
    if original_status == "variable" or any(VARYING.search(text) for text in (name, detail, label)):
        return _result("ambiguous", "selling_quantity_variable_or_bundle", selling_unit)
    if row.get("measure_role_status") == "not_verified_for_price_conversion":
        return _result("ambiguous", "selling_quantity_measure_role_unverified", selling_unit)

    text_fields = (name, detail, label)
    outer = {m.groups() for text in text_fields[:2] for m in OUTER_PACK.finditer(text)}
    named = {
        m[1] for text in text_fields[:2] for m in NAMED_PACKAGE.finditer(text)
        if m[1] not in {"bo", "ly", "to", "binh", "can", "xo"}
    }
    if len(outer) > 1:
        return _result("conflict", "selling_unit_conflict")
    outer_unit, outer_count = next(iter(outer), (None, None))
    if outer_unit:
        if selling_unit and selling_unit != outer_unit:
            return _result("conflict", "selling_unit_conflict")
        selling_unit = outer_unit
    elif len(named | ({selling_unit} if selling_unit else set())) > 1:
        return _result("conflict", "selling_unit_conflict")
    elif named:
        selling_unit = next(iter(named))

    kind = row.get("quantity_kind") or ""
    total = row.get("quantity_value_base")
    unit = {"mass_g": "g", "volume_ml": "ml"}.get(kind, kind.removeprefix("count_"))
    amount = Decimal(str(total)) if total is not None else None

    # Egg listings can show both count and weight. A box of 10 eggs weighing
    # 600 g contains 10 eggs, not ten bags of 600 g.
    egg_counts = {
        int(m[1]) for text in text_fields for m in INNER_COUNT.finditer(text)
        if m[2] in {"qua", "trung"}
    } if re.search(r"\btrung\s+(?:ga|vit|cut)\b", name) else set()
    if egg_counts and not outer and not re.search(r"\b(?:[2-9]|\d{2,})\s*(?:hop|vi|khay)\b", name):
        if len(egg_counts) != 1:
            return _result("conflict", "selling_quantity_conflict", selling_unit)
        unit, amount = "qua", Decimal(egg_counts.pop())
    elif original_status == "ambiguous":
        # LOTTE appends the display marker (EA) to otherwise explicit sizes.
        clean_detail = re.sub(r"\s*\(ea\)$", "", detail)
        explicit = MEASURE.fullmatch(clean_detail)
        title_sizes = {_measure(m) for m in MEASURE.finditer(name)}
        if row["source"] == "lotte" and clean_detail != detail and explicit and title_sizes == {_measure(explicit)} and not outer:
            unit, amount = _measure(explicit)
        else:
            return _result("ambiguous", "selling_quantity_ambiguous", selling_unit)

    categories = search_text(" ".join(row.get("category_names") or []))
    if unit in {"g", "ml"} and (CAPACITY_CATEGORIES.search(categories) or CAPACITY_NAMES.search(name)):
        return _result("ambiguous", "selling_quantity_measure_role_unverified", selling_unit)

    if outer_count and unit in {"g", "ml"}:
        multiplier = row.get("quantity_multiplier")
        plain_sizes = {_measure(m) for text in (label, detail) if (m := MEASURE.fullmatch(text))}
        source_count = re.fullmatch(r"(?:thung|loc)\s*\((\d+)\)", label)
        if source_count and int(source_count[1]) != int(outer_count):
            return _result("conflict", "selling_quantity_conflict", selling_unit)
        if multiplier != int(outer_count) or (plain_sizes and plain_sizes != {(unit, amount)}):
            return _result("ambiguous", "selling_quantity_multipack_unverified", selling_unit)
    elif row.get("quantity_multiplier"):
        if selling_unit not in OUTER_PACKAGES:
            return _result("ambiguous", "selling_unit_multipack_missing", selling_unit)
    elif unit in {"g", "ml"} and amount is not None:
        measures = {_measure(m) for text in text_fields for m in MEASURE.finditer(text)}
        if measures != {(unit, amount)}:
            return _result("conflict", "selling_quantity_conflict", selling_unit)
    elif amount is not None and unit in COUNT_UNITS and not outer:
        counts = {
            Decimal(m[1]) for text in text_fields for m in INNER_COUNT.finditer(text)
            if unit_key(m[2]) == unit_key(unit)
        }
        if len(counts | {amount}) > 1:
            return _result("conflict", "selling_quantity_conflict", selling_unit)

    if amount is None:
        explicit_count = INNER_COUNT.fullmatch(label)
        if explicit_count and not outer and (not selling_unit or selling_unit == unit_key(explicit_count[2])):
            selling_unit = unit_key(explicit_count[2])
            unit, amount = selling_unit, Decimal(explicit_count[1])
        elif selling_unit in COUNT_UNITS - OUTER_PACKAGES and unit_key(label) == selling_unit:
            unit, amount = selling_unit, Decimal(1)
    unit = unit_key(unit)
    if amount is None or amount <= 0 or unit not in COUNT_UNITS | {"g", "ml"}:
        return _result("missing", "selling_quantity_missing", selling_unit)
    # A known quantity can establish a fixed listing without naming its container.
    return _result("ready", None, selling_unit or "listed_unit", amount, unit)
