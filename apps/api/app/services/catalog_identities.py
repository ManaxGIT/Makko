"""Reviewed generic shopping names and catalog evidence used to match them."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogIdentity:
    names: str
    categories: str
    exclude: str = ""
    fresh: bool = False

    @property
    def aliases(self) -> tuple[str, ...]:
        return tuple(self.names.split("|"))

    def accepts(self, title: str, categories: list[str]) -> bool:
        if not any(re.search(rf"\b(?:{self.categories})\b", category) for category in categories):
            return False
        if self.exclude and re.search(rf"\b(?:{self.exclude})\b", title):
            return False
        for alias in self.aliases:
            prefix, found, _ = f" {title} ".partition(f" {alias} ")
            # A known category plus a leading product name or a short brand label.
            if found and len(prefix.split()) <= 3 and not re.search(
                r"\b(?:vị|hương|sốt|xốt|bánh|kẹo|bột|nước|dầu|kem|sữa|combo|set|"
                r"giá treo|hộp đựng|khay đựng|dụng cụ|máy|viên|bông|chổi)\b", prefix,
            ):
                return True
        return False


_PRODUCE = r"rau|củ|trái cây|thực phẩm tươi sống"
_MEAT = r"thịt heo|thịt lợn|thịt|thực phẩm tươi sống"
_SEAFOOD = r"thủy hải sản|thủy sản|hải sản|cá|thực phẩm tươi sống"
_PANTRY = r"bách hóa|gia vị|thực phẩm khô|gạo|bột|đồ khô"
_DAIRY = r"bách hóa|sữa|phô mai|bơ ăn"
_DRINKS = r"bách hóa|đồ uống|thức uống|nước khoáng|nước ngọt|nước tinh khiết|nước suối"
_HOME = r"nhà cửa|đồ dùng|vệ sinh|chăm sóc nhà cửa|hóa phẩm|bách hóa"
_CARE = r"chăm sóc|răng miệng|bách hóa"


def _fresh(names: str, categories: str = _PRODUCE, exclude: str = "") -> CatalogIdentity:
    return CatalogIdentity(names, categories, exclude, fresh=True)


IDENTITIES = {
    "xà lách": _fresh("xà lách|rau xà lách", exclude="xoong|trộn"),
    "giá đỗ": _fresh("giá đỗ|giá sống|giá đậu xanh"),
    "đậu que": _fresh("đậu que|đậu cove|đậu cô ve|đỗ que"),
    "củ cải trắng": _fresh("củ cải trắng", exclude="muối"),
    "củ dền": _fresh("củ dền"),
    "nghệ tươi": _fresh("củ nghệ|nghệ tươi"),
    "hành tím": _fresh("hành tím", exclude="phi|muối"),
    "ớt tươi": _fresh("ớt tươi|ớt hiểm|ớt sừng|ớt chỉ thiên", exclude="bột|muối"),
    "nấm rơm": _fresh("nấm rơm"),
    "quýt": _fresh("quýt"),
    "dừa tươi": _fresh("dừa tươi|dừa xiêm|dừa dứa", exclude="nước dừa"),
    "nhãn": _fresh("nhãn", exclude="nhãn dán|long nhãn"),
    "chôm chôm": _fresh("chôm chôm", exclude="ngâm|nhân"),
    "sườn heo": _fresh("sườn heo|sườn non heo|sườn già heo|sườn non|sườn già", _MEAT, "bò|dê|cừu|sụn"),
    "thịt heo xay": _fresh("thịt heo xay|thịt lợn xay|heo xay|thịt heo băm|nạc heo xay", _MEAT),
    "cá thu cắt lát": _fresh("cá thu cắt lát|cá thu cắt khoanh|cá thu cắt khúc", _SEAFOOD),
    "cá nục": _fresh("cá nục", _SEAFOOD, "hộp|lon"),
    "tôm tươi": _fresh("tôm tươi|tôm sú|tôm thẻ|tôm bạc", _SEAFOOD, "viên|khô"),
    "mực tươi": _fresh("mực tươi|mực ống|mực lá|mực nang", _SEAFOOD, "viên|khô"),
    "nghêu": _fresh("nghêu|ngao", _SEAFOOD),
    "chả lụa": CatalogIdentity("chả lụa|giò lụa", "chả|giò|thực phẩm trữ mát|bách hóa", "chay|que|bì"),
    "xúc xích": CatalogIdentity("xúc xích", "xúc xích|thực phẩm trữ mát|bách hóa", "chay|phô mai que|chả cá"),
    "gạo tẻ": CatalogIdentity("gạo tẻ|gạo trắng|gạo thơm", "gạo|thực phẩm tươi sống|bách hóa", "nếp|lứt|bột|bánh"),
    "đậu xanh": CatalogIdentity("đậu xanh", "nếp đậu|gạo|đậu hạt|thực phẩm khô|bách hóa", "bánh|bột|sữa|rang|ăn liền"),
    "đậu đen": CatalogIdentity("đậu đen", "nếp đậu|gạo|đậu hạt|thực phẩm khô|bách hóa", "bánh|bột|sữa|rang|ăn liền"),
    "đậu phộng": CatalogIdentity("đậu phộng|lạc nhân", "nếp đậu|gạo|đậu hạt|thực phẩm khô|bách hóa", "rang|da cá|vị|muối|bánh|bơ|sấy|luộc|dầu|phô mai|tươi còn vỏ"),
    "bún tươi": CatalogIdentity("bún tươi", "bún|thực phẩm tươi sống|thức ăn chế biến|bách hóa", "bún khô|bún ăn liền|bún tươi sấy"),
    "bánh phở tươi": CatalogIdentity("bánh phở tươi|phở tươi", "phở|miến|thực phẩm tươi sống|bách hóa", "khô|ăn liền|sấy"),
    "miến khô": CatalogIdentity("miến khô|miến dong|miến đậu xanh", "miến|thực phẩm khô|bách hóa", "miến gà|miến ăn liền|ly|tô"),
    "mì ăn liền": CatalogIdentity("mì ăn liền|mì hảo hảo|mì omachi|mì kokomi|mì gấu đỏ|mì 3 miền", "mì gói|mì ăn liền|thực phẩm ăn liền", "ly|tô|mì chay"),
    "nui": CatalogIdentity("nui", "nui|mì|thực phẩm khô|bách hóa", "ăn liền|chiên|snack|sốt|xốt"),
    "bột mì": CatalogIdentity("bột mì", _PANTRY, "pha sẵn|bột chiên|bột mì chiên"),
    "bột năng": CatalogIdentity("bột năng|tinh bột sắn", _PANTRY),
    "bánh tráng": CatalogIdentity("bánh tráng", "bánh tráng|thực phẩm khô|bách hóa", "trộn|nướng|mắm|sa tế|muối|vị|ăn liền"),
    "cá hộp": CatalogIdentity("cá hộp|cá ngừ|cá mòi|cá nục", "cá hộp|đồ hộp|đóng hộp|thủy sản hộp", "chay|đông lạnh|tươi"),
    "dưa cải muối": CatalogIdentity("dưa cải muối|dưa cải chua|cải chua", "đồ chua|kim chi|rau củ muối|thực phẩm trữ mát", "heo|bò|cá|canh|xào|nấu"),
    "nấm hương khô": CatalogIdentity("nấm hương khô|nấm đông cô khô", "nấm|rau củ|đồ khô|bách hóa", "bột|vị|hương liệu|tẩm"),
    "tôm khô": CatalogIdentity("tôm khô", "khô sấy|thực phẩm khô|hải sản khô|bách hóa", "bột|chà bông|vị|nước mắm"),
    "muối": CatalogIdentity("muối iot|muối i ốt|muối tinh|muối sạch|muối biển", _PANTRY, "muối tắm|muối ớt|muối tiêu|muối tôm|gia vị chấm"),
    "đường": CatalogIdentity("đường trắng|đường tinh luyện|đường cát|đường sạch", _PANTRY, "đường phèn|đường ăn kiêng|đường nước|đường nâu"),
    "hạt nêm": CatalogIdentity("hạt nêm", _PANTRY, "chay|bột canh"),
    "bột ngọt": CatalogIdentity("bột ngọt|mì chính", _PANTRY),
    "nước mắm": CatalogIdentity("nước mắm", "nước mắm|nước chấm|gia vị|bách hóa", "chay|mắm nêm|pha sẵn"),
    "nước tương": CatalogIdentity("nước tương|xì dầu", "nước tương|nước chấm|gia vị|bách hóa"),
    "dầu ăn": CatalogIdentity("dầu ăn|dầu thực vật|dầu đậu nành|dầu hướng dương", "dầu ăn|dầu thực vật|gia vị|bách hóa", "dầu xả|tinh dầu|dầu gội|dầu mè"),
    "dầu hào": CatalogIdentity("dầu hào", _PANTRY, "chay"),
    "giấm": CatalogIdentity("giấm|dấm", _PANTRY + "|dầu hào", "nước uống|viên uống|giặt|lau"),
    "tương ớt": CatalogIdentity("tương ớt", "tương ớt|nước chấm|gia vị|bách hóa"),
    "sa tế": CatalogIdentity("sa tế", "sa tế|gia vị|bách hóa"),
    "nước cốt dừa": CatalogIdentity("nước cốt dừa", _PANTRY + "|đồ hộp|đóng hộp", "bột|nước dừa"),
    "sữa tươi": CatalogIdentity("sữa tươi", _DAIRY, "sữa chua|sữa bột|sữa hạt|sữa đặc|thạch|vị|hương"),
    "sữa chua": CatalogIdentity("sữa chua", _DAIRY, "uống|sấy|sữa chua khô|bánh|kem"),
    "sữa đặc": CatalogIdentity("sữa đặc", _DAIRY, "bánh|kem đánh răng|thực vật"),
    "bơ lạt": CatalogIdentity("bơ lạt|bơ nhạt|bơ không muối", _DAIRY, "thực vật|margarine|bơ đậu"),
    "phô mai": CatalogIdentity("phô mai|phô mát", _DAIRY, "que|bánh|xúc xích|sữa chua|vị|bột"),
    "cà phê": CatalogIdentity("cà phê", "cà phê|bách hóa", "lon|chai|nước|bánh|kẹo|sữa|vị|hương liệu"),
    "nước suối": CatalogIdentity("nước suối|nước tinh khiết|nước khoáng", _DRINKS, "có ga|vị|hương|nước khoáng ngọt|điện giải|bù khoáng|pocari sweat|revive|i on|ion"),
    "nước ngọt": CatalogIdentity("nước ngọt|coca cola|pepsi|sprite|7up|fanta", "nước ngọt|nước có ga|thức uống không cồn|bách hóa", "nước tăng lực|bia|siro|kẹo"),
    "giấy vệ sinh": CatalogIdentity("giấy vệ sinh", _HOME + "|giấy vệ sinh", "khăn giấy ướt"),
    "khăn giấy": CatalogIdentity("khăn giấy", _HOME + "|khăn giấy", "ướt|giấy bếp|khăn lau"),
    "khăn ướt": CatalogIdentity("khăn ướt|khăn giấy ướt", _HOME + "|khăn ướt|chăm sóc bé"),
    "màng bọc thực phẩm": CatalogIdentity("màng bọc thực phẩm", _HOME + "|màng bọc", "màng nhôm|giấy bạc"),
    "miếng rửa chén": CatalogIdentity("miếng rửa chén|miếng rửa bát", _HOME, "nước rửa|viên rửa|máy rửa"),
    "nước lau sàn": CatalogIdentity("nước lau sàn|nước lau nhà", _HOME + "|nước lau nhà|nước lau sàn", "lau kính|lau bếp|vệ sinh toilet"),
    "nước giặt": CatalogIdentity("nước giặt", _HOME + "|nước giặt|giặt xả|chăm sóc quần áo", "bột giặt|viên giặt"),
    "nước xả vải": CatalogIdentity("nước xả vải", _HOME + "|nước xả vải|giặt xả|chăm sóc quần áo", "nước giặt|viên giặt"),
    "dầu gội": CatalogIdentity("dầu gội", _CARE + "|dầu gội", "dầu xả|combo|dầu gội khô"),
    "kem đánh răng": CatalogIdentity("kem đánh răng", _CARE + "|kem đánh răng", "bàn chải|combo"),
    "bàn chải đánh răng": CatalogIdentity("bàn chải đánh răng", _CARE + "|bàn chải đánh răng", "đầu thay|đầu bàn chải|bàn chải điện|combo|trẻ em|cho bé|kids|kiddie"),
    "găng tay cao su": CatalogIdentity("găng tay cao su|bao tay cao su", _HOME + "|găng tay", "y tế|phẫu thuật|dùng một lần"),
    "pin aa": CatalogIdentity("pin aa", "pin|điện gia dụng|bách hóa", "aaa|sạc|pin cúc áo"),
}
