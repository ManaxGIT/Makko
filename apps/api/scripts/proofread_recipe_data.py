"""Apply verified spelling fixes to derived recipe data, preserving source snapshots."""

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import unicodedata

DATA = Path(__file__).resolve().parents[1] / 'recipe-data'
FILES = ('recipes.jsonl', 'ranking-pilot-recipes.jsonl', 'e5-reviewed-recipes.jsonl',
         'e5-local-display-reviews.jsonl')

# The source sometimes replaced the initial m of a word with “muỗng”.
CORRUPTED_WORDS = {
    'muỗngl': 'ml', 'muỗngm': 'mm',
    'muỗnguỗng': 'muỗng', 'muỗnguông': 'muỗng', 'muỗnguong': 'muỗng',
    'muỗnguống': 'muỗng', 'muỗnguỗn': 'muỗng', 'muỗnguồng': 'muỗng',
    'muỗnguổng': 'muỗng', 'muỗnguỗnh': 'muỗng', 'muỗnguỗi': 'muỗng',
    'muỗnguongx': 'muỗng', 'muỗngỗng': 'muỗng', 'muỗnguốn': 'muỗng',
    'muỗngcf': 'muỗng cà phê',
    'muỗngiếng': 'miếng', 'muỗngiêng': 'miếng', 'muỗngiên': 'miến', 'muỗngieng': 'miếng',
    'muỗngặt': 'mặt', 'muỗngăt': 'mặt', 'muỗngàu': 'màu', 'muỗngép': 'mép',
    'muỗngúi': 'múi', 'muỗngui': 'múi', 'muỗngón': 'món', 'muỗngắm': 'mắm',
    'muỗngỗi': 'mỗi', 'muỗngớ': 'mớ', 'muỗngẻ': 'mẻ', 'muỗngôi': 'muôi',
    'muỗngình': 'mình', 'muỗngí': 'mí', 'muỗngảnh': 'mảnh', 'muỗngmcho': 'mm. Cho',
    'muỗngousse': 'mousse', 'muỗngãng': 'màng', 'muỗngảng': 'mảng', 'muỗngẩu': 'mẩu',
    'muỗngè': 'mè', 'muỗnguôi': 'muôi', 'muỗngiền': 'miền',
}
WORD = re.compile(r'\b(?:' + '|'.join(map(re.escape, CORRUPTED_WORDS)) + r')\b', re.I)
PHRASES = {
    'cho vao': 'cho vào', 'nươc măm': 'nước mắm', 'nươc loc': 'nước lọc',
    'nươc sôi': 'nước sôi', 'rưa sach': 'rửa sạch', 'rửa sach': 'rửa sạch',
    'rửa sạnh': 'rửa sạch', 'lưa nho': 'lửa nhỏ', 'nâu sôi': 'nấu sôi',
    'nâu thêm': 'nấu thêm', 'nâu chin': 'nấu chín', 'tăt lưa': 'tắt lửa',
    'trinh bay': 'trình bày', 'hành boaro': 'hành boa rô', 'hành boarô': 'hành boa rô',
    'hành poa rô': 'hành boa rô', 'hành poa-rô': 'hành boa rô',
    'cà rối': 'cà rốt', 'trộc đều': 'trộn đều', 'xào thơn': 'xào thơm',
    'phut': 'phút', 'cappuchino': 'cappuccino', 'cappucino': 'cappuccino',
    'khuây đêu': 'khuấy đều', 'cho nôi': 'cho nồi', 'tăt bêp': 'tắt bếp',
}
PHRASE = re.compile(r'\b(?:' + '|'.join(map(re.escape, PHRASES)) + r')\b', re.I)
VN_UNIT = re.compile(r'(?<=\d)\s*(gr|gram|grams|kg|g|ml|mm|cm)\b', re.I)
SPOON = re.compile(r'\b(muỗng|thìa)\s+(cafe|cà\s+fê|ca\s+phê|ca\s+phe|cf)\b', re.I)
SALT_SPOON = re.compile(r'\bmuỗnguối(?=\s+cà phê\b)', re.I)
REPEATED_MEASURE = re.compile(r'\b(muỗng cà phê)\s+uông\s+(?:cà|ca)\s+phê\b', re.I)
UNKNOWN = re.compile(r'\bmuỗng\w+\b', re.I)

