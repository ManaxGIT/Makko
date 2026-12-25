"""Audit normalized recipes and export qualified recipes and searchable metadata."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from recommend_meals import ARTIFACTS, ROOT, normalize

DATA = ROOT / 'apps/api/recipe-data'
RIGHTS = {
    'wikibooks': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'cookrcp01': 'https://www.data.go.kr/data/15060073/openapi.do',
}
HOSTS = {'wikibooks': 'en.wikibooks.org', 'cookrcp01': 'www.foodsafetykorea.go.kr'}
STEPS = {'cho', 'nau', 'cat', 'thai', 'tron', 'luoc', 'hap', 'xao', 'chien', 'nuong', 'rim',
         'doi', 'khuay', 'dun', 'rua', 'nhoi', 'dam', 'them', 'dat', 'gap', 'ap'}
BOILERPLATE = re.compile(r'https?://|^\s*(?:file|image|category):|\{\{|\[\[', re.I)


def read_rows(path):
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def dump_rows(path, rows):
    with path.open('w', encoding='utf-8') as stream:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False), file=stream)


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def issues_for(recipe, provider, reviewed):
    problems, warnings = [], []
    if not recipe.get('title') or not recipe.get('recipe_family'):
        problems.append('missing_identity')
    if not positive(recipe.get('servings')):
        problems.append('missing_servings')
    if not positive(recipe.get('cooking_minutes')):
        warnings.append('total_time_unavailable')
    if not recipe.get('cuisine'):
        problems.append('missing_cuisine')
    if not recipe.get('technique'):
        problems.append('missing_technique')
    if not recipe.get('flavor'):
        warnings.append('flavor_unavailable')

    ingredients = recipe.get('ingredients') or []
    steps = recipe.get('steps') or []
    if not ingredients:
        problems.append('missing_ingredients')
    if not steps or not all(isinstance(step, str) and step.strip() for step in steps):
        problems.append('missing_steps')
    elif any(BOILERPLATE.search(step) for step in steps):
        problems.append('non_cooking_markup')
    if steps and (provider != 'vifoodrec' and not reviewed
                  or any(re.search(r'[\u1100-\u11ff\uac00-\ud7a3]', step) for step in steps)
                  or not (STEPS & set(normalize(' '.join(steps)).split()))):
        problems.append('vietnamese_steps_need_review')

    ids = [item.get('id') for item in ingredients]
    if None in ids or len(ids) != len(set(ids)):
        problems.append('duplicate_or_missing_ingredient_id')
    bad_amounts = []
    for item in ingredients:
        if item.get('role') == 'optional':
            continue
        if not item.get('name') or not positive(item.get('quantity')) or not item.get('unit'):
            if (reviewed and item.get('name') and item.get('id') in {'nuoc', 'dau_an'}
                    and item.get('quantity_note')):
                warnings.append('explicit_unmeasured_preparation_item')
            else:
                bad_amounts.append(item.get('id'))
    if bad_amounts:
        problems.append('unresolved_required_quantities')
    return problems, warnings, bad_amounts


def duplicate_key(recipe):
    ingredient_names = sorted(normalize(i['name']) for i in recipe['ingredients'])
    return normalize(recipe['title']), tuple(ingredient_names), normalize(' '.join(recipe['steps']))


def search_metadata(recipe, reasons):
    return {
        'recipe_id': recipe['recipe_id'],
        'title': recipe['title'],
        'cuisine': recipe.get('cuisine'),
        'technique': recipe.get('technique'),
        'flavor': recipe.get('flavor'),
        'ingredients': [{'id': item['id'], 'name': item['name']} for item in recipe['ingredients']],
        'source': recipe.get('source'),
        'catalog_status': 'search_only',
        'audit_reasons': reasons,
    }


def run(args):
    raw = read_rows(args.catalog)
    corrections = read_rows(args.reviewed)
    by_id = {r['recipe_id']: r for r in corrections}
    if len(by_id) != len(corrections):
        raise ValueError('Bản hiệu chỉnh có mã trùng.')
    original_ids = {r['recipe_id'] for r in raw}
    if len(original_ids) != len(raw) or by_id.keys() - original_ids:
        raise ValueError('Kiểm tra mã trùng hoặc mã hiệu chỉnh ngoài kho gốc.')
    checked, qualified, searchable, seen = [], [], [], set()
    sources = Counter()
    for original in raw:
        key = original['recipe_id']
        provider = key.split('_', 1)[0]
        correction = by_id.get(key)
        recipe = correction or original
        technical, notes, unresolved = issues_for(recipe, provider, bool(correction))
        problems = technical.copy()
        hostname = urlsplit(original.get('source') or '').hostname
        if RIGHTS.get(provider) is None or hostname != HOSTS[provider]:
            problems.append('reuse_permission_unverified')
        if correction and not correction.get('review_evidence'):
            problems.append('review_evidence_missing')
        if not technical:
            sources[provider] += 1
        if not problems:
            content = duplicate_key(recipe)
            if content in seen:
                problems.append('exact_duplicate')
            else:
                seen.add(content)
                qualified.append({**recipe, 'reuse_reference': RIGHTS[provider]})
        if problems:
            searchable.append(search_metadata(recipe, problems))
        else:
            searchable.append({**qualified[-1], 'catalog_status': 'ready', 'audit_reasons': []})
        checked.append(dict(recipe_id=key, title=original['title'], provider=provider,
                            indexed=not problems, reasons=problems, notes=notes,
                            unresolved_ingredients=unresolved,
                            evidence=recipe.get('review_evidence')))
    summary = dict(scanned=len(checked), indexed=len(qualified), held=len(checked)-len(qualified),
                   searchable=len(searchable), search_only=len(searchable)-len(qualified),
                   scanned_by_source=dict(Counter(r['provider'] for r in checked)),
                   technical_screen_pass_by_source=dict(sources),
                   indexed_by_source=dict(Counter(r['provider'] for r in checked if r['indexed'])),
                   indexed_by_cuisine=dict(Counter(r['cuisine'] for r in qualified)),
                   blocking_reasons=dict(Counter(reason for r in checked for reason in r['reasons'])),
                   informational_notes=dict(Counter(note for r in checked for note in set(r['notes']))))
    args.output.mkdir(parents=True, exist_ok=True)
    dump_rows(args.output / 'audit.jsonl', checked)
    dump_rows(args.output / 'qualified-recipes.jsonl', qualified)
    dump_rows(args.output / 'all-recipes.jsonl', searchable)
    (args.output / 'audit-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2)+'\n',
                                                    encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path, default=DATA / 'recipes.jsonl')
    parser.add_argument('--reviewed', type=Path, default=DATA / 'e5-reviewed-recipes.jsonl')
    parser.add_argument('--output', type=Path, default=ARTIFACTS / 'full')
    run(parser.parse_args())


if __name__ == '__main__':
    main()
