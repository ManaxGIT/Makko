import type { E5Ingredient, E5MealSuggestion, MealSuggestion, RecipeSnapshot } from './api';

const key = (value: string) => value.toLowerCase().replace(/đ/g, 'd').normalize('NFD')
  .replace(/\p{M}/gu, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

const bottledSeasoning = /^(?:nuoc mam|mam nhi|nuoc tuong|xi dau|dau (?:an|me|hao|o liu|olive|thuc vat|huong duong|dau nanh)|giam|tuong ot|fish sauce|soy sauce|oyster sauce|vinegar|sesame oil|olive oil)(?: |$)|^(?:간장|굴소스|참기름|액젓|식초)$/;
const baggedSeasoning = /^(?:bot ngot|mi chinh|msg|hat nem|bot canh|muoi|duong|tieu|ot bot|bot ot|me trang|me den|vung|sesame seeds|salt|sugar|ground pepper)(?: |$)|^(?:소금|설탕|후추|고춧가루)$/;
const freshSeasoning = /^(?:toi|gung|hanh tim|hanh la|sa|rau ram|ngo ri|rau mui|mui tau|hung lui|hung que|la chanh|ot (?:bam|sung|hiem|chi thien)|garlic|ginger|cilantro)(?: |$)|^ot$/;
const kitchenMeasure = /^(?:muong|thia|chen|nhum|giot|teaspoon|tablespoon|tsp|tbsp|pinch|drop|cups?)(?: |$)/;
const wholePackage = /^(?:goi|chai|hu|lo|hop|bich|tui|lon|vi|khay|loc|thung)$/;

function seasoningPackage(name: string) {
  if (bottledSeasoning.test(name)) return 'chai';
  if (baggedSeasoning.test(name)) return 'gói';
  return null;
}

export function ingredientGroup(item: Pick<E5Ingredient, 'name' | 'role'>) {
  if (item.role === 'main') return 'main';
  const name = key(item.name);
  if (item.role === 'seasoning' || item.role === 'garnish' || seasoningPackage(name) || freshSeasoning.test(name)
    || /^(?:gia vi|hon hop gia vi)(?: |$)/.test(name)) return 'seasoning';
  if (item.role === 'optional' || /^(?:nuoc|nuoc loc|nuoc soi|banh phong tom)$/.test(name)) return 'other';
  return 'main';
}

function amountForShopping(item: E5Ingredient) {
  const name = key(item.name);
  const unit = item.unit ?? '';
  const normalizedUnit = key(unit);
  const quantity = item.quantity == null ? '' : String(Number(item.quantity.toFixed(3)));
  if (wholePackage.test(normalizedUnit)) return { unit, quantity: String(Math.max(1, Math.ceil(item.quantity ?? 1))) };
  const pack = seasoningPackage(name);
  if (pack) return { unit: pack, quantity: '1' };
  if (kitchenMeasure.test(normalizedUnit)) {
    if (/^(?:toi|hanh tim|gung)(?: |$)/.test(name)) return { unit: 'củ', quantity: '1' };
    if (/^ot(?: |$)/.test(name)) return { unit: 'trái', quantity: '1' };
  }
  return { unit, quantity };
}

export type ShoppingDraftItem = {
  name: string;
  quantity: string;
  unit: string;
  decision: 'buy' | 'skip' | 'pending';
  group: ReturnType<typeof ingredientGroup>;
  detail?: string;
  note?: string;
};

export function reviewLines(suggestion: E5MealSuggestion): ShoppingDraftItem[] {
  return [...suggestion.shopping.map(item => ({ item, decision: 'buy' as const })),
    ...suggestion.checkAtHome.map(item => ({ item, decision: 'pending' as const }))].map(({ item, decision }) => {
    const amount = amountForShopping(item);
    const sourceAmount = item.quantity == null || !item.unit ? '' : `${item.quantity.toLocaleString('vi-VN')}${item.quantityMax == null
      ? '' : `–${item.quantityMax.toLocaleString('vi-VN')}`} ${item.unit}`;
    const note = sourceAmount && (key(amount.unit) !== key(item.unit ?? '') || Number(amount.quantity) !== item.quantity)
      ? `Lượng cần đối chiếu theo công thức: ${sourceAmount}.` : undefined;
    return {
      name: item.name,
      ...amount,
      group: ingredientGroup(item),
      decision: seasoningPackage(key(item.name)) ? 'skip' : decision,
      note,
      detail: [note, item.reason, item.quantityNote, item.quantity == null && item.quantityMax != null
        ? `Mức tối đa theo dữ liệu: ${item.quantityMax} ${item.unit ?? ''}`.trim() : null].filter(Boolean).join(' · '),
    };
  });
}

export function confirmedItems(rows: ShoppingDraftItem[]): MealSuggestion['ingredients'] {
  if (rows.some(row => row.decision === 'pending')) {
    throw new Error('Chọn Có sẵn hoặc Cần mua cho từng nguyên liệu cần xác nhận.');
  }
  const buy = rows.filter(row => row.decision === 'buy');
  if (!buy.length) throw new Error('Chọn ít nhất một nguyên liệu cần mua để tiếp tục.');
  if (buy.length > 100) throw new Error('Đơn chỉ nhận tối đa 100 vật phẩm.');
  return buy.map(row => {
    const quantity = row.quantity.trim().replace(',', '.');
    const unit = row.unit.trim();
    const name = row.name.trim();
    if (!/^\d+(?:\.\d{1,3})?$/.test(quantity) || Number(quantity) <= 0 || Number(quantity) >= 10000000
      || !unit || unit.length > 30 || !name || name.length > 160) {
      throw new Error(`Kiểm tra số lượng và đơn vị của ${name || 'nguyên liệu'}.`);
    }
    if (kitchenMeasure.test(key(unit))) throw new Error(`Chọn đơn vị đi chợ cho ${name}, ví dụ gói, chai, g hoặc ml.`);
    if (wholePackage.test(key(unit)) && !Number.isInteger(Number(quantity))) {
      throw new Error(`Nhập số ${unit} nguyên cho ${name}.`);
    }
    return { name, unit, quantity: Number(quantity), ...(row.note ? { note: row.note } : {}) };
  });
}

export function recipeSnapshot(suggestion: E5MealSuggestion): RecipeSnapshot | null {
  const { title, servings, cookingMinutes, ingredients, steps } = suggestion;
  if (Array.from(title.trim()).length < 3 || Array.from(title.trim()).length > 120
    || servings == null || !Number.isInteger(servings) || servings < 1 || servings > 20
    || cookingMinutes == null || !Number.isInteger(cookingMinutes) || cookingMinutes < 1 || cookingMinutes > 1440
    || !ingredients.length || ingredients.length > 100
    || !steps.length || steps.length > 30 || steps.some(step => !step.trim() || step.length > 1500)) return null;
  const measured: RecipeSnapshot['ingredients'] = [];
  for (const item of ingredients) {
    const quantity = item.quantity == null ? 0 : Number(item.quantity.toFixed(3));
    const name = item.name.trim();
    const unit = item.unit?.trim();
    if (!Number.isFinite(quantity) || quantity <= 0 || quantity > 9999999
      || !name || name.length > 160 || !unit || unit.length > 30) return null;
    measured.push({ name, quantity, unit });
  }
  return { title: title.trim(), servings, cookingMinutes, ingredients: measured, steps };
}