# Context resolves these two terms. A global replacement could change the ingredient.
CONTEXT = {
    # The original recipe pages give the fractions without naming a unit.
    # https://monngonmoingay.com/banh-ca-khoai-tay/
    # https://monngonmoingay.com/canh-chua-bong-thien-ly/
    'vifoodrec_198': {'muỗnguối tiêu': 'muối tiêu (nguồn không ghi đơn vị)'},
    'vifoodrec_262': {'muỗnguối': 'muối (nguồn không ghi đơn vị)'},
    'vifoodrec_1927': {'Nấm kim chi xé ra từng chùm': 'Nấm kim châm xé ra từng chùm'},
    'vifoodrec_1715': {'Banh Bông Lan': 'Bánh Bông Lan'},
    'vifoodrec_2647': {'muỗngc Ryorishu': 'muỗng canh rượu sake nấu ăn (Ryorishu)'},
    'vifoodrec_3284': {'muỗnguối': 'muối (nguồn không ghi rõ đơn vị)'},
}
UNSPECIFIED_UNITS = {'vifoodrec_198': 'muối tiêu', 'vifoodrec_262': 'muối', 'vifoodrec_3284': 'muối'}

# These accent restorations apply to two locally observed source rows only.
MAM = {
    'Đâu tiên': 'Đầu tiên', 'tât ca cac nguyên liêu': 'tất cả các nguyên liệu',
    'mưc nang': 'mực nang', 'thai vây rông': 'thái vảy rồng', 'thit ba chi': 'thịt ba chỉ',
    'thai miêng mong': 'thái miếng mỏng', 'tôm su bo bơt râu dai': 'tôm sú bỏ bớt râu dài',
    'ca hu căt khoanh tron day': 'cá hú cắt khoanh tròn dày', 'lit nươc': 'lít nước',
    'măm ca linh va': 'mắm cá linh và', 'măm ca săc': 'mắm cá sặc',
    'nâu khoang': 'nấu khoảng', 'nươc': 'nước', 'rôi loc qua rây đê lây nươc dung trong':
    'rồi lọc qua rây để lấy nước dùng trong',
    'toi băm': 'tỏi băm', 'sa băm': 'sả băm', 'sa tê': 'sa tế', 'vao đao nhanh tay': 'vào đảo nhanh tay',
    'đa căt khôi vưa ăn': 'đã cắt khối vừa ăn', 'vao nôi': 'vào nồi', 'nêm vao': 'nêm vào',
    'đương trăng': 'đường trắng', 'bôt ngot': 'bột ngọt', 'hat nêm': 'hạt nêm', 'muôi': 'muối',
    'Tôm su': 'Tôm sú', 'Ca hu': 'Cá hú', 'Ca viên': 'Cá viên', 'Măm ca linh va ca săc': 'Mắm cá linh và cá sặc',
    'Bông sung': 'Bông súng', 'Keo neo': 'Kèo nèo', 'He la': 'Hẹ lá', 'Cân nươc': 'Cần nước',
    'Ca tim': 'Cà tím', 'Bông so đua': 'Bông so đũa', 'Rau muông cong': 'Rau muống cọng',
    'Rau nhut': 'Rau nhút', 'Khô qua': 'Khổ qua', 'Ơt chi thiên': 'Ớt chỉ thiên', 'Bun tươi': 'Bún tươi',
    'Ơt chi thiên 3 trai': 'Ớt chỉ thiên 3 trái', 'Ớt chỉ thiên 3 trai': 'Ớt chỉ thiên 3 trái',
    'Nâu': 'Nấu', 'rôi': 'rồi', 'sau đo': 'sau đó',
    'đê cho lâu': 'để cho lẩu', 'bêp côn vưa đun nong vưa dung': 'bếp cồn vừa đun nóng vừa dùng',
    'vai lat': 'vài lát', 'he căt khuc': 'hẹ cắt khúc', 'nồi lâu': 'nồi lẩu', 'nôi lâu': 'nồi lẩu',
    'mưc': 'mực', 'va': 'và', 'vao đun': 'vào đun', 'nhung rau cac loai': 'nhúng rau các loại',
    'cho chin': 'cho chín', 'Mon lâu ăn vơi': 'Món lẩu ăn với',
    'châm vơi nước măm ơt': 'chấm với nước mắm ớt', 'châm vơi nươc măm ơt': 'chấm với nước mắm ớt',
    'đê lam tăng thêm hương vi cua mon ăn thêm phân hâp dân hơn':
        'để làm tăng thêm hương vị của món ăn thêm phần hấp dẫn hơn',
}
CONTEXT['vifoodrec_1545'] = MAM
CONTEXT['vifoodrec_1277'] = {
    'Sơ chê': 'Sơ chế', 'Thit ba chi': 'Thịt ba chỉ', 'thịt ba chi': 'thịt ba chỉ',
    'vơi vai lat gưng khoang': 'với vài lát gừng khoảng', 'sau đo': 'sau đó',
    'vơt ra đê rao nươc rôi căt lat vưa ăn': 'vớt ra để ráo nước rồi cắt lát vừa ăn',
    'tôm the': 'tôm thẻ', 'rửa luôc chin khoang': 'rửa, luộc chín khoảng', 'Đanh tan 3 qua': 'Đánh tan 3 quả',
    'vơi': 'với', 'muôi': 'muối', 'rôi': 'rồi', 'sợi nho vưa khoang': 'sợi nhỏ vừa khoảng',
    'Hanh la trung sơ': 'Hành lá trụng sơ', 'mêm': 'mềm', 'Xêp lân lươt': 'Xếp lần lượt',
    'hung lui': 'húng lủi', 'ngo ri': 'ngò rí', 'bún la': 'bún lá', 'chông lên': 'chồng lên',
    'đa chần': 'đã chần', 'nươc châm': 'nước chấm', 'nươc nong': 'nước nóng', 'đương': 'đường',
    'vao': 'vào', 'khuây tan': 'khuấy tan', 'cho tiêp': 'cho tiếp', 'nươc côt chanh': 'nước cốt chanh',
    'toi băm': 'tỏi băm', 'ơt băm': 'ớt băm', 'va': 'và', 'la hoan thanh': 'là hoàn thành',
    'Xêp bun cuôn ra đia': 'Xếp bún cuốn ra đĩa', 'dung kem': 'dùng kèm', 'chua ngot': 'chua ngọt',
    'Khi thương thưc': 'Khi thưởng thức', 'ban se cam nhân đươc vi ngây': 'bạn sẽ cảm nhận được vị ngậy',
    'ngot tư nhiên cua thit': 'ngọt tự nhiên của thịt', 'vi bui cua trưng': 'vị bùi của trứng',
    'vi thanh mat tư cac loai rau xanh': 'vị thanh mát từ các loại rau xanh', 'châm kem': 'chấm kèm',
    'ngot ngot se khiên cho ai đa thương thưc môt lân se nhơ mai':
        'ngọt ngọt sẽ khiến cho ai đã thưởng thức một lần sẽ nhớ mãi',
    'Trưng ga 3 qua': 'Trứng gà 3 quả', 'Bun miêng/Bun la': 'Bún miếng/bún lá',
    'Hanh la': 'Hành lá', 'Xa lach': 'Xà lách', 'Chanh 1 trai': 'Chanh 1 trái', 'Ơt hiêm': 'Ớt hiểm',
}


