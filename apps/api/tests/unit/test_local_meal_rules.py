from argparse import Namespace
from random import Random

import pytest

from app.services import meal_e5 as e5


def recipe(recipe_id, ingredient, *, cuisine='Hàn', technique='hấp', flavor='mặn', **fields):
    return {
        'recipe_id': recipe_id,
        'title': recipe_id,
        'cuisine': cuisine,
        'technique': technique,
        'flavor': flavor,
        'ingredients': [{'name': ingredient, 'id': e5.normalize(ingredient), 'role': 'main'}],
        **fields,
    }


@pytest.mark.parametrize('avoid', ['tôm', 'shrimp', '새우'])
def test_restrictions_apply_to_all_positions_and_can_return_two(avoid):
    grains = recipe('rice', 'gạo')
    seafood = recipe('fish', 'cá')
    shrimp = recipe('shrimp-paste', 'rau', source_ingredients_text='새우젓')
    mixed = recipe('mixed', 'gói gia vị lẩu')
    wrong_cuisine = recipe('local', 'đậu', cuisine='Việt')
    wrong_method = recipe('fried', 'khoai', technique='chiên')
    recipes = [shrimp, mixed, wrong_cuisine, wrong_method, grains, seafood]
    args = Namespace(style='kiểu Hàn', avoid=avoid, require_technique=' HAP ')

    result, count = e5.select(recipes, [6, 5, 4, 3, 2, 1], args, {})

    assert count == 2
    assert [(role, row['recipe_id']) for role, row, _ in result] == [
        ('đúng ý', 'rice'), ('đúng ý', 'fish'),
    ]


def test_exclusion_reads_nested_components_without_blocking_a_known_mix():
    mixed = recipe('mixed', 'gói gia vị')
    item = mixed['ingredients'][0]
    item['components'] = [{'name': 'xốt', 'components': ['fermented shrimp paste']}, 'ớt']
    assert not e5.compatible(mixed, set(), ['tôm'], set())
    item['components'] = ['ớt', 'tỏi']
    assert e5.compatible(mixed, set(), ['tôm'], set())


@pytest.mark.parametrize('name', ['새뱅이', '토하젓', '대하(3마리)'])
def test_vietnamese_avoid_phrase_catches_regional_korean_shrimp_names(name):
    candidate = recipe('korean', 'rau', source_ingredients_text=name)
    assert not e5.compatible(candidate, set(), ['không ăn tôm'], set())
    candidate['source_ingredients_text'] = '최대한 얇게 썬다'
    assert e5.compatible(candidate, set(), ['không ăn tôm'], set())


def test_novelty_requires_more_than_a_flavor_change_and_suppresses_display_duplicates():
    first = recipe('first', 'mực')
    second = recipe('second', 'mực')
    duplicate = recipe('translated', 'mực', display_review={'title': first['title']})
    flavor_only = recipe('flavor', 'mực', flavor='cay')
    different = recipe('different', 'đậu hũ', technique='nấu canh')
    args = Namespace(style='món Hàn hấp mặn', avoid='', require_technique='')

    result, _ = e5.select([first, duplicate, second, flavor_only, different],
                          [5, 4, 3, 2, 1], args, {'muc': (None, '')})

    assert [row['recipe_id'] for _, row, _ in result] == ['first', 'second', 'different']
    assert result[2][0] == 'thử điều mới'


def test_buying_more_ingredients_does_not_change_ranking():
    first = recipe('first', 'mực')
    first['ingredients'] += [
        {'id': f'extra_{index}', 'name': f'Nguyên liệu {index}', 'role': 'required'}
        for index in range(20)
    ]
    second = recipe('second', 'đậu hũ')
    args = Namespace(style='', avoid='', require_technique='')

    for pantry in ({}, {'muc': (None, '')}):
        result, _ = e5.select([first, second], [2, 1], args, pantry)
        assert [row['recipe_id'] for _, row, _ in result] == ['first', 'second']


def test_nearby_methods_and_foreign_dessert_do_not_supply_novelty_for_soup():
    first = recipe('first', 'gà', technique='nấu canh')
    second = recipe('second', 'gà', technique='nấu lẩu')
    same_method_family = recipe('similar', 'gà', technique='hầm', flavor='cay')
    doughnut = recipe('doughnut', 'bột mì', technique='chiên', title='동글동글도넛')
    alternative = recipe('alternative', 'gà', technique='nướng')
    args = Namespace(style='món Hàn có nước', avoid='', require_technique='')

    result, _ = e5.select([first, second, same_method_family, doughnut, alternative],
                          [5, 4, 3, 2, 1], args, {})

    assert [row['recipe_id'] for _, row, _ in result] == ['first', 'second', 'alternative']


