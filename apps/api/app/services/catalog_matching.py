"""Require evidence of product identity and preparation before pricing a listing."""

import re
import unicodedata
from dataclasses import dataclass

from app.services.catalog_identities import IDENTITIES, CatalogIdentity
from app.services.catalog_quantities import search_text


# Accents distinguish dứa from dưa/dừa, and mận from mặn.
def words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text.casefold())))


def _contains(text: str, phrase: str) -> bool:
    return f" {phrase} " in f" {text} "


_RAW_IDENTITIES = (
    ("thơm", "dứa", "khóm"), ("cà chua",), ("cà rốt",), ("rau muống",),
    ("bí đỏ", "bí ngô"), ("dưa leo", "dưa chuột"), ("dưa hấu",), ("xoài",),
    ("chuối",), ("cam",), ("ổi",), ("dâu tây",), ("thanh long",), ("bơ",), ("táo",),
    ("lê",), ("nho",), ("mận",), ("bưởi",), ("đu đủ",), ("chanh",), ("chanh dây",),
    ("bắp cải",), ("cải thìa", "cải bẹ trắng"), ("cải ngọt",), ("cải bó xôi", "rau bina"),
    ("khoai tây",), ("khoai lang",), ("hành tây",), ("hành lá",), ("tỏi",), ("cần tây",),
    ("gừng",), ("nấm kim châm",), ("nấm đùi gà",), ("đậu bắp",),
    ("sườn non", "sườn heo non"), ("ba chỉ heo", "ba rọi heo", "thịt ba chỉ", "thịt ba rọi"),
    ("nạc vai heo", "thịt heo nạc vai"), ("thịt heo", "thịt lợn"), ("thịt bò",),
    ("ức gà", "lườn gà"), ("đùi gà",), ("cánh gà",), ("trứng gà",),
    ("trứng vịt",), ("trứng cút",), ("cá hồi",), ("cá basa", "cá ba sa"),
    ("cá thu",), ("cá lóc", "cá quả"), ("tôm sú",), ("tôm thẻ",),
)
_COUNT_ONLY_IDENTITIES = frozenset({"trứng gà", "trứng vịt", "trứng cút"})
_SINGLE_WORD_DISAMBIGUATION = {
    "thơm": r"hương thơm|thơm ngon|thơm lâu|cá dứa|lá dứa|tấm thơm|thơm nấu canh",
    "lê": r"phi lê|dưa lê",
    "cam": r"cam thảo|màu cam|ruột cam",
    "bơ": r"bơ sữa|bơ đậu|bơ thực vật",
    "chanh": r"chanh dây|chanh leo|sả chanh",
}
_SEPARATE_CUT = re.compile(
    r"\b(?:đầu|lườn|xương|da|vây|bụng|đuôi|nội tạng|trứng) cá\b"
    r"|\b(?:đầu đuôi|vụn|xương vụn|thịt vụn)\b"
)
_FORM_TERMS = {
    "dried": r"say|mot nang|hai nang|kho (?:ga|ca|bo|heo|thit|tom|muc|tra)|(?:ga|ca|bo|heo|thit|tom|muc|trai cay) kho|mut|xi muoi",
    "frozen": r"dong lanh|cap dong",
    "canned": r"dong hop|ngam duong|ngam nuoc duong",
    "marinated": r"tam uop|uop|sot|xot|gia vi|bbq",
    "cooked": r"che bien san|nau chin|an lien|nuong|chien|luoc|hap|xong khoi|hun khoi|rut xuong nuong|tiem|kho to|rim|thit nguoi",
    "plant_based": r"chay|thuan chay|chay huong vi",
    "drink": r"nuoc ep|nuoc trai cay|sinh to|siro|cocktail",
    "other": r"salad|sua chua|sua bot|sua hat|thach|rau cau|banh|keo|snack|xuc xich|lap xuong|cha bong|dau goi|hat giong|tinh dau|tinh chat",
}
# Match whole tokens in the product name. In particular, “vỉ trứng” and “vị
# trứng” are different, so the flavour marker is handled with accents below.
_TITLE_FORMS = {
    form: re.compile(rf"\b(?:{tokens})\b")
    for form, tokens in _FORM_TERMS.items()
}
_CATEGORY_FORMS = {
    "dried": re.compile(r"\b(?:say|mut|kho che bien san|thit kho|hai san kho)\b"),
    "frozen": re.compile(r"\b(?:dong lanh|cap dong)\b"),
    "canned": re.compile(r"\b(?:dong hop|do hop|thit hop|trai cay hop)\b"),
    "marinated": re.compile(r"\b(?:tam uop|uop san)\b"),
    "cooked": re.compile(r"\b(?:che bien san|thuc an che bien|nau chin|an lien|thit nguoi)\b"),
    "plant_based": re.compile(r"\b(?:thuc pham chay|do chay)\b"),
    "drink": re.compile(r"\b(?:nuoc ep|nuoc trai cay|sinh to|siro|cocktail)\b"),
    "other": re.compile(r"\b(?:trang mieng|banh keo|gia vi|sua chua|do gia dung|cham soc ca nhan|hoa pham)\b"),
}
_RAW_CATEGORY = re.compile(
    r"^(?:thuc pham tuoi song|trai cay(?: (?:khac|noi dia|nhap khau|tuoi ngon.*))?|"
    r"rau cu(?: trai cay| qua)?|rau|cu qua|thit|thit heo|thit ga|thit bo|thit trung hai san|"
    r"thuy (?:hai )?san(?: tuoi(?: song)?)?|trung(?: ga| vit| cut)?|ca bien|"
    r"(?:mua )?(?:thit heo|thit bo|thit ga vit|ca hai san|thit ca trung rau|rau|rau cu cac loai|cu cac loai|"
    r"trung ga vit cut).*(?:tuoi|an toan).*)$"
)


