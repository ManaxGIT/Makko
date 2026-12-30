const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');

const source = readFileSync(join(__dirname, '../src/features/create-request/api.ts'), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } });
let priceLookup = async () => ({ results: [] });
const context = { exports: {}, Date, require: name => name === '@/lib/api'
  ? { apiPost: (...args) => priceLookup(...args) } : {} };
vm.runInNewContext(outputText, context);
const { buildRequestBody, suggestGoodsAmount } = context.exports;
const recipe = { title: 'Súp bí đỏ', cookingMinutes: 30, servings: 2, ingredients: [{ name: 'Bơ lạt', quantity: 20, unit: 'g' }], steps: ['Nấu bí đỏ đến khi mềm.'] };
const form = {
  title: recipe.title, recipe, savedAddress: { id: 'address-id' },
  items: [{ id: 'butter', name: 'Bơ lạt', quantity: '1', unit: 'gói', note: 'Gói nhỏ, tối thiểu 20 g', allowSubstitution: false }],
  day: 'today', time: '18:00', budget: '50000', fee: '25000', payment: 'cash', deliveryNote: '',
};

test('publishing preserves the cooking snapshot separately from package quantities', () => {
  const body = buildRequestBody(form, 'recipe-submission-0001', new Date(2030, 0, 1, 10));
  assert.equal(body.items[0].quantity, '1');
  assert.equal(body.items[0].unit, 'gói');
  assert.equal(body.items[0].note, 'Gói nhỏ, tối thiểu 20 g');
  assert.equal(body.recipe.ingredients[0].quantity, 20);
  assert.equal(body.recipe.ingredients[0].unit, 'g');
  assert.equal(body.recipe.steps[0], recipe.steps[0]);
});

test('editing an order does not send a replacement for its saved original recipe', () => {
  const body = buildRequestBody(form, 'recipe-edit-00000001', new Date(2030, 0, 1, 10), true);
  assert.equal('recipe' in body, false);
});