def test_query_uses_meal_style_pantry_and_custom_context():
    args = Namespace(meal='Tiệc tối cuối năm', style='Món Việt xào, không cay', ingredients='mực')
    query = e5.query_text(args, {'muc': (None, '')})
    assert all(text in query for text in ('Tiệc tối cuối năm', 'Món Việt xào', 'mực'))
    assert 'không cay' not in query


def test_meal_choice_changes_rank_with_the_same_style_and_scores():
    breakfast = recipe('breakfast', 'gạo', title='Cháo tôm', technique='nấu')
    lunch = recipe('lunch', 'gạo', title='Cơm rang', technique='chiên')
    dinner = recipe('dinner', 'cá', title='Cá kho', technique='kho')
    snack = recipe('snack', 'chuối', title='Sữa chua chuối', flavor='ngọt')
    candidates = [breakfast, lunch, dinner, snack]
    for meal, expected in [('Bữa sáng', 'breakfast'), ('Bữa trưa', 'lunch'),
                           ('Bữa tối', 'dinner'), ('Bữa phụ', 'snack')]:
        args = Namespace(meal=meal, style='', avoid='', require_technique='')
        ranked, _ = e5.select(candidates, [0] * len(candidates), args, {})
        assert ranked[0][1]['recipe_id'] == expected


def test_wet_dry_western_and_thai_chips_are_interpreted():
    soup = recipe('soup', 'gà', title='Canh gà', technique='nấu canh', cuisine='Việt')
    meat = recipe('meat', 'thịt', title='Thịt rang cháy cạnh', technique='xào', cuisine='Việt')
    wings = recipe('wings', 'gà', title='Cánh gà nướng', technique='nướng', cuisine='Việt')
    thai = recipe('thai', 'cá', cuisine='Thái')
    western = recipe('western', 'cá', cuisine='Pháp')
    for style, expected in [('Nhiều nước', 'soup'), ('Món khô', 'meat'), ('Món Thái', 'thai'), ('Món Tây', 'western')]:
        args = Namespace(style=style, avoid='', require_technique='')
        ranked, _ = e5.select([meat, thai, western, soup, wings], [5, 3, 2, 1, 0], args, {})
        assert ranked[0][1]['recipe_id'] == expected
    assert e5.dish_texture(wings, e5.dish_kind(wings)) == 'khô'
    assert e5.dish_kind(recipe('cheese', 'sữa', title='Sữa chua phô mai', technique='nấu')) == 'món nhẹ'
    assert not e5.preferences(Namespace(style='hành tây thái sợi', avoid='')).cuisines


def test_nonspicy_requests_keep_allergen_excludes_and_allow_bell_peppers():
    bell_pepper = recipe('mild', 'ớt chuông')
    spicy = recipe('spicy', 'ớt hiểm')
    spicy_label = recipe('spicy-label', 'mực', flavor='chua cay')
    shrimp = recipe('shrimp', 'tôm')
    args = Namespace(style='món Hàn không cay', avoid='không ăn tôm; không thích cay', require_technique='')
    ranked, count = e5.select([shrimp, spicy, spicy_label, bell_pepper], [4, 3, 2, 1], args, {})
    assert count == 1
    assert ranked[0][1]['recipe_id'] == bell_pepper['recipe_id']


def test_new_suggestions_skip_previous_ids_titles_and_families():
    seen = recipe('seen', 'gà', recipe_family='group')
    sibling = recipe('sibling', 'cá', recipe_family='group')
    duplicate = recipe('duplicate', 'mực', display_review={'title': 'seen'})
    other = recipe('other', 'đậu')
    args = Namespace(style='', avoid='', require_technique='', previous_recipe_ids=['seen', 'unknown'])
    ranked, count = e5.select([seen, sibling, duplicate, other], [4, 3, 2, 1], args, {})
    assert count == 1
    assert ranked[0][1]['recipe_id'] == 'other'


def test_refresh_prefers_another_dish_kind_with_equal_fit():
    seen = recipe('seen', 'trứng', title='Bánh mì trứng')
    sandwich = recipe('bread', 'heo', title='Bánh mì thịt')
    porridge = recipe('porridge', 'gà', title='Cháo gà')
    args = Namespace(meal='Bữa sáng', style='', avoid='', require_technique='', previous_recipe_ids=['seen'])
    ranked, _ = e5.select([seen, sandwich, porridge], [4, 3, 1], args, {})
    assert ranked[0][1]['recipe_id'] == 'porridge'