def _title_forms(title: str) -> frozenset[str]:
    folded = search_text(title)
    forms = {form for form, pattern in _TITLE_FORMS.items() if pattern.search(folded)}
    if _contains(title, "vị"):
        forms.add("marinated")
    if re.search(r"\b(?:bột|kem|cây giống|hạt giống|hương liệu|tinh bột)\b", title):
        forms.add("other")
    return frozenset(forms)


@dataclass(frozen=True)
class ProductMatch:
    query: str
    aliases: tuple[str, ...] = ()
    forms: frozenset[str] = frozenset()
    milk_description: bool = False
    fillet: bool = False
    reviewed: CatalogIdentity | None = None

    def supports_weight_reference(self, categories: list[str]) -> bool:
        # This is called only after the listing has passed matches().
        return (
            bool(self.aliases)
            and (self.reviewed is None or self.reviewed.fresh)
            and self.aliases[0] not in _COUNT_ONLY_IDENTITIES
            and not self.forms
            and any(_RAW_CATEGORY.fullmatch(search_text(words(category))) for category in categories)
        )

    @property
    def search_queries(self) -> tuple[str, ...]:
        if not self.aliases or self.forms or self.fillet:
            return (self.query,)
        return tuple(dict.fromkeys((self.query, *self.aliases)))

    def matches(self, name: str, categories: list[str]) -> bool:
        title = words(name)
        title_forms = _title_forms(title)
        if self.reviewed:
            if not self.reviewed.accepts(title, [words(category) for category in categories]):
                return False
            if not self.reviewed.fresh:
                return True
            if title_forms or any(
                pattern.search(search_text(words(category)))
                for pattern in _CATEGORY_FORMS.values() for category in categories
            ):
                return False
            if title.startswith(("đầu cá ", "lườn cá ", "đuôi cá ", "trứng cá ")):
                return False
            return True
        if self.milk_description:
            folded = search_text(title)
            return (
                bool(re.search(r"\bsua tuoi\b.*\bkhong duong\b", folded))
                and not re.search(r"\b(?:ít đường|có đường|hương|vị)\b", title)
                and not title_forms
            )
        if not self.aliases:
            return title == words(self.query)
        if not any(_contains(title, alias) for alias in self.aliases):
            return False
        if self.fillet and not _contains(title, "phi lê"):
            return False
        if re.search(r"\b(?:hỗn hợp|mix rau củ|rau củ mix|set lẩu|gói lẩu|bộ lẩu|combo)\b", title):
            return False
        identity = self.aliases[0]
        ambiguous = _SINGLE_WORD_DISAMBIGUATION.get(identity)
        if ambiguous and re.search(rf"\b(?:{ambiguous})\b", title):
            return False
        if identity == "thơm" and not re.match(
            r"^(?:(?:trái|quả|mứt) )?(?:thơm|dứa|khóm)\b", title,
        ):
            return False
        if identity.startswith("cá ") and _SEPARATE_CUT.search(title):
            return False
        if identity in {"thịt heo", "thịt bò"} and any(
            _contains(title, cut)
            for cut in ("sườn", "ba chỉ", "ba rọi", "đùi", "vai", "gân", "đuôi", "nạm", "bắp", "thăn", "xay")
        ):
            return False
        if identity == "trứng gà" and _contains(title, "trứng gà non"):
            return False
        if identity == "sườn non" and re.search(r"\b(?:bò|cừu|dê|sụn)\b", title):
            return False
        if identity == "ức gà" and re.search(r"\b(?:nguyên xương|có xương|sụn)\b", title):
            return False
        folded_categories = [search_text(words(category)) for category in categories]
        category_forms = {
            form for form, pattern in _CATEGORY_FORMS.items()
            if any(pattern.search(category) for category in folded_categories)
        }
        forms = title_forms | category_forms
        # Broad departments can accompany a precise subcategory for the same SKU.
        if forms & {"dried", "canned", "drink"} and "other" not in title_forms:
            forms -= {"other"}
        if forms != self.forms:
            return False
        if self.forms:
            return True
        return any(_RAW_CATEGORY.fullmatch(category) for category in folded_categories) or (
            any(_contains(title, f"{alias} tươi") for alias in self.aliases)
            and not folded_categories
        )


def identify_product(query: str) -> ProductMatch:
    title = words(query)
    if reviewed := IDENTITIES.get(title):
        return ProductMatch(query, reviewed.aliases, reviewed=reviewed)
    if search_text(title) == "sua tuoi khong duong":
        return ProductMatch(query, milk_description=True)
    for aliases in _RAW_IDENTITIES:
        for alias in aliases:
            if not _contains(title, alias):
                continue
            modifiers = re.sub(rf"\b{re.escape(alias)}\b", "", title, count=1).strip()
            fillet = _contains(modifiers, "phi lê")
            modifiers = re.sub(r"\b(?:trái|quả|thịt|heo|lợn|tươi|sống|phi lê)\b", "", modifiers)
            remaining = search_text(" ".join(modifiers.split()))
            forms = _title_forms(title)
            for form in forms:
                remaining = _TITLE_FORMS[form].sub("", remaining)
            if "dried" in forms:
                remaining = re.sub(r"\b(?:deo|gion)\b", "", remaining)
            if not remaining.strip():
                if forms and (_contains(title, "tươi") or _contains(title, "sống")):
                    return ProductMatch(query)
                return ProductMatch(query, aliases, forms, fillet=fillet)
    return ProductMatch(query)
