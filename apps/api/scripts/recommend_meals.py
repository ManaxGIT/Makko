"""Build a local E5 recipe index and suggest two matches plus a different dish."""

import argparse
from functools import lru_cache
from hashlib import file_digest, sha256
import json
import math
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
import unicodedata

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CATALOG = ROOT / 'apps/api/recipe-data/ranking-pilot-recipes.jsonl'
ARTIFACTS = ROOT / 'output/meal-e5'
FULL_ARTIFACTS = ARTIFACTS / 'full'
MODEL_ID = 'intfloat/multilingual-e5-small'
MODEL_REVISION = '614241f622f53c4eeff9890bdc4f31cfecc418b3'
INDEX_VERSION = 1
DIMENSIONS = 384

ALIASES = {
    'trứng': 'trung_ga', 'đậu phụ': 'dau_hu', 'đậu hũ': 'dau_hu',
    'đậu hủ': 'dau_hu', 'tàu hũ': 'dau_hu', 'cơm nguội': 'com_chin',
    'xì dầu': 'nuoc_tuong', 'dưa chuột': 'dua_leo', 'kim chi': 'kimchi',
    'khóm': 'dua', 'thơm': 'dua', 'ngô ngọt': 'bap_my',
}
BASIC = {'muoi', 'duong', 'dau_an', 'nuoc_mam', 'tieu', 'tieu_xay'}
CUISINES = ('Việt', 'Hàn')
FLAVORS = ('chua ngọt', 'mặn ngọt', 'chua cay', 'mặn', 'ngọt', 'chua', 'cay')
TECHNIQUES = {
    'nấu canh': 'nấu canh', 'canh': 'nấu canh', 'nấu chè': 'nấu chè', 'chè': 'nấu chè',
    'nấu lẩu': 'nấu lẩu', 'lẩu': 'nấu lẩu', 'rán': 'chiên', 'áp chảo': 'áp chảo',
    **{name: name for name in ('chiên', 'xào', 'hấp', 'rim', 'kho', 'trộn',
                               'cuốn', 'nấu', 'hầm', 'nướng', 'ngâm', 'luộc')},
}
WET = {'nấu canh', 'nấu lẩu'}
WEIGHT_OR_VOLUME = {'g': ('mass', 1), 'kg': ('mass', 1000), 'ml': ('volume', 1), 'l': ('volume', 1000)}
AVOID_GROUPS = (
    ('tôm', 'tép', 'mắm ruốc', 'shrimp', 'shrimps', 'prawn', 'prawns', '새우', '보리새우'),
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


def encode(model_dir, texts, *, report_progress=False):
    import numpy as np
    import torch
    import torch.nn.functional as F
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(min(4, torch.get_num_threads()))
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModel.from_pretrained(model_dir, local_files_only=True).eval()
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


def build_index(args, recipes, catalog_hash):
    import numpy as np

    if args.download:
        from huggingface_hub import snapshot_download

        snapshot_download(MODEL_ID, revision=MODEL_REVISION, local_dir=args.model_dir,
                          allow_patterns=['config.json', 'model.safetensors', 'tokenizer.json',
                                          'tokenizer_config.json', 'special_tokens_map.json',
                                          'sentencepiece.bpe.model'])
    metadata = model_metadata(args, recipes, catalog_hash)
    texts = [passage(r) for r in recipes]
    metadata['passages'] = texts
    reusable = {}
    if args.index.exists():
        current, vectors = load_index(args.index)
        if all(current.get(key) == metadata[key] for key in ('version', 'weights')):
            reusable = dict(zip(current['passages'], vectors, strict=True))
    to_encode = list(dict.fromkeys(text for text in texts if text not in reusable))
    if to_encode:
        reusable.update(zip(to_encode, encode(args.model_dir, to_encode, report_progress=True), strict=True))
    args.index.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=args.index.parent, delete=False) as file:
        tmp = Path(file.name)
    try:
        with tmp.open('wb') as output:
            np.savez_compressed(output, metadata=json.dumps(metadata, ensure_ascii=False),
                                vectors=np.stack([reusable[text] for text in texts]))
        tmp.replace(args.index)
    finally:
        tmp.unlink(missing_ok=True)
    print(f'{len(recipes)} công thức trong chỉ mục ({len(to_encode)} văn bản mã hóa mới)\n{args.index}')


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


