from argparse import Namespace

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