def same_capitalization(original, replacement):
    if original[0].isupper():
        return replacement[:1].upper() + replacement[1:]
    return replacement


def expand(match, mapping, counts, name):
    old = match.group()
    counts[name] += 1
    return same_capitalization(old, mapping[old.lower()])


def clean_text(value, key, counts, *, title=False, vi=False, unit=False):
    if not isinstance(value, str):
        return value
    result = unicodedata.normalize('NFC', value)
    if result != value:
        counts['unicode_nfc'] += 1
        if title and vi:
            # Uppercase was applied to the final letter of decomposed accented words.
            result = re.sub(r'[^\W\d_]+', lambda m: m.group().capitalize()
                            if m.group()[0].isupper() and not (m.group().isupper() or m.group().istitle())
                            else m.group(), result)
    if not vi:
        return result
    for old, new in sorted(CONTEXT.get(key, {}).items(), key=lambda pair: -len(pair[0])):
        result, count = re.subn(r'(?<!\w)' + re.escape(old) + r'(?!\w)',
                               lambda m: same_capitalization(m.group(), new), result, flags=re.I)
        if count:
            counts['source_context'] += count
    result = SALT_SPOON.sub(lambda m: expand(m, {'muỗnguối': 'muỗng'}, counts, 'corrupted_muong'), result)
    result = WORD.sub(lambda m: expand(m, CORRUPTED_WORDS, counts, 'corrupted_muong'), result)
    result = PHRASE.sub(lambda m: expand(m, PHRASES, counts, 'verified_spelling'), result)
    result, count = SPOON.subn(lambda m: f'{m[1]} cà phê', result)
    if count:
        counts['spoon_spelling'] += count
    result, count = REPEATED_MEASURE.subn(r'\1', result)
    if count:
        counts['duplicate_measure_word'] += count

    def clean_unit(match):
        base = match[1].lower()
        return ' ' + ('g' if base in {'gr', 'gram', 'grams'} else base)

    def replace_unit(match):
        new = clean_unit(match)
        if new != match.group():
            counts['measurement_spelling'] += 1
        return new

    result = VN_UNIT.sub(replace_unit, result)
    if unit and result.casefold() in {'gr', 'gram', 'grams'}:
        result = 'g'
        counts['measurement_spelling'] += 1
    return result