def test_refresh_diversifies_the_new_batch_as_well_as_excluding_old_recipes():
    seen = recipe('seen', 'gà', title='Lẩu gà', technique='nấu lẩu')
    second_hotpot = recipe('other-hotpot', 'bò', title='Lẩu bò', technique='nấu lẩu')
    soup = recipe('soup', 'cá', title='Canh cá', technique='nấu canh')
    other_soup = recipe('other-soup', 'tôm', title='Canh tôm', technique='nấu canh')
    args = Namespace(meal='Bữa tối', style='', avoid='', require_technique='', previous_recipe_ids=['seen'])
    ranked, _ = e5.select([seen, soup, other_soup, second_hotpot], [4, 3, 2, 1], args, {})
    assert [row['recipe_id'] for _, row, _ in ranked[:2]] == ['soup', 'other-hotpot']


def test_exploratory_chip_prefers_a_more_different_main_ingredient():
    first = recipe('first', 'mực')
    second = recipe('second', 'mực')
    method = recipe('method', 'mực', technique='xào', flavor='cay')
    composition = recipe('composition', 'đậu hũ', flavor='cay')
    candidates = [first, second, method, composition]
    for style, expected in [('mặn', 'method'), ('mặn; Thử món mới', 'composition')]:
        args = Namespace(style=style, avoid='', require_technique='')
        ranked, _ = e5.select(candidates, [4, 3, 2, 1], args, {})
        assert ranked[-1][1]['recipe_id'] == expected


def test_simple_preference_considers_substantial_ingredients_and_steps_only_when_requested():
    long = recipe('long', 'mực', steps=['Sơ chế', 'Luộc', 'Áp chảo'])
    short = recipe('short', 'mực', steps=['Áp chảo'])
    long['ingredients'] += [{'id': str(i), 'name': str(i), 'role': 'required'} for i in range(6)]
    args = Namespace(style='', avoid='', require_technique='')
    ranked, _ = e5.select([long, short], [2, 1], args, {})
    assert ranked[0][1]['recipe_id'] == 'long'
    args.style = 'ít nguyên liệu'
    ranked, _ = e5.select([long, short], [2, 1], args, {})
    assert ranked[0][1]['recipe_id'] == 'short'


def test_rotation_changes_sets_without_relaxing_filters_or_pantry_fit():
    candidates = [
        recipe('grilled', 'mực', title='Mực nướng', cuisine='Việt', technique='nướng'),
        recipe('braised', 'mực', title='Mực kho', cuisine='Việt', technique='kho'),
        recipe('steamed', 'mực', title='Mực hấp', cuisine='Việt', technique='hấp'),
        recipe('stir-fried', 'mực', title='Mực xào', cuisine='Việt', technique='xào'),
        recipe('soup', 'mực', title='Canh mực', cuisine='Việt', technique='nấu canh'),
        recipe('low-score', 'mực', title='Mực nướng lá lốt', cuisine='Việt', technique='nướng'),
        recipe('shrimp', 'tôm', cuisine='Việt', technique='nướng'),
        recipe('outside', 'mực', cuisine='Hàn', technique='nướng'),
        recipe('incorrect-method', 'mực', cuisine='Việt', technique='trộn'),
        recipe('no-squid', 'gà', title='Gà nướng', cuisine='Việt', technique='nướng'),
    ]
    args = Namespace(meal='Bữa tối', style='Món Việt', avoid='kiêng tôm',
                     require_technique='nướng, kho, hấp, xào, canh')
    scores = [.871, .860, .864, .857, .855, .690, .99, .99, .99, .99]
    pantry = {'muc': (None, '')}
    sets = set()
    for seed in range(10):
        picked, count = e5.select(candidates, scores, args, pantry, rng=Random(seed))
        assert count == 7
        assert [role for role, _, _ in picked] == ['đúng ý', 'đúng ý', 'thử điều mới']
        ids = [dish['recipe_id'] for _, dish, _ in picked]
        assert len(set(ids)) == 3
        assert not {'low-score', 'no-squid'} & set(ids[:2])
        assert not {'shrimp', 'outside', 'incorrect-method'} & set(ids)
        sets.add(frozenset(ids))
    assert len(sets) > 1

    again, _ = e5.select(candidates, scores, args, pantry, rng=Random(9))
    assert again == picked
