const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');
const ts = require('typescript');
const compile = path => ts.transpileModule(readFileSync(join(__dirname, path), 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX } }).outputText;
const home = { id: 'home', isDefault: true, recipientName: 'Test', recipientPhone: '0901234567', line1: '12 Đường nhà', line2: null, provinceCode: '48', wardCode: '20194', city: 'Đà Nẵng', ward: 'Hải Châu', district: null, latitude: null, longitude: null, deliveryNote: 'Gọi khi đến' };
const office = { ...home, id: 'office', label: 'Công ty', isDefault: false, line1: '85 Đường công ty' };
function provider(initialData, api = {}) {
  const states = [], refs = [], previousDeps = [], effects = [], updates = [];
  let index = 0, data = initialData, dirty = false, value, account;
  const refresh = async () => {};
  const context = { exports: {}, Date, Math, Set, Error, require(name) {
    if (name === 'react') return {
      createContext: () => ({ Provider: 'provider' }), useContext: () => null,
      useCallback: callback => callback,
      useState(initial) {
        const i = index++;
        if (!(i in states)) states[i] = typeof initial === 'function' ? initial() : initial;
        return [states[i], next => { updates.push(() => { states[i] = typeof next === 'function' ? next(states[i]) : next; }); dirty = true; }];
      },
      useRef(current) { const i = index++; return refs[i] ??= { current }; },
      useEffect(effect, deps) {
        const i = index++, old = previousDeps[i];
        if (!old || !deps || deps.some((dep, i) => dep !== old[i])) { effects.push(effect); previousDeps[i] = deps; }
      },
    };
    if (name === 'react/jsx-runtime') return { jsx: (type, props) => ({ type, props }) };
    if (name === '@/features/auth/AuthProvider') return { useAuth: () => ({ session: { user: { id: 'alice' } } }) };
    if (name === '@/features/addresses/useAddresses') return { useAddresses: () => ({ data, error: '', fetching: false, mutating: false, refresh }) };
    if (name === '@/features/addresses/listCache') return { addressEntry: () => ({ snapshot: { data } }) };
    if (name === '@/features/addresses/addressForm') {
      const form = { exports: {} }; vm.runInNewContext(compile('../src/features/addresses/addressForm.ts'), form); return form.exports;
    }
    if (name === '@/lib/api') return { ApiError: class ApiError extends Error {} };
    if (name === './api') {
      const module = { exports: {}, require: () => ({}) };
      vm.runInNewContext(compile('../src/features/create-request/api.ts'), module);
      return { ...module.exports, ...api };
    }
    throw new Error(`Unexpected module ${name}`);
  } };
  vm.runInNewContext(compile('../src/features/create-request/CreateRequestProvider.tsx'), context);
  account = context.exports.CreateRequestProvider({ children: null });
  function render() {
    for (let pass = 0; pass < 15; pass++) {
      while (updates.length) updates.shift()();
      dirty = false; index = 0;
      value = account.type(account.props).props.value;
      while (effects.length) effects.shift()();
      if (!dirty) return value;
    }
    throw new Error('Render did not settle');
  }
  return { render, setData(next) { data = next; }, value: () => value };
}

test('new requests use default, choosing office preserves default, reset returns home', () => {
  const p = provider([home, office]);
  assert.equal(p.render().form.savedAddress.id, 'home');
  p.value().selectDeliveryAddress(office);
  assert.equal(p.render().form.savedAddress.id, 'office');
  assert.equal(home.isDefault, true);
  p.value().patch({ time: '21:00' });
  assert.equal(p.render().form.savedAddress.id, 'office');
  p.value().reset();
  assert.equal(p.render().form.savedAddress.id, 'home');
});
test('refreshing list never overrides explicit choice and deleted selection must be chosen again', () => {
  const p = provider([home, office]); p.render(); p.value().selectDeliveryAddress(office); p.render();
  p.setData([{ ...home }, { ...office }]); assert.equal(p.render().form.savedAddress.id, 'office');
  p.setData([home]);
  const current = p.render();
  assert.equal(current.form.savedAddress, null);
  assert.equal(current.form.phone, '');
  assert.match(current.addressError, /đã bị xóa/);
  assert.throws(() => current.selectDeliveryAddress(office), /đã thay đổi/);
});
test('first list arriving after mount initializes address once and loaded empty stays empty', () => {
  const p = provider(undefined); assert.equal(p.render().form.savedAddress, undefined);
  p.setData([home, office]); assert.equal(p.render().form.savedAddress.id, 'home');
  const empty = provider([]); assert.equal(empty.render().form.savedAddress, undefined);
});

test('a late price suggestion stays separate from manual entry and can be used when cleared', async () => {
  let resolvePrice;
  let reportPrice;
  const pendingPrice = new Promise(resolve => { resolvePrice = resolve; });
  let postedAmount;
  const p = provider([home], {
    suggestGoodsAmount: (_items, _userId, onItem) => {
      reportPrice = onItem;
      return pendingPrice;
    },
    buildRequestBody: form => ({ estimatedItemsTotal: form.budget }),
    createAndPublishRequest: async body => { postedAmount = body.estimatedItemsTotal; return {}; },
  });
  p.render().patch({ items: [{ id: 'egg', name: 'Trứng gà', quantity: '1', unit: 'hộp' }] });
  p.render().loadGoodsSuggestion();
  assert.equal(p.render().suggestingGoods, true);
  assert.equal(p.value().goodsAmount, '');
  const eggPrice = { requested: p.value().form.items[0], total: 24000, product: {}, failed: false };
  reportPrice(eggPrice);
  assert.equal(p.render().goodsSuggestion.items[0], eggPrice);
  assert.equal(p.value().goodsAmount, '');
  p.value().patch({ budget: '30000' });
  p.render();
  resolvePrice({ amount: '24000', items: [eggPrice] });
  await pendingPrice;
  assert.equal(p.render().suggestingGoods, false);
  assert.equal(p.value().goodsSuggestion.amount, '24000');
  assert.equal(p.value().form.budget, '30000');
  assert.equal(p.value().goodsAmount, '30000');
  p.value().patch({ budget: '' });
  assert.equal(p.render().form.budget, '');
  assert.equal(p.value().goodsAmount, '24000');
  await p.value().publishRequest();
  assert.equal(postedAmount, '24000');
});