def clean_row(row, counts):
    key = row['recipe_id']
    vi = key.startswith('vifoodrec_')
    for field in ('title', 'flavor', 'technique', 'cuisine'):
        if field in row:
            row[field] = clean_text(row[field], key, counts, title=field == 'title', vi=vi)
    if 'steps' in row:
        row['steps'] = [clean_text(text, key, counts, vi=vi) for text in row['steps']]
    for item in row.get('ingredients', []):
        for field in ('name', 'unit', 'quantity_note'):
            if field in item:
                item[field] = clean_text(item[field], key, counts, vi=vi, unit=field == 'unit')
    return row


def unresolved(row):
    if not row['recipe_id'].startswith('vifoodrec_'):
        return []
    strings = [row.get('title', ''), *row.get('steps', []), *(i.get('name', '') for i in row.get('ingredients', []))]
    return sorted({match.group().lower() for value in strings for match in UNKNOWN.finditer(value)})


def proofread(path):
    changed = scanned = 0
    counts, held, unclear_units = Counter(), [], []
    with path.open(encoding='utf-8') as source, NamedTemporaryFile(
        mode='w', encoding='utf-8', dir=path.parent, delete=False
    ) as target:
        pending = Path(target.name)
        try:
            for line in source:
                scanned += 1
                tracked = Counter()
                recipe = clean_row(json.loads(line), tracked)
                if tracked:
                    changed += 1
                    counts.update(tracked)
                    compact = not line.startswith('{"recipe_id": ')
                    kwargs = {'separators': (',', ':')} if compact else {}
                    line = json.dumps(recipe, ensure_ascii=False, **kwargs) + '\n'
                target.write(line)
                if words := unresolved(recipe):
                    held.append({'recipe_id': recipe['recipe_id'], 'tokens': words})
                if recipe['recipe_id'] in UNSPECIFIED_UNITS:
                    unclear_units.append({'recipe_id': recipe['recipe_id'],
                                          'ingredient': UNSPECIFIED_UNITS[recipe['recipe_id']]})
        except BaseException:
            target.close()
            pending.unlink(missing_ok=True)
            raise
    if changed:
        pending.chmod(path.stat().st_mode & 0o777)
        pending.replace(path)
    else:
        pending.unlink()
    return dict(scanned=scanned, changed=changed, corrections=dict(counts), unresolved=held,
                source_unit_unspecified=unclear_units)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=DATA)
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    result = {name: proofread(args.data_dir / name) for name in FILES}
    summary = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.report:
        args.report.write_text(summary, encoding='utf-8')
    print(summary, end='')


if __name__ == '__main__':
    main()
