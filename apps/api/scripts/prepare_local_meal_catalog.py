"""Restore source-backed fields for all recipes considered in local E5 suggestions."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import re
import unicodedata

from audit_meal_catalog import DATA, dump_rows, read_rows, positive
from recommend_meals import FULL_ARTIFACTS, ingredient_heading, normalize

WIKI_SERVINGS = re.compile(r'\|\s*servings\s*=\s*([1-9]\d*)(?:\s*[-–—]\s*([1-9]\d*))?\s*(?:people|servings?|persons?)?\s*(?=\||\}\})', re.I)
WIKI_TIME = re.compile(r'\|\s*time\s*=\s*([1-9]\d*)\s*(minutes?|mins?|hours?|hrs?)\s*(?=\||\}\})', re.I)
KOREAN_YIELD = re.compile(r'^\s*[\[(]?\s*([1-9]\d*)\s*인분\s*[\])]?(?=\s|$)')
KOREAN_HEADINGS = re.compile(r'^(?:필수재료|재료|양념장|양념|육수|소스|주재료|고명)\s*[:：]?\s*')
NUMBER = r'(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:[.,]\d+)?)'
UNITS = {
    'kg':'kg', 'g':'g', 'gram':'g', 'grams':'g', 'ml':'ml', 'l':'l', 'lb':'lb', 'oz':'oz',
    'tbsp':'muỗng canh', 'tablespoons':'muỗng canh', 'tablespoon':'muỗng canh',
    'tsp':'muỗng cà phê', 'teaspoons':'muỗng cà phê', 'teaspoon':'muỗng cà phê',
    'cup':'cốc', 'cups':'cốc', 'pinches':'nhúm', 'pinch':'nhúm',
    'muỗng canh':'muỗng canh', 'muỗng cà phê':'muỗng cà phê', 'thìa canh':'muỗng canh',
    'thìa cà phê':'muỗng cà phê', 'nhúm':'nhúm', 'giọt':'giọt', 'tép':'tép',
    'quả':'quả', 'trái':'trái', 'củ':'củ', 'cây':'cây', 'cái':'cái', 'lát':'lát', 'con':'con',
}
UNIT = '|'.join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))
RANGE = rf'(?P<low>{NUMBER})(?:\s*[-–—]\s*(?P<high>{NUMBER}))?'
PREFIX = re.compile(rf'^{RANGE}\s*(?P<unit>{UNIT})\s+(?P<name>\S.+)$', re.I)
SUFFIX = re.compile(rf'^(?P<name>\S.*?)\s+{RANGE}\s*(?P<unit>{UNIT})$', re.I)
GRAMS = re.compile(rf'^\s*(?P<name>[^\d()]+?)\s*(?:\(\s*)?{RANGE}\s*(?P<unit>kg|g|ml|l)\b', re.I)
WHOLE_SHRIMP = re.compile(r'^(?P<low>\d+)\s*[-–]\s*(?P<high>\d+)\s+(?P<name>prawns|shrimp)$', re.I)
FRACTIONS = {'¼':'1/4', '½':'1/2', '¾':'3/4', '⅓':'1/3', '⅔':'2/3', '⅛':'1/8',
             '⅜':'3/8', '⅝':'5/8', '⅞':'7/8', '⅕':'1/5', '⅖':'2/5', '⅗':'3/5', '⅘':'4/5'}
KO_NAMES = {'오징어':'mực', '갑오징어':'mực nang', '두부':'đậu hũ', '팽이버섯':'nấm kim châm',
            '붉은 고추':'ớt đỏ', '고구마':'khoai lang', '콩나물':'giá đỗ tương', '김치':'kimchi',
            '쑥갓':'cải cúc', '무':'củ cải trắng', '다시마':'tảo bẹ', '대파':'hành lá',
            '멸치':'cá cơm', '물':'nước', '참기름':'dầu mè', '들깻가루':'bột tía tô Hàn Quốc',
            '감자':'khoai tây', '양파':'hành tây', '된장':'tương đậu doenjang', '달걀':'trứng gà',
            '계란':'trứng gà', '설탕':'đường', '소금':'muối', '밀가루':'bột mì', '당근':'cà rốt',
            '고춧가루':'ớt bột Hàn Quốc', '다진 마늘':'tỏi băm'}


def fraction_text(text):
    for symbol, fraction in FRACTIONS.items():
        text = text.replace(symbol, ' ' + fraction)
    return unicodedata.normalize('NFKC', text).replace('⁄', '/').strip()


def number(text):
    if '/' not in text:
        return float(text.replace(',', '.'))
    whole, *fraction = text.split()
    if not fraction:
        whole, fraction = '0', [whole]
    numerator, denominator = fraction[0].split('/')
    return float(whole) + float(numerator) / float(denominator)


def amount(match, default_unit=None):
    try:
        value = number(match['low'])
        max_value = number(match['high']) if match['high'] else value
    except (ValueError, ZeroDivisionError):
        return None
    unit = default_unit or UNITS[match['unit'].casefold()]
    if positive(value) and positive(max_value) and value <= max_value:
        return value, max_value, unit
    return None


def name_key(name):
    name = KOREAN_HEADINGS.sub('', name.strip())
    return normalize(KO_NAMES.get(name, name))


def source_amounts(text):
    matches = defaultdict(set)
    for fragment in re.split(r'(?<!\d),|,(?!\d)|[·\n;]', text or ''):
        match = GRAMS.match(fraction_text(fragment))
        if match and (quantities := amount(match)):
            matches[name_key(match['name'])].add(quantities)
    return matches


def from_vi_steps(item, steps):
    name = re.escape(item['name'].strip())
    pattern = re.compile(rf'(?<![\d./]){RANGE}\s*(?P<unit>{UNIT})\s+{name}(?!\w)', re.I)
    text = '\n'.join(fraction_text(step) for step in steps)
    if len(re.findall(rf'(?<!\w){name}(?!\w)', text, re.I)) != 1:
        return None
    matches = list(pattern.finditer(text))
    return amount(matches[0]) if len(matches) == 1 else None


def recover_item(item, korean, steps, is_vi):
    if positive(item.get('quantity')) and item.get('unit'):
        return item
    name = fraction_text(item['name'])
    match = PREFIX.fullmatch(name) or SUFFIX.fullmatch(name)
    measured = amount(match) if match else None
    origin = 'số và đơn vị ghi ngay trong tên nguyên liệu'
    if not measured and (shrimp := WHOLE_SHRIMP.fullmatch(name)):
        match, measured = shrimp, amount(shrimp, 'con')
    if not measured and korean:
        candidates = korean.get(name_key(name), set())
        if len(candidates) == 1:
            measured, origin, match = next(iter(candidates)), 'cột nguyên liệu COOKRCP01', None
    if not measured and is_vi:
        measured, origin, match = from_vi_steps(item, steps), 'định lượng ghi trong bước nấu gốc', None
    if not measured:
        return item
    value, ceiling, unit = measured
    result = dict(item, quantity=value, unit=unit, quantity_evidence=origin)
    if match:
        result['name'] = match['name']
    if value != ceiling:
        result.update(quantity_max=ceiling, quantity_note='Nguồn ghi một khoảng. Lượng mua dùng cận dưới để tham khảo.')
    return result


def add_source_fields(recipe, provider, korean, wikitext):
    updates = {}
    if korean:
        if not recipe.get('servings') and (yield_match := KOREAN_YIELD.match(korean.get('RCP_PARTS_DTLS',''))):
            updates.update(servings=int(yield_match[1]), servings_evidence='khẩu phần ghi trong cột nguyên liệu COOKRCP01')
        if not recipe.get('cuisine'):
            updates['cuisine_hint'] = 'Hàn'
        if korean.get('RCP_PAT2') == '국&찌개' and recipe.get('technique') != 'nấu canh':
            updates['technique'] = 'nấu canh'
            updates['technique_evidence'] = 'phân nhóm canh và món hầm của COOKRCP01'
    if wikitext:
        if not recipe.get('servings') and (yield_match := WIKI_SERVINGS.search(wikitext)):
            low, high = int(yield_match[1]), yield_match[2]
            if high and int(high) >= low and int(high) != low:
                updates['servings_range'] = [low, int(high)]
            elif not high or int(high) == low:
                updates['servings'] = low
            if 'servings_range' in updates or 'servings' in updates:
                updates['servings_evidence'] = 'khẩu phần trong mẫu Wikibooks'
        if not recipe.get('cooking_minutes') and (time := WIKI_TIME.search(wikitext)):
            minutes = int(time[1]) * (60 if time[2].lower().startswith(('h', 'hr')) else 1)
            updates.update(cooking_minutes=minutes, cooking_time_evidence='thời gian trong mẫu Wikibooks')
    return updates


def wiki_sources(path):
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            entry = json.loads(line)
            revisions = entry.get('revisions') or []
            if revisions:
                yield f'wikibooks_{entry["pageid"]}', revisions[0].get('slots', {}).get('main', {}).get('content', '')


def prepare(args):
    primary = read_rows(args.catalog)
    enriched_before = {r['recipe_id']: r for r in read_rows(args.pilot)}
    reviewed = {r['recipe_id']: r for r in read_rows(args.reviewed)}
    reasons = {r['recipe_id']: r for r in read_rows(args.audit)}
    korean_raw = {f'cookrcp01_{r["RCP_SEQ"]}': r for r in read_rows(args.korean)}
    wiki = dict(wiki_sources(args.wikibooks))
    overrides = {r['recipe_id']: r for r in read_rows(args.display_reviews)} if args.display_reviews.exists() else {}
    if (enriched_before.keys() | reviewed.keys() | overrides.keys()) - {r['recipe_id'] for r in primary}:
        raise ValueError('Bản hiệu chỉnh chứa mã ngoài kho gốc.')
    if reasons.keys() != {r['recipe_id'] for r in primary}:
        raise ValueError('Báo cáo rà không cùng mã với kho. Chạy lại audit_meal_catalog.py.')

    outputs, statistics = [], Counter()
    for row in primary:
        key = row['recipe_id']
        provider = key.split('_', 1)[0]
        earlier = reviewed.get(key) or enriched_before.get(key)
        recipe = dict(earlier or row)
        for field in ('servings', 'cooking_minutes', 'cuisine', 'technique', 'flavor'):
            if recipe.get(field) is None and row.get(field) is not None:
                recipe[field] = row[field]
        verified = reasons[key]['indexed']
        raw_ko = korean_raw.get(key)
        updates = add_source_fields(recipe, provider, raw_ko, wiki.get(key))
        statistics.update(updates.keys() & {'servings','servings_range','cooking_minutes','cuisine_hint','technique'})
        recipe.update(updates)
        localized = provider == 'vifoodrec' or earlier is not None or bool(raw_ko and raw_ko.get('RECIPE_TEXT_LANGUAGE') == 'vi')
        amounts = source_amounts(raw_ko.get('RCP_PARTS_DTLS','')) if raw_ko else {}
        recipe['ingredients'] = [recover_item(i, amounts, recipe['steps'], localized)
                                 for i in recipe['ingredients'] if not ingredient_heading(i)]
        statistics['ingredient_quantities'] += sum('quantity_evidence' in i for i in recipe['ingredients'])
        recipe.update(catalog_status='ready' if verified else 'local_draft', audit_reasons=reasons[key]['reasons'],
                      steps_language='vi' if localized else ('ko' if raw_ko else 'en'))
        if 'reuse_permission_unverified' in recipe['audit_reasons']:
            recipe['reuse_status'] = 'Chưa xác nhận quyền tái phân phối. Đây là gợi ý thử trên máy.'
        if raw_ko:
            recipe['source_title'] = raw_ko.get('RCP_NM')
            recipe['source_ingredients_text'] = raw_ko.get('RCP_PARTS_DTLS')
        if provider == 'vifoodrec' and normalize(recipe['title']).startswith('lau thai '):
            recipe['cuisine'] = 'Thái'
        if key in overrides:
            override = overrides[key]
            for field in ('cuisine', 'technique', 'flavor', 'course'):
                if field in override:
                    recipe[field] = override[field]
            if 'cuisine' in override:
                recipe.pop('cuisine_hint', None)
            if any(field in override for field in ('title', 'ingredients', 'steps')):
                recipe['display_review'] = override
        outputs.append(recipe)
    args.output.mkdir(parents=True, exist_ok=True)
    dump_rows(args.output / 'local-recipes.jsonl', outputs)
    summary = {
        'total': len(outputs), 'local_suggestion_candidates': len(outputs),
        'previously_reviewed': sum(r['catalog_status'] == 'ready' for r in outputs),
        'restored': dict(statistics), 'display_reviews': len(overrides),
        'remaining': dict(
            no_exact_servings=sum(not r.get('servings') for r in outputs),
            missing_steps=sum(not r['steps'] for r in outputs),
            missing_ingredients=sum(not r['ingredients'] for r in outputs),
            steps_not_in_vietnamese=sum(r['steps_language'] != 'vi' and 'steps' not in r.get('display_review', {})
                                        for r in outputs),
            unmeasured_required_ingredients=sum(not positive(i.get('quantity')) or not i.get('unit')
                                                for r in outputs for i in r['ingredients'] if i['role'] != 'optional'),
        ),
    }
    stats = json.dumps(summary, ensure_ascii=False, indent=2)+'\n'
    (args.output / 'local-preparation.json').write_text(stats, encoding='utf-8')
    print(stats, end='')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=DATA / 'recipes.jsonl')
    parser.add_argument('--pilot', type=Path, default=DATA / 'ranking-pilot-recipes.jsonl')
    parser.add_argument('--reviewed', type=Path, default=DATA / 'e5-reviewed-recipes.jsonl')
    parser.add_argument('--audit', type=Path, default=FULL_ARTIFACTS / 'audit.jsonl')
    parser.add_argument('--korean', type=Path, default=DATA / 'raw/cookrcp01.recipes.jsonl')
    parser.add_argument('--wikibooks', type=Path, default=DATA / 'raw/wikibooks.recipes.jsonl.gz')
    parser.add_argument('--display-reviews', type=Path, default=DATA / 'e5-local-display-reviews.jsonl')
    parser.add_argument('--output', type=Path, default=FULL_ARTIFACTS)
    prepare(parser.parse_args())


if __name__ == '__main__':
    main()
