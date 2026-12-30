import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { colors } from '@/theme/colors';
import { fontFamilies, fontSizes, lineHeights } from '@/theme/typography';
import type { E5MealSuggestion, MealSuggestion } from './api';
import { confirmedItems, recipeSnapshot, reviewLines, type ShoppingDraftItem } from './e5Shopping';

export function E5ShoppingReview({ meal, onConfirm }: {
  meal: E5MealSuggestion;
  onConfirm: (items: MealSuggestion['ingredients']) => void;
}) {
  const [rows, setRows] = useState(() => reviewLines(meal));
  const [error, setError] = useState('');
  const snapshot = recipeSnapshot(meal);
  const indexed = rows.map((row, index) => ({ row, index }));
  const ingredients = indexed.filter(({ row }) => row.group !== 'seasoning');
  const seasonings = indexed.filter(({ row }) => row.group === 'seasoning');
  const pendingSeasonings = seasonings.filter(({ row }) => row.decision === 'pending').length;
  const boughtSeasonings = seasonings.filter(({ row }) => row.decision === 'buy').length;
  function update(index: number, patch: Partial<ShoppingDraftItem>) {
    setRows(current => current.map((row, i) => i === index ? { ...row, ...patch } : row));
    setError('');
  }
  function submit() {
    try { onConfirm(confirmedItems(rows)); }
    catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Chưa chuyển được danh sách mua.');
    }
  }

  function renderRow({ row, index }: (typeof indexed)[number]) {
    return <View key={index} style={styles.card}>
      <Text style={styles.label}>{row.name}</Text>
      {!!row.detail && <Text style={styles.hint}>{row.detail}</Text>}
      <View style={styles.row}>
        {(['buy', 'skip'] as const).map(decision => <Pressable key={decision} accessibilityRole="radio"
          accessibilityState={{ selected: row.decision === decision }}
          onPress={() => update(index, { decision })}
          style={[styles.choice, row.decision === decision && styles.selected]}>
          <Text style={styles.body}>{decision === 'buy' ? 'Cần mua' : 'Có sẵn / bỏ qua'}</Text>
        </Pressable>)}
      </View>
      {row.decision === 'buy' && <View style={styles.row}>
        <TextInput accessibilityLabel={`Số lượng mua ${row.name}`} placeholder="Số lượng" placeholderTextColor={colors.mutedLight}
          value={row.quantity} onChangeText={quantity => update(index, { quantity })} keyboardType="decimal-pad" maxLength={12} style={styles.input} />
        <TextInput accessibilityLabel={`Đơn vị mua ${row.name}`} placeholder="Đơn vị" placeholderTextColor={colors.mutedLight}
          value={row.unit} onChangeText={unit => update(index, { unit })} maxLength={30} style={styles.input} />
      </View>}
    </View>;
  }

  return <View style={styles.review}>
    <Text style={styles.heading}>Kiểm tra nguyên liệu</Text>
    <Text style={styles.body}>{meal.title}</Text>
    <Text style={styles.hint}>Chọn nguyên liệu cần mua rồi kiểm tra lượng và đơn vị. Giá tham khảo và tiền hàng ở bước tạo đơn.</Text>
    {!snapshot && <Text style={styles.hint}>Công thức nguồn còn thiếu dữ liệu để lưu kèm đơn. Bạn vẫn có thể xem cách nấu ở màn gợi ý.</Text>}
    {!rows.length && <Text style={styles.body}>Món này chưa có mục cần mua.</Text>}
    {ingredients.map(renderRow)}
    {!!seasonings.length && <>
      <View>
        <Text style={styles.label}>Gia vị</Text>
        <Text style={styles.hint}>{boughtSeasonings} mục mua
          {pendingSeasonings ? ` · ${pendingSeasonings} mục cần xác nhận` : ''}</Text>
      </View>
      <Text style={styles.hint}>Với gia vị đóng gói, chọn Cần mua nếu nhà bạn thiếu. Kiểm tra gói hoặc chai đủ lượng cần dùng.</Text>
      {seasonings.map(renderRow)}
    </>}
    {!!error && <Text accessibilityRole="alert" style={styles.error}>{error}</Text>}
    {!!rows.length && <Pressable accessibilityRole="button" onPress={submit} style={styles.primary}>
      <Text style={styles.label}>Đưa vào đơn nháp</Text>
    </Pressable>}
  </View>;
}

const styles = StyleSheet.create({
  review: { gap: 12 },
  heading: { fontFamily: fontFamilies.display, fontSize: fontSizes.pageTitle, lineHeight: lineHeights.pageTitle, color: colors.forest },
  body: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.forest },
  label: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.body, lineHeight: lineHeights.body, color: colors.forest },
  hint: { fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.bodySmall, color: colors.muted },
  card: { padding: 14, gap: 8, borderWidth: 1, borderColor: colors.border, borderRadius: 14, backgroundColor: colors.surface },
  row: { flexDirection: 'row', gap: 8, flexWrap: 'wrap' },
  choice: { paddingHorizontal: 14, minHeight: 44, justifyContent: 'center', borderWidth: 1, borderColor: colors.border, borderRadius: 12 },
  selected: { borderColor: colors.orange, backgroundColor: colors.cream },
  input: { flex: 1, minWidth: 100, minHeight: 44, padding: 10, borderWidth: 1, borderRadius: 12, borderColor: colors.border,
    fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.forest },
  primary: { backgroundColor: colors.orange, minHeight: 50, padding: 14, borderRadius: 13, alignItems: 'center' },
  error: { color: colors.coral, fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall },
});
