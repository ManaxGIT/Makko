"""Local E5 encoding, recipe ranking and presentation shared by FastAPI and the CLI."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest, sha256
from heapq import nsmallest
import json
import math
from pathlib import Path
from random import Random
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CATALOG = ROOT / 'apps/api/recipe-data/ranking-pilot-recipes.jsonl'
ARTIFACTS = ROOT / 'output/meal-e5'
FULL_ARTIFACTS = ARTIFACTS / 'full'
MODEL_ID = 'intfloat/multilingual-e5-small'
MODEL_REVISION = '614241f622f53c4eeff9890bdc4f31cfecc418b3'
INDEX_VERSION = 1
DIMENSIONS = 384
SUGGESTION_POOL_SIZE = 40
SUGGESTION_COSINE_WINDOW = 0.025

ALIASES = {
    'trứng': 'trung_ga', 'đậu phụ': 'dau_hu', 'đậu hũ': 'dau_hu',
    'đậu hủ': 'dau_hu', 'tàu hũ': 'dau_hu', 'cơm nguội': 'com_chin',
    'xì dầu': 'nuoc_tuong', 'dưa chuột': 'dua_leo', 'kim chi': 'kimchi',
    'khóm': 'dua', 'thơm': 'dua', 'ngô ngọt': 'bap_my',
}
BASIC = {'muoi', 'duong', 'dau_an', 'nuoc_mam', 'tieu', 'tieu_xay'}
WESTERN_CUISINES = {'Anh', 'Ba Lan', 'Bồ Đào Nha', 'Canada', 'Đức', 'Hy Lạp', 'Mỹ',
                    'Pháp', 'Tây Ban Nha', 'Thụy Điển', 'Ý'}
CUISINES = {'Việt', 'Hàn', *WESTERN_CUISINES}
FLAVORS = ('chua ngọt', 'mặn ngọt', 'chua cay', 'mặn', 'ngọt', 'chua', 'cay')
TECHNIQUES = {
    'nấu canh': 'nấu canh', 'canh': 'nấu canh', 'nấu chè': 'nấu chè', 'chè': 'nấu chè',
    'nấu lẩu': 'nấu lẩu', 'lẩu': 'nấu lẩu', 'rán': 'chiên', 'áp chảo': 'áp chảo',
    **{name: name for name in ('chiên', 'xào', 'hấp', 'rim', 'kho', 'trộn',
                               'cuốn', 'nấu', 'hầm', 'nướng', 'ngâm', 'luộc')},
}
WET = {'nấu canh', 'nấu lẩu'}
DRY = {'chiên', 'áp chảo', 'xào', 'trộn', 'cuốn', 'hấp', 'nướng'}
MEAL_PROFILES = {
    'sáng': ('bữa sáng', 'ăn sáng', 'sáng', 'breakfast'),
    'trưa': ('bữa trưa', 'ăn trưa', 'trưa', 'lunch'),
    'tối': ('bữa tối', 'ăn tối', 'tối', 'dinner'),
    'phụ': ('bữa phụ', 'bữa xế', 'ăn xế', 'ăn nhẹ', 'ăn vặt', 'snack'),
}
MEAL_DISHES = {
    'sáng': {'cháo', 'bánh mì', 'bún nước', 'xôi', 'trứng'},
    'trưa': {'cơm', 'mì khô', 'bún nước'},
    'tối': {'canh', 'lẩu', 'món kho', 'món nướng'},
    'phụ': {'món nhẹ', 'tráng miệng', 'salad', 'đồ uống'},
}
LIGHT_DISHES = {'món nhẹ', 'tráng miệng', 'đồ uống'}
MEAL_QUERY_CONTEXT = {
    'sáng': 'món ăn sáng đủ bữa',
    'trưa': 'món chính cho bữa trưa',
    'tối': 'món chính cho bữa tối gia đình',
    'phụ': 'món ăn nhẹ cho bữa phụ',
}
NONSPICY = re.compile(r'\b(?:khong (?:an |thich |muon |dung )?|kieng |tranh )cay\b')
NONSPICY_TEXT = re.compile(r'\b(?:kh[oô]ng (?:[aă]n |th[ií]ch |mu[oố]n |d[uù]ng )?|ki[eê]ng |tr[aá]nh )cay\b', re.I)
SPICY_NAMES = ('ớt bột', 'ớt hiểm', 'ớt cay', 'sa tế', 'tương ớt', 'chili powder',
               'hot pepper', 'gochujang', '고춧가루', '청양고추', '고추장')
SEASONING_NAMES = ('muối', 'đường', 'tiêu', 'bột ngọt', 'hạt nêm', 'dầu ăn', 'dầu mè',
                   'nước mắm', 'nước tương', 'xì dầu', 'giấm', 'tỏi', 'hành tím',
                   'ớt bột', 'tương ớt', 'salt', 'sugar', 'pepper', 'soy sauce', 'fish sauce')
WEIGHT_OR_VOLUME = {'g': ('mass', 1), 'kg': ('mass', 1000), 'ml': ('volume', 1), 'l': ('volume', 1000)}
AVOID_GROUPS = (
    ('tôm', 'tép', 'mắm ruốc', 'shrimp', 'shrimps', 'prawn', 'prawns',
     '새우', '새뱅이', '토하젓', '대하'),
    ('mực', 'squid', 'cuttlefish', 'calamari', '오징어', '갑오징어', '한치'),
    ('cua', 'ghẹ', 'crab', 'crabs', '꽃게', '게살', '대게'),
    ('đậu phộng', 'đậu phụng', 'lạc', 'peanut', 'peanuts', 'groundnut', '땅콩'),
    ('mè', 'vừng', 'sesame', '참깨', '깨소금', '참기름'),
    ('đậu nành', 'đậu tương', 'soy', 'soya', 'soybean', 'soybeans', 'đậu hũ', 'đậu phụ', 'nước tương',
     'tofu', 'miso', '두부', '유부', '대두', '간장', '된장', '콩가루'),
    ('trứng', 'egg', 'eggs', 'mayonnaise', 'sốt mayo', '달걀', '계란', '마요네즈'),
    ('sữa bò', 'sữa', 'sữa chua', 'milk', 'dairy', 'kem tươi', 'phô mai', 'butter', 'cream', 'cheese',
     'yogurt', 'yoghurt', '우유', '생크림', '버터', '치즈', '유청', '요구르트', '요거트'),
    ('bột mì', 'lúa mì', 'wheat', 'wheat flour', '밀가루', '통밀'),
    ('hàu', 'dầu hào', 'oyster', 'oysters', '굴소스', '석화'),
    ('nghêu', 'ngao', 'clam', 'clams', '바지락', '백합'),
    ('thịt bò', 'bò', 'beef', '쇠고기', '소고기', '우육'),
    ('thịt heo', 'thịt lợn', 'heo', 'lợn', 'pork', '돼지고기', '돈육'),
    ('thịt gà', 'gà', 'chicken', '닭고기', '닭가슴살', '닭날개', '닭다리'),
)
PACKAGED_MIXES = ('gói gia vị', 'viên gia vị', 'hạt nêm', 'nước sốt đóng gói',
                 'nước xốt đóng gói', 'seasoning mix', 'stock cube', 'bouillon cube', '시판소스')
SECTION_NAMES = {'vo banh', 'nhan banh', 'nguyen lieu chinh', 'gia vi uop', 'chua duoi',
                 '주재료', '재료', '필수재료', '양념', '양념장', '고명', '육수'}
DESSERT_MARKERS = ('chè', 'bánh chuối', 'bánh ngọt', 'kem lạnh', 'dessert', 'pudding', 'cake',
                   'donut', 'doughnut')
TECHNIQUE_FAMILIES = {'nấu': 'nấu nước', 'nấu canh': 'nấu nước', 'nấu lẩu': 'nấu nước', 'hầm': 'nấu nước',
                      'chiên': 'chiên', 'áp chảo': 'chiên'}


@lru_cache(maxsize=65536)
def normalize(text):
    decomposed = unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
    plain = ''.join(c for c in decomposed if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', unicodedata.normalize('NFC', plain)))


def has_phrase(text, phrase):
    return f' {normalize(phrase)} ' in f' {text} '


def catalog(path):
    data = path.read_bytes()
    recipes = [json.loads(line) for line in data.decode('utf-8').splitlines() if line.strip()]
    ids = [r['recipe_id'] for r in recipes]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('Kho phải có công thức và mỗi recipe_id phải duy nhất.')
    for recipe in recipes:
        if recipe.get('catalog_status') in {'search_only', 'local_draft'}:
            continue
        if not recipe['ingredients'] or not recipe['steps']:
            raise ValueError(f'{recipe["recipe_id"]} thiếu nguyên liệu hoặc các bước nấu.')
    return recipes, sha256(data).hexdigest()


def passage(recipe):
    names = ', '.join(item['name'] for item in recipe['ingredients'])
    region = recipe.get('cuisine') or recipe.get('cuisine_hint') or 'chưa rõ'
    return (f'passage: {recipe["title"]}. Món {region}. '
            f'Cách nấu {recipe.get("technique") or "chưa rõ"}. Vị {recipe.get("flavor") or "chưa rõ"}. '
            f'Nguyên liệu {names}.')


def load_encoder(model_dir):
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True).eval()
    return tokenizer, model


def encode(model_dir, texts, *, report_progress=False):
    return encode_texts(*load_encoder(model_dir), texts, report_progress=report_progress)


def encode_texts(tokenizer, model, texts, *, report_progress=False):
    import numpy as np
    import torch
    import torch.nn.functional as F

    batches = []
    with torch.inference_mode():
        for start in range(0, len(texts), 16):
            batch = tokenizer(texts[start:start+16], padding=True, truncation=True, max_length=256,
                              return_tensors='pt')
            hidden = model(**batch).last_hidden_state
            hidden = hidden.masked_fill(~batch.attention_mask[..., None].bool(), 0.0)
            pooled = hidden.sum(dim=1) / batch.attention_mask.sum(dim=1, keepdim=True)
            batches.append(F.normalize(pooled, dim=1).numpy())
            if report_progress and (start + 16) % 512 == 0:
                print(f'Đã mã hóa {start + 16}/{len(texts)} văn bản', file=sys.stderr, flush=True)
    return np.concatenate(batches)


def model_fingerprint(model_dir):
    fingerprint = sha256()
    for file in sorted(model_dir.iterdir()):
        if file.suffix not in {'.json', '.model', '.safetensors'} or not file.is_file():
            continue
        fingerprint.update(file.name.encode())
        with file.open('rb') as stream:
            fingerprint.update(file_digest(stream, 'sha256').digest())
    return fingerprint.hexdigest()


def load_index(path):
    import numpy as np

    with np.load(path, allow_pickle=False) as stored:
        metadata = json.loads(stored['metadata'].item())
        vectors = stored['vectors']
    if vectors.shape != (len(metadata['ids']), DIMENSIONS) or not np.isfinite(vectors).all():
        raise ValueError('Chỉ mục không hợp lệ. Chạy lại lệnh index.')
    return metadata, vectors


def model_metadata(args, recipes, catalog_hash):
    if not (args.model_dir / 'model.safetensors').is_file():
        raise ValueError('Thiếu trọng số local. Chạy index --download hoặc chọn --model-dir đã tải E5.')
    return dict(version=INDEX_VERSION, model=MODEL_ID, revision=MODEL_REVISION,
                weights=model_fingerprint(args.model_dir), catalog=catalog_hash,
                ids=[r['recipe_id'] for r in recipes])


def tags(style, vocabulary):
    found = [term for term in vocabulary if has_phrase(style, term)]
    return {term for term in found if not any(term != other and has_phrase(normalize(other), term)
                                             for other in found)}


@dataclass(frozen=True)
class StylePreferences:
    cuisines: set[str]
    techniques: set[str]
    flavors: set[str]
    textures: set[str]
    exploratory: bool
    simple: bool
    nonspicy: bool


def preferences(args):
    style = normalize(args.style)
    avoided = [normalize(term) for term in re.split(r'[,;\n]+', args.avoid)]
    nonspicy = bool(NONSPICY.search(style) or any(term == 'cay' or NONSPICY.search(term) for term in avoided))
    style = NONSPICY.sub('', style)
    techniques = {TECHNIQUES[t] for t in tags(style, TECHNIQUES)}
    cuisines = tags(style, CUISINES)
    western_style = style.replace('tay ban nha', '')
    if style == 'tay' or any(has_phrase(western_style, p) for p in ('món Tây', 'kiểu Tây', 'ẩm thực Tây', 'vị Tây')):
        cuisines.update(WESTERN_CUISINES)
    if style == 'thai' or any(has_phrase(style, p) for p in ('món Thái', 'kiểu Thái', 'vị Thái', 'Thái Lan', 'lẩu Thái')):
        cuisines.add('Thái')
    textures = set()
    if any(has_phrase(style, label) for label in ('nhiều nước', 'có nước', 'món nước')):
        textures.add('nước')
    if has_phrase(style, 'món khô'):
        textures.add('khô')
    flavors = tags(style, FLAVORS)
    if nonspicy:
        flavors = {flavor for flavor in flavors if not has_phrase(normalize(flavor), 'cay')}
    return StylePreferences(cuisines, techniques, flavors, textures,
                            any(has_phrase(style, p) for p in ('thử món mới', 'thử món lạ', 'đổi vị')),
                            any(has_phrase(style, p) for p in ('đơn giản', 'ít nguyên liệu', 'ít bước', 'dễ nấu')),
                            nonspicy)


def pantry_items(value, aliases):
    items = {}
    for term in re.split(r'(?<!\d),|,(?!\d)|[;\n]', value):
        term = term.strip()
        if not term:
            continue
        quantified = re.fullmatch(r'(.+?)\s+(\d+(?:[.,]\d+)?)\s*(\D+)', term)
        if quantified:
            name, quantity, unit = quantified.groups()
            amount = (float(quantity.replace(',', '.')), normalize(unit))
        else:
            name, amount = term, (None, '')
        key = aliases.get(normalize(name), normalize(name))
        if key in items:
            raise ValueError(f'Nguyên liệu nhập trùng: {name}. Hãy gộp thành một mục.')
        items[key] = amount
    return items


def pantry_key(item, pantry):
    code = item['id']
    if code in pantry:
        return code
    name = normalize(item['name'])
    if name in pantry:
        return name
    squid = (code.startswith('muc_') or has_phrase(name, 'mực') or has_phrase(name, 'squid')
             or '오징어' in name)
    specialized = any(has_phrase(name, part) for part in ('khô mực', 'mực khô', 'ngọc mực', 'răng mực', 'dried squid'))
    if squid and 'muc' in pantry and not specialized:
        return 'muc'
    return None


def ingredient_heading(item):
    name = normalize(item['name'])
    if name in {'chua duoi', '주재료', '필수재료'}:
        return True
    return not item.get('quantity') and (name in SECTION_NAMES or name.startswith('cho phan thach '))


def avoid_phrases(avoid):
    requested = {
        term for label in avoid
        if (term := re.sub(r'^(?:khong an|khong dung|kieng|tranh|avoid|without|no)\s+', '', normalize(label)))
    }
    terms = set(requested)
    for group in AVOID_GROUPS:
        aliases = {normalize(term) for term in group}
        if requested & aliases:
            terms.update(aliases)
    # Korean ingredient names also occur inside compounds, e.g. 새우젓.
    alternatives = [r'(?<!\S)tep(?!\s+(?:toi|hanh)\b)(?!\S)' if t == 'tep'
                    else re.escape(t) if t != '대하' and re.search(r'[가-힣]', t)
                    else rf'(?<!\S){re.escape(t)}(?!\S)'
                    for t in sorted(terms)]
    return re.compile('|'.join(alternatives)) if alternatives else None


def component_names(components):
    if isinstance(components, str):
        yield components
    elif isinstance(components, dict):
        yield components.get('name', '')
        yield from component_names(components.get('components'))
    elif isinstance(components, (list, tuple)):
        for entry in components:
            yield from component_names(entry)


def contains_avoid(recipe, pattern):
    for source in (recipe, recipe.get('display_review') or {}):
        values = [source.get('title', ''), source.get('source_title', ''),
                  source.get('source_ingredients_text', ''), *source.get('steps', [])]
        for item in source.get('ingredients', []):
            values.extend((item['name'], item['id']))
            components = tuple(component_names(item.get('components')))
            values.extend(components)
            # A packaged mix with no listed composition cannot be checked against exclusions.
            if not any(components) and any(has_phrase(normalize(item['name']), label) for label in PACKAGED_MIXES):
                return True
        if any(pattern.search(normalize(value)) for value in values if isinstance(value, str)):
            return True
    return False


def compatible(recipe, cuisine, avoid, require):
    region = recipe.get('cuisine') or recipe.get('cuisine_hint')
    if cuisine and region not in cuisine:
        return False
    if require and normalize(recipe.get('technique') or '') not in require:
        return False
    if not avoid:
        return True
    if not recipe['ingredients']:
        return False
    pattern = avoid if isinstance(avoid, re.Pattern) else avoid_phrases(avoid)
    return pattern is None or not contains_avoid(recipe, pattern)


def meal_type(recipe):
    title = normalize(recipe['title'])
    if (recipe.get('course') == 'dessert' or recipe.get('technique') == 'nấu chè'
            or recipe.get('flavor') == 'ngọt' or any(has_phrase(title, t) for t in DESSERT_MARKERS)
            or any(marker in title for marker in ('다식', '푸딩', '도넛'))):
        return 'dessert'
    return 'savory'


def technique_family(recipe):
    technique = recipe.get('technique')
    return TECHNIQUE_FAMILIES.get(technique, technique)


def display_title(recipe):
    return (recipe.get('display_review') or {}).get('title', recipe['title'])


def dish_kind(recipe):
    return classify_dish(display_title(recipe), recipe.get('technique'), meal_type(recipe))


@lru_cache(maxsize=16384)
def classify_dish(title, technique, course):
    original_title = title.casefold()
    title = normalize(original_title)
    if title in {'com me', 'banh pho', 'mi soi'} or re.match(r'^(?:nuoc mau|nuoc dung|noodles for soup|chili oil)\b', title):
        return 'thành phần'
    if re.match(r'^(?:sinh to|nuoc ep|tra |ca phe|smoothie|sua chua uong|sua dau nanh)\b', title):
        return 'đồ uống'
    if course == 'dessert':
        return 'tráng miệng'
    if title.startswith(('gio chao quay', 'banh quy ')):
        return 'món nhẹ'
    if re.search(r'\b(?:cháo|porridge|congee)\b', original_title):
        return 'cháo'
    if any(has_phrase(title, term) for term in ('bánh mì', 'bánh mỳ', 'sandwich', 'toast')):
        return 'bánh mì'
    if has_phrase(title, 'xôi'):
        return 'xôi'
    if technique == 'nấu lẩu' or title.startswith('lau '):
        return 'lẩu'
    if re.search(r'\bphở\b', original_title) or any(
        has_phrase(title, term) for term in ('bún bò', 'bún riêu', 'bún măng', 'hủ tiếu', 'bánh canh', 'udon')
    ):
        if technique not in DRY and not any(has_phrase(title, term) for term in ('khô', 'xào', 'cuốn', 'chiên', 'trộn')):
            return 'bún nước'
    # Match “canh” in the original title so “cánh gà” and “cháy cạnh” stay out of soup.
    if technique == 'nấu canh' or re.search(r'\b(?:canh|súp|soup)\b|찌개', original_title):
        return 'canh'
    if re.search(r'\bcơm\b', original_title) and not has_phrase(title, 'nồi cơm điện'):
        return 'cơm'
    if any(has_phrase(title, term) for term in ('bún', 'mì', 'miến', 'pasta', 'spaghetti')):
        return 'mì khô'
    if any(has_phrase(title, term) for term in ('salad', 'gỏi')):
        return 'salad'
    if re.match(r'^(?:trứng|omelette)\b', original_title):
        return 'trứng'
    if any(has_phrase(title, term) for term in ('sữa chua', 'pancake', 'snack', 'bánh quy', 'bánh cupcake', 'trái cây')):
        return 'món nhẹ'
    if technique in {'kho', 'rim', 'hầm'}:
        return 'món kho'
    if technique == 'nướng':
        return 'món nướng'
    return None


def dish_texture(recipe, kind):
    if kind in {'cháo', 'canh', 'lẩu', 'bún nước'}:
        return 'nước'
    if kind in {'bánh mì', 'xôi', 'cơm', 'mì khô', 'salad', 'món nướng'} or recipe.get('technique') in DRY:
        return 'khô'
    return None


def meal_profile(value):
    meal = normalize(value)
    return next((profile for profile, names in MEAL_PROFILES.items()
                 if any(has_phrase(meal, name) for name in names)), None)


def is_spicy(recipe):
    title = NONSPICY_TEXT.sub('', display_title(recipe).casefold())
    if has_phrase(normalize(recipe.get('flavor') or ''), 'cay') or re.search(r'\bcay\b', title):
        return True
    for source in (recipe, recipe.get('display_review') or {}):
        for item in source.get('ingredients', ()):
            name = normalize(item['name'])
            if name == 'ot' or any(has_phrase(name, term) for term in ('ớt', *SPICY_NAMES)):
                if not has_phrase(name, 'ớt chuông'):
                    return True
    return False


def main_ingredients(recipe):
    items = [i for i in recipe['ingredients'] if i['role'] != 'optional' and i['id'] not in BASIC
             and not ingredient_heading(i) and i['id'] != 'nuoc']
    main = [i['id'] for i in items if i['role'] == 'main']
    return set(main or [i['id'] for i in items[:3]])


def select(recipes, similarities, args, pantry, *, rng: Random | None = None):
    style = preferences(args)
    meal = meal_profile(getattr(args, 'meal', ''))
    avoid = avoid_phrases(term for term in re.split(r'[,;\n]+', args.avoid)
                         if normalize(term) != 'cay' and not NONSPICY.fullmatch(normalize(term)))
    technique_aliases = {normalize(name): normalize(label) for name, label in TECHNIQUES.items()}
    require = {technique_aliases.get(name, name) for term in args.require_technique.split(',')
               if (name := normalize(term))}
    def family(i):
        return recipes[i].get('recipe_family') or normalize(recipes[i]['title'])

    def title(i):
        return normalize(display_title(recipes[i]))

    previous_ids = set(getattr(args, 'previous_recipe_ids', ()))
    previous = [i for i, recipe in enumerate(recipes) if recipe['recipe_id'] in previous_ids] if previous_ids else []
    previous_families = {family(i) for i in previous}
    previous_titles = {title(i) for i in previous}
    allowed = [i for i, r in enumerate(recipes)
               if r.get('catalog_status') != 'search_only'
               and compatible(r, style.cuisines, avoid, require)
               and (not style.nonspicy or not is_spicy(r))
               and (not previous or (family(i) not in previous_families and title(i) not in previous_titles))]

    @lru_cache(maxsize=None)
    def kind(i):
        return dish_kind(recipes[i])

    previous_kinds = {kind(i) for i in previous if kind(i) is not None}

    def texture_penalty(i):
        if not style.textures:
            return 0
        texture = dish_texture(recipes[i], kind(i))
        if texture in style.textures:
            return 0
        return 1 if texture is None else 2

    @lru_cache(maxsize=None)
    def main(i):
        return main_ingredients(recipes[i])

    @lru_cache(maxsize=None)
    def hits(i):
        return len({key for item in recipes[i]['ingredients']
                    if item['role'] != 'optional' and item['id'] not in BASIC
                    and (key := pantry_key(item, pantry)) is not None})

    def fit(i):
        recipe = recipes[i]
        return (recipe.get('technique') in style.techniques, recipe.get('flavor') in style.flavors)

    wants_sweet = 'ngọt' in style.flavors or 'nấu chè' in style.techniques

    def course_penalty(i):
        return (kind(i) == 'thành phần' or (not wants_sweet and meal != 'phụ' and kind(i) in LIGHT_DISHES
                and (meal is not None or (kind(i) == 'tráng miệng' and bool(style.techniques - {'chiên'})))))

    def meal_penalty(i):
        return bool(meal and kind(i) not in MEAL_DISHES[meal])

    def needs_translation(i):
        recipe = recipes[i]
        return (recipe.get('steps_language') not in (None, 'vi')
                and 'steps' not in (recipe.get('display_review') or {}))

    def pick(candidates, rank_key, tier):
        if rng is None:
            return min(candidates, key=rank_key)
        shortlist = nsmallest(SUGGESTION_POOL_SIZE, candidates, key=rank_key)
        best_tier = tier(shortlist[0])
        close = [i for i in shortlist if tier(i) == best_tier]
        best_similarity = max(float(similarities[i]) for i in close)
        families, titles = set(), set()
        pool, weights = [], []
        for position, i in enumerate(close, 1):
            gap = best_similarity - float(similarities[i])
            recipe_family, name = family(i), title(i)
            if gap > SUGGESTION_COSINE_WINDOW or recipe_family in families or name in titles:
                continue
            families.add(recipe_family)
            titles.add(name)
            pool.append(i)
            # Favor semantic relevance and the existing ranked order inside the same tier.
            weights.append(math.exp(-gap / SUGGESTION_COSINE_WINDOW) / math.sqrt(position))
        return rng.choices(pool, weights=weights, k=1)[0]

    @lru_cache(maxsize=None)
    def effort(i):
        if not style.simple:
            return (0, 0)
        recipe = recipes[i]
        display = recipe.get('display_review') or {}
        steps = display.get('steps', recipe.get('steps', []))
        ingredients = {item['id'] for item in display.get('ingredients', recipe['ingredients'])
                       if item['role'] not in {'optional', 'seasoning', 'garnish'}
                       and item['id'] not in BASIC | {'nuoc'} and not ingredient_heading(item)
                       and (item['role'] == 'main' or not any(has_phrase(normalize(item['name']), name)
                                                             for name in SEASONING_NAMES))}
        return (len(ingredients) or float('inf'), len(steps) or float('inf'))

    def different(i, j):
        kind_i, kind_j = kind(i), kind(j)
        method_i, method_j = technique_family(recipes[i]), technique_family(recipes[j])
        source_i, source_j = main(i), main(j)
        union = source_i | source_j
        return (bool(kind_i and kind_j and kind_i != kind_j),
                bool(method_i and method_j and method_i != method_j),
                bool(source_i and source_j and len(source_i & source_j) * 2 < len(union)))

    def match_fit(i):
        return (course_penalty(i), texture_penalty(i), -sum(fit(i)), -hits(i))

    def match_tier(i):
        # Lunch and dinner can rotate between equally relevant savory dishes.
        return (*match_fit(i), effort(i), needs_translation(i),
                meal in {'sáng', 'phụ'} and meal_penalty(i))

    def second_tier(i, anchor):
        different_kind, different_method, _ = different(i, anchor)
        return (*match_tier(i), different_kind or different_method)

    def rank(i, anchor=None):
        dish_change, method_change, ingredient_change = different(i, anchor) if anchor is not None else (False,) * 3
        return (*match_fit(i), meal_penalty(i),
                effort(i), -dish_change, kind(i) in previous_kinds, needs_translation(i),
                -(method_change + ingredient_change),
                -similarities[i], recipes[i]['recipe_id'])

    if not allowed:
        return [], 0
    first = pick(allowed, rank, match_tier)
    distinct = [i for i in allowed if family(i) != family(first) and title(i) != title(first)]
    if not distinct:
        return [('đúng ý', recipes[first], None)], len(allowed)
    second = pick(distinct, lambda i: rank(i, first), lambda i: second_tier(i, first))
    best = (first, second)

    course = 'dessert' if (wants_sweet or all(meal_type(recipes[i]) == 'dessert' for i in best)) else 'savory'
    alternatives = {}
    for i in distinct:
        candidate = recipes[i]
        if (family(i) == family(second) or title(i) == title(second)
                or ((meal != 'phụ' or wants_sweet) and meal_type(candidate) != course)):
            continue
        kinds, methods, compositions = zip(*(different(i, j) for j in best), strict=True)
        if not all(method or items for method, items in zip(methods, compositions, strict=True)):
            continue
        cuisine_from_source = bool(style.cuisines and not candidate.get('cuisine'))
        fit_tier = (course_penalty(i), texture_penalty(i), cuisine_from_source)
        change = (-sum(kinds), -sum(compositions), -sum(methods)) if style.exploratory else (-sum(kinds), -all(methods))
        novelty = (*fit_tier, meal_penalty(i),
                   needs_translation(i), effort(i), change, kind(i) in previous_kinds, -hits(i),
                   -similarities[i], candidate['recipe_id'])
        tier = (*fit_tier, meal in {'sáng', 'phụ'} and meal_penalty(i), needs_translation(i),
                effort(i), hits(i), change if style.exploratory else ())
        alternatives[i] = (novelty, tier, all(methods), all(compositions))

    if not alternatives and rng is not None and len(distinct) > 1:
        # A rotated pair can leave no valid third dish. Try the original rank before returning fewer.
        return select(recipes, similarities, args, pantry)

    result = [('đúng ý', recipes[i], None) for i in best]
    if alternatives:
        i = pick(alternatives, lambda i: alternatives[i][0], lambda i: alternatives[i][1])
        _, _, different_methods, different_ingredients = alternatives[i]
        recipe = recipes[i]
        if different_methods:
            reason = 'Đổi cách nấu so với cả hai món đầu.'
        elif different_ingredients:
            reason = 'Đổi nhóm nguyên liệu chính so với cả hai món đầu.'
        else:
            reason = 'Đổi cách nấu với một món và nhóm nguyên liệu chính với món còn lại.'
        result.append(('thử điều mới', recipe, reason))
    return result, len(allowed)


def converted(amount, source, target):
    unit = normalize(target or '')
    if unit == source:
        return amount
    a, b = WEIGHT_OR_VOLUME.get(source), WEIGHT_OR_VOLUME.get(unit)
    return amount * a[1] / b[1] if a and b and a[0] == b[0] else None


def positive_amount(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def shopping_lists(lines, pantry):
    groups = {}
    for item, line in lines:
        if item['role'] == 'optional' or item['id'] == 'nuoc':
            continue
        key = pantry_key(item, pantry)
        groups.setdefault((key or item['id'] or normalize(item['name']), item['id'] in BASIC), []).append((key, line))

    needed, review = [], []
    for (_, basic), entries in groups.items():
        key, line = entries[0]
        unit = normalize(line['unit'] or '')
        lows, highs = [], []
        for _, part in entries:
            source = normalize(part['unit'] or '')
            if not source or not unit or not positive_amount(part['quantity']):
                break
            low = converted(part['quantity'], source, unit)
            high = converted(part.get('quantity_max', part['quantity']), source, unit)
            if low is None or high is None:
                break
            lows.append(low)
            highs.append(high)
        if len(lows) != len(entries):
            review.append({**line, 'quantity': None, 'quantity_max': None,
                           'reason': 'Xác nhận định lượng hoặc đơn vị trước khi lập đơn mua.'})
            continue
        low, high = sum(lows), sum(highs)
        combined = {**line, 'quantity': round(low, 6)}
        if high > low:
            combined['quantity_max'] = round(high, 6)
        if key is None and basic:
            review.append({**combined, 'reason': 'Kiểm tra gia vị thường có trong bếp.'})
            continue
        available = 0
        if key is not None:
            stock, stock_unit = pantry[key]
            available = converted(stock, stock_unit, unit) if stock is not None else None
            if available is None or key == 'muc':
                review.append({**combined, 'reason': 'Kiểm tra loại và lượng đang có.'})
                continue
        if available < low and round(low - available, 6) > 0:
            combined['quantity'] = round(low - available, 6)
            if 'quantity_max' in combined:
                combined['quantity_max'] = round(high - available, 6)
            needed.append(combined)
        elif available < high and round(high - available, 6) > 0:
            review.append({**combined, 'quantity': None, 'quantity_max': round(high - available, 6),
                           'reason': 'Đủ cận dưới. Xác nhận lượng cần mua nếu dùng nhiều hơn.'})
    return needed, review


def present(role, recipe, reason, pantry, people):
    if display := recipe.get('display_review'):
        recipe = {**recipe, **display}
        if 'steps' in display:
            recipe['steps_language'] = 'vi'
    original = recipe.get('servings')
    scalable = people is not None and bool(original and original > 0)
    scale = people / original if scalable else 1
    lines = []
    notes = []
    if not original and recipe.get('servings_range'):
        low, high = recipe['servings_range']
        notes.append(f'Nguồn ghi khoảng {low}–{high} khẩu phần. Định lượng giữ theo nguồn.')
    elif not original:
        notes.append('Nguồn thiếu khẩu phần gốc. Định lượng được giữ theo nguồn.')
    elif scale != 1:
        notes.append('Danh sách đã đổi theo khẩu phần. Số lượng ghi trong câu hướng dẫn vẫn theo nguồn.')
    if recipe.get('cuisine_hint') and not recipe.get('cuisine'):
        notes.append('Nguồn thuộc bộ công thức Hàn. Nhãn ẩm thực riêng của món chưa được xác nhận.')
    if not recipe['steps']:
        notes.append('Nguồn thiếu các bước nấu.')
    elif recipe.get('steps_language') not in (None, 'vi'):
        notes.append('Các bước giữ ngôn ngữ nguồn vì chưa có bản dịch được rà.')
    if not recipe['ingredients']:
        notes.append('Nguồn thiếu danh sách nguyên liệu để lập đơn mua.')
    for item in recipe['ingredients']:
        if ingredient_heading(item):
            continue
        amount = item.get('quantity')
        quantity = round(amount * scale, 6) if positive_amount(amount) else None
        line = dict(name=item['name'], quantity=quantity, unit=item.get('unit'), role=item['role'])
        for field in ('quantity_note', 'quantity_evidence'):
            if item.get(field):
                line[field] = item[field]
        if quantity is not None and positive_amount(item.get('quantity_max')) and item['quantity_max'] > amount:
            line['quantity_max'] = round(item['quantity_max'] * scale, 6)
        lines.append((item, line))
    needed, review = shopping_lists(lines, pantry)
    result = dict(role=role, title=recipe['title'], recipe_id=recipe['recipe_id'], reason=reason,
                  servings=people if scalable else original, cooking_minutes=recipe.get('cooking_minutes'),
                  ingredients=[line for _, line in lines], steps=recipe['steps'], shopping=needed, check_at_home=review,
                  notes=notes, source=recipe.get('source'))
    for field in ('review_evidence', 'review_note', 'reuse_reference', 'reuse_status', 'servings_range',
                  'catalog_status', 'steps_language'):
        if field in recipe:
            result[field] = recipe[field]
    return result


def checked_vectors(args, recipes, catalog_hash):
    current = model_metadata(args, recipes, catalog_hash)
    indexed, vectors = load_index(args.index)
    if any(current[key] != indexed.get(key) for key in current):
        raise ValueError('Kho hoặc trọng số đã đổi. Chạy lại lệnh index để cập nhật.')
    return vectors


def ingredient_aliases(recipes):
    aliases = {normalize(name): item['id']
               for recipe in recipes if recipe.get('catalog_status') != 'search_only'
               for item in recipe['ingredients'] for name in (item['name'], item['id'])}
    aliases.update({normalize(name): code for name, code in ALIASES.items()})
    return aliases


def query_text(args, pantry):
    meal = args.meal.strip()
    style = NONSPICY_TEXT.sub('', args.style).strip(' ,;.')
    ingredients = f'món ăn dùng nguyên liệu {args.ingredients.strip()}' if pantry else ''
    context = MEAL_QUERY_CONTEXT.get(meal_profile(meal))
    parts = [part for part in (meal, style, ingredients, context) if part]
    return 'query: ' + ('. '.join(parts) or 'món chính cho bữa ăn gia đình')


def present_suggestions(recipes, similarities, args, pantry, *, rng: Random | None = None):
    suggestions, considered = select(recipes, similarities, args, pantry, rng=rng)
    result = [present(role, recipe, reason, pantry, args.people) for role, recipe, reason in suggestions]
    notes = [] if len(result) == 3 else ['Kho chưa có đủ lựa chọn phù hợp hoặc đủ khác biệt.']
    if len(result) < 3 and getattr(args, 'previous_recipe_ids', ()):
        notes.append('Đã loại các món vừa xem và những món cùng nhóm.')
    if args.avoid.strip():
        notes.append('Bộ lọc kiểm tra thành phần ghi trong công thức và bỏ một số gia vị trộn sẵn thiếu thành phần. '
                     'Hãy đối chiếu nhãn sản phẩm trước khi mua.')
    return {'indexed_count': len(recipes), 'candidate_count': considered, 'suggestions': result, 'notes': notes}