test('accepting a purchase option updates the draft and total without another lookup', async () => {
  const pineapple = { id: 'pineapple', name: 'Thơm', quantity: '600', unit: 'g', note: 'Gọt vỏ' };
  const ribs = { id: 'ribs', name: 'Sườn non', quantity: '600', unit: 'g' };
  const option = { name: 'Thơm gọt vỏ', sku: 'pineapple', priceVnd: 26500, purchaseOption: { quantity: 1, unit: 'qua' } };
  const ribsPrice = { requested: ribs, product: {}, total: 165000, purchaseOptions: [], failed: false };
  const result = Promise.resolve({ amount: '', items: [
    { requested: pineapple, product: null, total: 0, purchaseOptions: [option], failed: false },
    ribsPrice,
  ] });
  let searches = 0;
  const p = provider([home], { suggestGoodsAmount: () => { searches++; return result; } });
  p.render().patch({ items: [pineapple, ribs], budget: '200000' });
  p.render().loadGoodsSuggestion();
  await result;
  p.render().applyPurchaseOption(pineapple, option, 'quả', true);
  assert.equal(p.render().form.items[0].quantity, '600');
  assert.equal(p.value().goodsSuggestion.amount, '');
  p.value().applyPurchaseOption(pineapple, option, 'quả');
  const updated = p.render();
  assert.equal(updated.form.items[0].quantity, '1');
  assert.equal(updated.form.items[0].unit, 'quả');
  assert.equal(updated.form.items[0].note, 'Gọt vỏ');
  assert.equal(updated.goodsSuggestion.items[0].total, 26500);
  assert.equal(updated.goodsSuggestion.items[1], ribsPrice);
  assert.equal(updated.goodsSuggestion.amount, '191500');
  assert.equal(updated.goodsAmount, '200000');
  assert.equal(updated.suggestingGoods, false);
  updated.loadGoodsSuggestion();
  assert.equal(searches, 1);
});

test('selecting a different listing keeps both the current amount and unit when quoted', async () => {
  const ribs = { id: 'ribs', name: 'Sườn non', quantity: '600', unit: 'gram' };
  const option = {
    name: 'Sườn non bán theo cân', priceVnd: 300000, purchaseOption: { quantity: 1, unit: 'kg' },
    keepQuote: { quantity: '600', unit: 'gram', total: 180000, estimatedFromPack: true },
  };
  const result = Promise.resolve({ amount: '200000', items: [
    { requested: ribs, total: 200000, product: {}, purchaseOptions: [option], failed: false },
  ] });
  let searches = 0;
  const p = provider([home], { suggestGoodsAmount: () => { searches++; return result; } });
  p.render().patch({ items: [ribs] });
  p.render().loadGoodsSuggestion();
  await result;
  p.render().applyPurchaseOption(ribs, option, 'kg', true);
  const updated = p.render();
  assert.equal(updated.form.items[0], ribs);
  assert.equal(updated.goodsSuggestion.items[0].product, option);
  assert.equal(updated.goodsSuggestion.items[0].estimatedFromPack, true);
  assert.equal(updated.goodsAmount, '180000');
  updated.loadGoodsSuggestion();
  assert.equal(searches, 1);
});

test('retry looks up only missing items and keeps earlier prices if the retry fails', async () => {
  const ribs = { id: 'ribs', name: 'Sườn non', quantity: '600', unit: 'g' };
  const pineapple = { id: 'fruit', name: 'Thơm', quantity: '300', unit: 'g' };
  const calls = [];
  const results = [
    { amount: '', items: [
      { requested: ribs, product: {}, total: 165000, purchaseOptions: [], failed: false },
      { requested: pineapple, product: null, total: 0, purchaseOptions: [], failed: true },
    ] },
    { amount: '', items: [{ requested: pineapple, product: null, total: 0, purchaseOptions: [], failed: true }] },
    { amount: '11970', items: [{ requested: pineapple, product: {}, total: 11970, purchaseOptions: [], failed: false }] },
  ].map(result => Promise.resolve(result));
  const p = provider([home], {
    suggestGoodsAmount: items => {
      calls.push(Array.from(items, item => item.id));
      return results[calls.length - 1];
    },
  });
  p.render().patch({ items: [ribs, pineapple] });
  p.render().loadGoodsSuggestion();
  await results[0];
  p.render().loadGoodsSuggestion(true);
  p.value().loadGoodsSuggestion(true);
  await results[1];
  assert.equal(p.render().goodsSuggestion.items[0].total, 165000);
  assert.equal(p.value().goodsSuggestionStatus, 'error');
  p.value().loadGoodsSuggestion(true);
  await results[2];
  assert.equal(p.render().goodsSuggestion.amount, '176970');
  assert.deepEqual(calls, [['ribs', 'fruit'], ['fruit'], ['fruit']]);
});
