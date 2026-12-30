"""Build a local E5 recipe index and suggest two matches plus a different dish."""

import argparse
import json
from pathlib import Path
from random import Random
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.meal_e5 import (
    ARTIFACTS, DEFAULT_CATALOG, FULL_ARTIFACTS, MODEL_ID, MODEL_REVISION,
    catalog, checked_vectors, encode, ingredient_aliases, load_index,
    model_metadata, pantry_items, passage, present_suggestions, query_text,
)
# Shared imports for the catalog preparation and audit entry points.
from app.services.meal_e5 import ROOT as ROOT, ingredient_heading as ingredient_heading, normalize as normalize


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


def recommend(args, recipes, catalog_hash):
    vectors = checked_vectors(args, recipes, catalog_hash)
    pantry = pantry_items(args.ingredients, ingredient_aliases(recipes))
    vector = encode(args.model_dir, [query_text(args, pantry)])[0]
    result = present_suggestions(recipes, vectors @ vector, args, pantry, rng=Random(args.seed))
    print(json.dumps(result, ensure_ascii=False, indent=2))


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
    predict.add_argument('--previous-recipe-id', dest='previous_recipe_ids', action='append', default=[],
                         help='Bỏ món đã xem và các món cùng nhóm. Có thể truyền nhiều lần.')
    predict.add_argument('--seed', type=int, help='Tái lập cách luân phiên món cho cùng đầu vào.')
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
