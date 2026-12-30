import { apiGet, apiPost } from '@/lib/api';

export type MealPreferences = { meal: string; people: number; budget: number; avoid: string; pantry: string; style?: string };
export type RecipeSnapshot = {
  title: string; cookingMinutes: number; servings: number;
  ingredients: { name: string; quantity: number; unit: string }[];
  steps: string[];
};
export type MealSuggestion = {
  title: string;
  description: string;
  cookingMinutes: number;
  suggestedGoodsAmount: number;
  ingredients: { name: string; quantity: number; unit: string; note?: string }[];
  recipe: RecipeSnapshot;
};
export type MealSuggestions = { suggestions: MealSuggestion[] };

export type E5MealPreferences = Omit<MealPreferences, 'budget'>;
export type E5Ingredient = {
  name: string;
  role?: string;
  quantity: number | null;
  unit: string | null;
  quantityMax?: number | null;
  quantityNote?: string;
  reason?: string;
};
export type RecipeDisplay = {
  title: string;
  servings: number | null;
  cookingMinutes: number | null;
  ingredients: E5Ingredient[];
  steps: string[];
  notes?: string[];
  reviewNote?: string;
};
export type E5MealSuggestion = RecipeDisplay & {
  recipeId: string;
  role: 'đúng ý' | 'thử điều mới';
  reason: string | null;
  shopping: E5Ingredient[];
  checkAtHome: E5Ingredient[];
};

export const mealE5InternalEnabled = process.env.EXPO_PUBLIC_MEAL_E5_INTERNAL_ENABLED === 'true';

export function suggestE5Meals(preferences: E5MealPreferences, userId: string, previousRecipeIds: string[] = []) {
  return apiPost<{ suggestions: E5MealSuggestion[]; notes: string[] }>(
    '/api/v1/meals/e5-suggestions', previousRecipeIds.length ? { ...preferences, previousRecipeIds } : preferences, userId,
  );
}

export function suggestMeals(preferences: MealPreferences, userId: string) {
  return apiPost<MealSuggestions>('/api/v1/meals/suggestions', preferences, userId);
}

export function getOrderRecipe(id: string) { return apiGet<RecipeSnapshot>(`/api/v1/orders/${id}/recipe`); }
