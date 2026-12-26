import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';
import { apiGet, apiPost } from '@/lib/api';
import { colors } from '@/theme/colors';
import { fontFamilies, fontSizes } from '@/theme/typography';
import type { OrderDetail } from './api';

type Price = {
  itemId: string;
  actualName: string;
  actualQuantity: string;
  actualUnit: string;
  packageDescription: string;
  paidAmount: string;
  purchasePlace: string;
};
type SavedPrice = Omit<Price, 'packageDescription'> & { packageDescription: string | null };
type Field = Exclude<keyof Price, 'itemId'>;
const fields: { key: Field; label: string; maxLength: number; numeric?: boolean }[] = [
  { key: 'paidAmount', label: 'Tiền thực trả cho món (đ)', maxLength: 10, numeric: true },
  { key: 'actualName', label: 'Tên hàng đã mua', maxLength: 160 },
  { key: 'actualQuantity', label: 'Số lượng đã mua', maxLength: 11, numeric: true },
  { key: 'actualUnit', label: 'Đơn vị đã mua', maxLength: 30 },
  { key: 'packageDescription', label: 'Quy cách (ví dụ: hộp 10 quả)', maxLength: 160 },
  { key: 'purchasePlace', label: 'Nơi mua', maxLength: 160 },
];

export function PurchasePricesPanel({ order, userId }: { order: OrderDetail; userId: string }) {
  const [rows, setRows] = useState<Price[] | null>(null);
  const [savedIds, setSavedIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const path = `/api/v1/orders/${order.id}/purchase-prices`;
  function loadRows(saved: SavedPrice[]) {
    setSavedIds(saved.map(item => item.itemId));
    setRows(order.items.map(item => {
      const existing = saved.find(row => row.itemId === item.id);
      return existing ? {
        ...existing, packageDescription: existing.packageDescription ?? '',
        paidAmount: String(Number(existing.paidAmount)),
      } : {
        itemId: item.id, actualName: item.name, actualQuantity: String(item.quantity),
        actualUnit: item.unit, packageDescription: '', paidAmount: '', purchasePlace: '',
      };
    }));
  }
  async function open() {
    setBusy(true);
    setMessage('');
    try { loadRows(await apiGet<SavedPrice[]>(path, undefined, userId)); }
    catch { setMessage('Chưa tải được giá đã mua. Vui lòng thử lại.'); }
    finally { setBusy(false); }
  }
  async function save() {
    const items = (rows ?? []).filter(row => row.paidAmount.trim()).map(row => ({
      ...row, packageDescription: row.packageDescription.trim() || null,
      actualQuantity: row.actualQuantity.replace(',', '.'),
    }));
    if (!items.length) { setMessage('Nhập giá ít nhất một món để lưu.'); return; }
    if (rows?.some(row => savedIds.includes(row.itemId) && !row.paidAmount.trim())) {
      setMessage('Giá đã lưu có thể sửa. Hãy nhập lại giá cho món đã lưu.'); return;
    }
    if (items.some(item => !item.actualName.trim() || !item.actualUnit.trim() || !item.purchasePlace.trim()
      || !/^\d{1,7}(?:\.\d{1,3})?$/.test(item.actualQuantity) || Number(item.actualQuantity) <= 0
      || !/^\d{1,10}$/.test(item.paidAmount) || Number(item.paidAmount) <= 0)) {
      setMessage('Kiểm tra tên hàng, số lượng, đơn vị, nơi mua và tiền thực trả của các món đã nhập giá.'); return;
    }
    setBusy(true);
    setMessage('');
    try {
      loadRows(await apiPost<SavedPrice[]>(path, { items }, userId));
      setMessage('Đã lưu giá đã mua.');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Chưa lưu được giá đã mua. Hãy thử lại.');
    } finally { setBusy(false); }
  }

  return <View style={s.panel}>
    {!rows ? <Pressable accessibilityRole="button" disabled={busy} style={s.button} onPress={open}>
      <Text style={s.bold}>{busy ? 'Đang tải…' : 'Nhập giá đã mua'}</Text>
    </Pressable> : <>
      <Text style={s.bold}>Giá đã mua</Text>
      <Text style={s.text}>Nhập số tiền thực trả cho từng món. Có thể bỏ qua món chưa nhớ giá.</Text>
      {rows.map((row, i) => <View key={row.itemId} style={s.item}>
        <Text style={s.bold}>{order.items[i].name} · {order.items[i].quantity} {order.items[i].unit}</Text>
        {fields.map(field => <View key={field.key}>
          <Text style={s.text}>{field.label}</Text>
          <TextInput accessibilityLabel={`${field.label} · ${order.items[i].name}`}
            editable={!busy} value={row[field.key]} maxLength={field.maxLength}
            keyboardType={field.key === 'paidAmount' ? 'number-pad' : field.numeric ? 'decimal-pad' : 'default'}
            style={s.input} onChangeText={value => {
              setMessage('');
              setRows(current => current?.map(item => item.itemId === row.itemId ? { ...item, [field.key]: value } : item) ?? null);
            }} />
        </View>)}
      </View>)}
      <Pressable accessibilityRole="button" disabled={busy} style={s.button} onPress={save}>
        <Text style={s.bold}>{busy ? 'Đang lưu…' : 'Lưu giá đã mua'}</Text>
      </Pressable>
      <Pressable accessibilityRole="button" disabled={busy} onPress={() => { setRows(null); setMessage(''); }}>
        <Text style={s.text}>Đóng</Text>
      </Pressable>
    </>}
    {!!message && <Text accessibilityLiveRegion="polite" style={s.text}>{message}</Text>}
  </View>;
}
const s = StyleSheet.create({
  panel: { gap: 12, padding: 16, borderRadius: 16, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  item: { gap: 8, paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border },
  bold: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.bodySmall, color: colors.forest },
  text: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, color: colors.text },
  input: { padding: 10, borderWidth: 1, borderColor: colors.border, borderRadius: 10, color: colors.forest, fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall },
  button: { padding: 12, borderRadius: 12, backgroundColor: colors.orange, alignItems: 'center' },
});