const e5Source = readFileSync(join(__dirname, '../src/features/meals/e5Shopping.ts'), 'utf8');
const e5Context = { exports: {} };
vm.runInNewContext(ts.transpileModule(e5Source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, e5Context);
const { ingredientGroup, reviewLines, confirmedItems, recipeSnapshot } = e5Context.exports;
const e5Meal = {
  ...recipe,
  shopping: [{ name: 'Bí đỏ', quantity: 0.25, unit: 'kg' }],
  checkAtHome: [{ name: 'Bơ lạt', quantity: 20, unit: 'g' }, { name: 'Húng lủi', quantity: null, unit: null }],
};

test('E5 draft only transfers checked items with valid quantities and units', () => {
  const rows = reviewLines(e5Meal);
  assert.throws(() => confirmedItems(rows), /từng nguyên liệu/);
  rows[1].decision = 'skip';
  rows[2].decision = 'buy';
  assert.throws(() => confirmedItems(rows), /Húng lủi/);
  Object.assign(rows[2], { quantity: '1', unit: 'gói' });
  const items = confirmedItems(rows);
  assert.equal(items.length, 2);
  assert.equal(items[1].quantity, 1);
  assert.equal(items[1].unit, 'gói');
  assert.equal(items.some(item => item.name === 'Bơ lạt'), false);
});

test('gỏi lists substantial ingredients before seasonings even when the source role is required', () => {
  const group = names => names.map(name => ingredientGroup({ name, role: 'required' }));
  assert.deepEqual(group(['Bưởi', 'Mực khô', 'Thịt ba chỉ', 'Tôm tươi', 'Cà rốt', 'Ớt chuông']), Array(6).fill('main'));
  assert.deepEqual(group(['Rau răm', 'Ớt sừng', 'hạt nêm heo', 'Giấm gạo lên men Ajinomoto', 'Nước mắm']), Array(5).fill('seasoning'));
  assert.equal(ingredientGroup({ name: 'Bánh phồng tôm', role: 'required' }), 'other');
  assert.equal(ingredientGroup({ name: 'Tỏi', role: 'main' }), 'main');
});

test('seasonings keep cooking quantities but transfer confirmed whole packages', () => {
  const meal = { ...e5Meal, ingredients: [
    { name: 'Bột ngọt', quantity: 0.5, unit: 'muỗng' },
    { name: 'Nước mắm', quantity: 0.5, unit: 'muỗng' },
  ], checkAtHome: [] };
  meal.shopping = [...e5Meal.shopping, ...meal.ingredients];
  const rows = reviewLines(meal);
  assert.equal(rows[1].decision, 'skip');
  assert.equal(rows[2].decision, 'skip');
  assert.equal(confirmedItems(rows).length, 1);
  rows[1].decision = 'buy';
  rows[2].decision = 'buy';
  const items = confirmedItems(rows);
  assert.equal(items[1].quantity, 1);
  assert.equal(items[1].unit, 'gói');
  assert.equal(items[2].quantity, 1);
  assert.equal(items[2].unit, 'chai');
  assert.match(items[2].note, /0,5 muỗng/);
  assert.equal(recipeSnapshot(meal).ingredients[1].quantity, 0.5);
  assert.equal(recipeSnapshot(meal).ingredients[1].unit, 'muỗng');
  rows[2].quantity = '0,5';
  assert.throws(() => confirmedItems(rows), /chai nguyên/);
  rows[2].unit = 'muỗng';
  assert.throws(() => confirmedItems(rows), /đơn vị đi chợ/);
});

test('E5 order recipe preserves the cooking quantity and omits incomplete snapshots', () => {
  assert.equal(recipeSnapshot(e5Meal).ingredients[0].quantity, 20);
  assert.equal(recipeSnapshot({ ...e5Meal, cookingMinutes: null }), null);
  assert.equal(recipeSnapshot({ ...e5Meal, ingredients: [{ name: 'Muối', quantity: null, unit: null }] }), null);
  const body = buildRequestBody({ ...form, recipe: null }, 'e5-draft-00000001', new Date(2030, 0, 1, 10));
  assert.equal('recipe' in body, false);
  assert.throws(() => buildRequestBody({ ...form, budget: '' }, 'e5-draft-00000002', new Date(2030, 0, 1, 10)), /tiền mua hàng/);
});

test('the order step prices only confirmed quantities and leaves incomplete prices for manual entry', async () => {
  const rows = reviewLines(e5Meal);
  rows[1].decision = 'skip';
  Object.assign(rows[2], { decision: 'buy', quantity: '1', unit: 'gói' });
  const items = confirmedItems(rows).map(item => ({ ...item, quantity: String(item.quantity) }));
  const calls = [];
  priceLookup = async (path, input, userId) => {
    calls.push([path, input.query, input.quantity, input.unit, userId]);
    return { results: [{
      estimatedTotalVnd: input.query === 'Bí đỏ' ? 6000 : 11000,
      name: input.query,
      quantityPerSellingUnit: input.query === 'Bí đỏ' ? 1000 : 50,
      quantityUnit: 'g',
    }] };
  };
  const complete = await suggestGoodsAmount(items, 'tester');
  assert.equal(complete.amount, '17000');
  assert.equal(complete.items[0].total, 6000);
  assert.equal(complete.items[1].product.quantityPerSellingUnit, 50);
  assert.deepEqual(calls, [
    ['/api/v1/products/search', 'Bí đỏ', '0.25', 'kg', 'tester'],
    ['/api/v1/products/search', 'Húng lủi', '1', 'gói', 'tester'],
  ]);
  priceLookup = async (_path, input) => ({
    results: [{ estimatedTotalVnd: input.query === 'Húng lủi' ? 11000 : null }],
  });
  const partial = await suggestGoodsAmount(items, 'tester');
  assert.equal(partial.amount, '');
  assert.equal(partial.items[0].product, null);
  assert.equal(partial.items[1].total, 11000);
});

test('pork price is reported even when pineapple has no compatible price or its lookup fails', async () => {
  const ribs = { id: 'ribs', name: 'Sườn non', quantity: '600', unit: 'g' };
  const pineapple = { id: 'pineapple', name: 'Thơm', quantity: '300', unit: 'g' };
  const reported = [];
  priceLookup = async (_path, item) => ({
    results: [{
      estimatedTotalVnd: item.query === 'Sườn non' ? 90000 : item.unit === 'quả' ? 25000 : null,
      priceVnd: item.query === 'Thơm' ? 25000 : 90000,
      purchaseOption: item.query === 'Thơm' && item.unit === 'g' ? { quantity: 1, unit: 'qua' } : null,
    }],
  });
  const byWeight = await suggestGoodsAmount([ribs, pineapple], 'tester', item => reported.push(item));
  assert.equal(byWeight.amount, '');
  assert.equal(reported[0].total, 90000);
  assert.equal(reported[1].product, null);
  assert.deepEqual(reported[1].purchaseOptions[0].purchaseOption, { quantity: 1, unit: 'qua' });
  assert.equal(reported[1].failed, false);

  const byFruit = await suggestGoodsAmount([ribs, { ...pineapple, quantity: '1', unit: 'quả' }], 'tester');
  assert.equal(byFruit.amount, '115000');

  priceLookup = async (_path, item) => {
    if (item.query === 'Thơm') throw new Error('Lookup failed');
    return { results: [{ estimatedTotalVnd: 90000 }] };
  };
  const failed = await suggestGoodsAmount([pineapple, ribs], 'tester');
  assert.equal(failed.amount, '');
  assert.equal(failed.items[0].failed, true);
  assert.equal(failed.items[1].total, 90000);
});
