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
