import { ScrollView, StyleSheet, Text, View } from 'react-native';
import { colors } from '@/theme/colors';
import { fontFamilies, fontSizes, letterSpacing, lineHeights } from '@/theme/typography';
import type { E5Ingredient, RecipeDisplay } from './api';
import { ingredientGroup } from './e5Shopping';

function IngredientRows({ items, main = false }: { items: E5Ingredient[]; main?: boolean }) {
  return <View style={s.card}>{items.map((item, index) => <View key={`${index}-${item.name}`} style={s.row}>
    <Text style={[s.ingredient, main && s.mainIngredient]}>{item.name}</Text>
    <Text style={s.quantity}>{item.quantity != null && item.unit
      ? `${item.quantity.toLocaleString('vi-VN')}${item.quantityMax != null ? `–${item.quantityMax.toLocaleString('vi-VN')}` : ''} ${item.unit}`
      : 'Chưa rõ lượng'}</Text>
  </View>)}</View>;
}

export function RecipeContent({ recipe, saved = false }: { recipe: RecipeDisplay; saved?: boolean }) {
  const groups = { main: [] as E5Ingredient[], other: [] as E5Ingredient[], seasoning: [] as E5Ingredient[] };
  for (const item of recipe.ingredients) groups[ingredientGroup(item)].push(item);
  const meta = [recipe.servings == null ? 'Chưa rõ khẩu phần' : `${recipe.servings} người`,
    recipe.cookingMinutes == null ? null : `Khoảng ${recipe.cookingMinutes} phút`].filter(Boolean).join(' · ');
  return <ScrollView contentContainerStyle={s.content}>
    <Text style={s.eyebrow}>{saved ? 'CÔNG THỨC THEO ĐƠN' : 'CÁCH NẤU BỮA ĐÃ CHỌN'}</Text>
    <Text style={s.heading}>{recipe.title}</Text>
    <Text style={s.meta}>{meta}</Text>
    {saved && <View style={s.notice}><Text style={s.small}>Công thức của bữa đã chọn khi đăng đơn. Danh sách mua có thể đã được bạn chỉnh sửa; hãy đối chiếu nguyên liệu trước khi nấu.</Text></View>}
    {recipe.notes?.map((note, index) => <Text key={index} style={s.small}>{note}</Text>)}
    {!!recipe.reviewNote && <Text style={s.small}>{recipe.reviewNote}</Text>}
    {!!groups.main.length && <>
      <Text style={s.section}>Nguyên liệu chính</Text>
      <IngredientRows items={groups.main} main />
    </>}
    {!!groups.other.length && <>
      <Text style={s.section}>Nguyên liệu khác</Text>
      <IngredientRows items={groups.other} />
    </>}
    {!!groups.seasoning.length && <>
      <Text style={s.section}>Gia vị</Text>
      <IngredientRows items={groups.seasoning} />
    </>}
    <Text style={s.small}>Định lượng trong mục này dùng khi nấu.</Text>
    <Text style={s.section}>Các bước chế biến</Text>
    {recipe.steps.map((step, index) => <View key={index} style={s.step}><View style={s.number}><Text style={s.numberText}>{index + 1}</Text></View><Text style={s.stepText}>{step}</Text></View>)}
  </ScrollView>;
}
const s = StyleSheet.create({
  content: { padding: 20, paddingBottom: 30 }, eyebrow: { fontFamily: fontFamilies.bodyExtraBold, fontSize: fontSizes.caption, lineHeight: lineHeights.caption, letterSpacing: letterSpacing.eyebrow, color: colors.coral },
  heading: { fontFamily: fontFamilies.display, fontSize: fontSizes.pageTitle, lineHeight: lineHeights.pageTitle, color: colors.forest, marginTop: 10 }, meta: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.muted, marginTop: 10, marginBottom: 8 },
  notice: { padding: 13, borderRadius: 13, backgroundColor: colors.cream, marginTop: 12 }, small: { fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.bodySmall, color: colors.muted },
  section: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.body, lineHeight: lineHeights.body, color: colors.forest, marginTop: 24, marginBottom: 12 },
  card: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 16, padding: 14, marginBottom: 10 }, row: { flexDirection: 'row', justifyContent: 'space-between', gap: 15, paddingVertical: 5 },
  ingredient: { flex: 1, fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.forest }, quantity: { maxWidth: '40%', fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.muted, textAlign: 'right' },
  mainIngredient: { fontFamily: fontFamilies.bodyBold },
  step: { flexDirection: 'row', gap: 12, marginBottom: 20 }, number: { width: 26, height: 26, borderRadius: 9, backgroundColor: colors.cream, alignItems: 'center', justifyContent: 'center' }, numberText: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.bodySmall, color: colors.coral }, stepText: { flex: 1, fontFamily: fontFamilies.body, fontSize: fontSizes.body, lineHeight: lineHeights.bodyLarge, color: colors.text },
});