def preferences(args):
    style = normalize(args.style)
    techniques = {TECHNIQUES[t] for t in tags(style, TECHNIQUES)}
    if has_phrase(style, 'có nước') or has_phrase(style, 'món nước'):
        techniques.update(WET)
    return tags(style, CUISINES), techniques, tags(style, FLAVORS)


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
    requested = {normalize(term) for term in avoid if normalize(term)}
    terms = set(requested)
    for group in AVOID_GROUPS:
        aliases = {normalize(term) for term in group}
        if requested & aliases:
            terms.update(aliases)
    # Korean ingredient names also occur inside compounds, e.g. 새우젓.
    alternatives = [r'(?<!\S)tep(?!\s+(?:toi|hanh)\b)(?!\S)' if t == 'tep'
                    else re.escape(t) if re.search(r'[가-힣]', t) else rf'(?<!\S){re.escape(t)}(?!\S)'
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


def main_ingredients(recipe):
    items = [i for i in recipe['ingredients'] if i['role'] != 'optional' and i['id'] not in BASIC
             and not ingredient_heading(i) and i['id'] != 'nuoc']
    main = [i['id'] for i in items if i['role'] == 'main']
    return set(main or [i['id'] for i in items[:3]])


def select(recipes, similarities, args, pantry):
    cuisine, techniques, flavors = preferences(args)
    avoid = avoid_phrases(re.split(r'[,;\n]+', args.avoid))
    technique_aliases = {normalize(name): normalize(label) for name, label in TECHNIQUES.items()}
    require = {technique_aliases.get(name, name) for term in args.require_technique.split(',')
               if (name := normalize(term))}
    allowed = [i for i, r in enumerate(recipes)
               if r.get('catalog_status') != 'search_only' and compatible(r, cuisine, avoid, require)]

    def family(i):
        return recipes[i].get('recipe_family') or normalize(recipes[i]['title'])

    def title(i):
        recipe = recipes[i]
        return normalize((recipe.get('display_review') or {}).get('title', recipe['title']))

    def hits(i):
        return len({key for item in recipes[i]['ingredients']
                    if item['role'] != 'optional' and item['id'] not in BASIC
                    and (key := pantry_key(item, pantry)) is not None})

    def fit(i):
        recipe = recipes[i]
        return (recipe.get('technique') in techniques, recipe.get('flavor') in flavors)

    def rank(i):
        course_penalty = (meal_type(recipes[i]) == 'dessert' and bool(techniques - {'nấu chè', 'chiên'})
                          and 'ngọt' not in flavors)
        return (course_penalty, -sum(fit(i)), -hits(i), -similarities[i], recipes[i]['recipe_id'])

    best, used_families, used_titles = [], set(), set()
    for i in sorted(allowed, key=rank):
        name = title(i)
        if family(i) not in used_families and name not in used_titles:
            best.append(i)
            used_families.add(family(i))
            used_titles.add(name)
            if len(best) == 2:
                break
    if len(best) < 2:
        return [('đúng ý', recipes[i], None) for i in best], len(allowed)

    course = 'dessert' if ('ngọt' in flavors or all(meal_type(recipes[i]) == 'dessert' for i in best)) else 'savory'
    anchor_items = [main_ingredients(recipes[i]) for i in best]
    alternatives = []
    for i in allowed:
        candidate = recipes[i]
        if (family(i) in used_families or title(i) in used_titles
                or meal_type(candidate) != course):
            continue
        methods, compositions, flavor_changes = [], [], 0
        signature = main_ingredients(candidate)
        for j, anchor in zip(best, anchor_items, strict=True):
            other = recipes[j]
            method, other_method = technique_family(candidate), technique_family(other)
            methods.append(bool(method and other_method and method != other_method))
            flavor = candidate.get('flavor')
            flavor_changes += bool(flavor and other.get('flavor') and flavor != other['flavor'])
            both = signature | anchor
            compositions.append(bool(signature and anchor and len(signature & anchor) * 2 < len(both)))
        if not all(method or items for method, items in zip(methods, compositions, strict=True)):
            continue
        needs_translation = (candidate.get('steps_language') not in (None, 'vi')
                             and 'steps' not in (candidate.get('display_review') or {}))
        cuisine_from_source = bool(cuisine and not candidate.get('cuisine'))
        novelty = (cuisine_from_source, needs_translation, -all(methods), -hits(i),
                   -(sum(methods) + flavor_changes), -sum(compositions), -similarities[i], candidate['recipe_id'])
        alternatives.append((novelty, i, all(methods), all(compositions)))

    result = [('đúng ý', recipes[i], None) for i in best]
    if alternatives:
        _, i, different_methods, different_ingredients = min(alternatives)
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


def recommend(args, recipes, catalog_hash):
    vectors = checked_vectors(args, recipes, catalog_hash)
    usable = (recipe for recipe in recipes if recipe.get('catalog_status') != 'search_only')
    aliases = {normalize(name): item['id'] for recipe in usable for item in recipe['ingredients']
               for name in (item['name'], item['id'])}
    aliases.update({normalize(name): code for name, code in ALIASES.items()})
    pantry = pantry_items(args.ingredients, aliases)
    description = args.style.strip() or (f'món ăn dùng {args.ingredients}' if pantry
                                         else args.meal.strip() or 'món chính cho bữa ăn gia đình')
    vector = encode(args.model_dir, ['query: ' + description])[0]
    suggestions, considered = select(recipes, vectors @ vector, args, pantry)
    result = [present(role, recipe, reason, pantry, args.people) for role, recipe, reason in suggestions]
    notes = [] if len(result) == 3 else ['Kho chưa có đủ lựa chọn phù hợp hoặc đủ khác biệt.']
    if args.avoid.strip():
        notes.append('Bộ lọc kiểm tra thành phần ghi trong công thức và bỏ một số gia vị trộn sẵn thiếu thành phần. '
                     'Hãy đối chiếu nhãn sản phẩm trước khi mua.')
    print(json.dumps({'indexed_count': len(recipes), 'candidate_count': considered,
                      'suggestions': result, 'notes': notes}, ensure_ascii=False, indent=2))


def search(args, recipes, catalog_hash):
    query = args.query.strip()
    if not query:
        raise ValueError('Hãy nhập một mô tả để tìm công thức.')
    vectors = checked_vectors(args, recipes, catalog_hash)
    similarities = vectors @ encode(args.model_dir, ['query: ' + query])[0]
    order = sorted(range(len(recipes)), key=lambda i: (-similarities[i], recipes[i]['recipe_id']))
    fields = ('recipe_id', 'title', 'cuisine', 'technique', 'source', 'catalog_status', 'audit_reasons')
    result = [{field: recipes[i][field] for field in fields if field in recipes[i]}
              for i in order[:args.limit]]
    print(json.dumps({'indexed_count': len(recipes), 'matches': result}, ensure_ascii=False, indent=2))


def positive_integer(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('Giá trị phải là số nguyên dương.')
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-recipes', action='store_true', help='Dùng chỉ mục tìm kiếm của toàn bộ kho')
    parser.add_argument('--catalog', type=Path)
    parser.add_argument('--model-dir', type=Path, default=ARTIFACTS / 'model')
    parser.add_argument('--index', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    build = sub.add_parser('index', help='Tạo hoặc cập nhật chỉ mục công thức')
    build.add_argument('--download', action='store_true', help='Tải trọng số E5 phiên bản đã ghim')
    predict = sub.add_parser('recommend', help='Gợi ý hai món đúng ý và một món đổi vị')
    predict.add_argument('--ingredients', default='', help='Ví dụ mực, cà chua 200 g')
    predict.add_argument('--style', default='')
    predict.add_argument('--meal', default='')
    predict.add_argument('--people', type=positive_integer)
    predict.add_argument('--avoid', default='', help='Các nguyên liệu cần tránh, ngăn cách bằng dấu phẩy')
    predict.add_argument('--require-technique', default='', help='Cách nấu bắt buộc cho cả ba món')
    discover = sub.add_parser('search', help='Tìm bản ghi và xem tình trạng rà soát')
    discover.add_argument('--query', required=True)
    discover.add_argument('--limit', type=positive_integer, default=10)
    args = parser.parse_args()
    if args.catalog is None:
        args.catalog = FULL_ARTIFACTS / 'local-recipes.jsonl' if args.all_recipes else DEFAULT_CATALOG
    if args.index is None:
        args.index = FULL_ARTIFACTS / 'all-recipes.npz' if args.all_recipes else ARTIFACTS / 'recipes.npz'
    try:
        recipes, catalog_hash = catalog(args.catalog)
        if args.action == 'index':
            build_index(args, recipes, catalog_hash)
        elif args.action == 'search':
            search(args, recipes, catalog_hash)
        else:
            recommend(args, recipes, catalog_hash)
    except ModuleNotFoundError as error:
        parser.exit(1, f'{error}. Cài bộ thư viện meal-e5 từ apps/api.\n')
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
