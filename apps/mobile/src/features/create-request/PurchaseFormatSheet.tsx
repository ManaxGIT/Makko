import { useState } from 'react';
import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors } from '@/theme/colors';
import { fontFamilies, fontSizes, lineHeights } from '@/theme/typography';

type Mode = 'keep' | 'change';

type Props = {
  item: string;
  currentAmount: string;
  newAmount: string;
  listing: string;
  keepTotal: string | null;
  keepEstimateDetail?: string;
  changeTotal: string;
  onClose: () => void;
  onConfirm: (mode: Mode) => void;
};

export function PurchaseFormatSheet({
  item, currentAmount, newAmount, listing, keepTotal, keepEstimateDetail, changeTotal, onClose, onConfirm,
}: Props) {
  const [mode, setMode] = useState<Mode | null>(null);
  return <Modal visible transparent animationType="slide" onRequestClose={onClose}>
    <View style={s.overlay}>
      <Pressable accessible={false} style={StyleSheet.absoluteFill} onPress={onClose} />
      <SafeAreaView edges={['bottom']} style={s.sheet} accessibilityViewIsModal>
        <ScrollView bounces={false} contentContainerStyle={s.content}>
          <View style={s.handle} />
          <View style={s.header}>
            <Text accessibilityRole="header" style={s.title}>Đổi quy cách mua</Text>
            <Pressable accessibilityRole="button" accessibilityLabel="Đóng" onPress={onClose} style={s.close}>
              <Text style={s.closeText}>×</Text>
            </Pressable>
          </View>
          <View style={s.context}>
            <Text style={s.bold}>{item} · Đang đặt {currentAmount}</Text>
            <Text style={s.small}>{listing}</Text>
          </View>
          <View style={s.choices} accessibilityRole="radiogroup">
            <Text style={s.bold}>Bạn muốn mua bao nhiêu?</Text>
            <FormatChoice
              label={`Giữ ${currentAmount}`}
              detail={keepEstimateDetail ?? (keepTotal ? 'Dùng giá của cửa hàng này cho đúng lượng đang đặt.' : 'Quy cách này chưa có giá cho đúng lượng đang đặt.')}
              price={keepTotal}
              selected={mode === 'keep'}
              onPress={() => setMode('keep')}
            />
            <FormatChoice
              label={`Đổi sang ${newAmount}`}
              detail={`Đơn sẽ ghi ${newAmount}.`}
              price={changeTotal}
              selected={mode === 'change'}
              onPress={() => setMode('change')}
            />
          </View>
          <Pressable
            accessibilityRole="button"
            accessibilityState={{ disabled: mode === null }}
            disabled={mode === null}
            style={[s.confirm, mode === null && s.confirmDisabled]}
            onPress={() => { if (mode) onConfirm(mode); }}
          >
            <Text style={[s.confirmText, mode === null && s.small]}>Xác nhận</Text>
          </Pressable>
        </ScrollView>
      </SafeAreaView>
    </View>
  </Modal>;
}

function FormatChoice({ label, detail, price, selected, onPress }: {
  label: string; detail: string; price: string | null; selected: boolean; onPress: () => void;
}) {
  return <Pressable
    accessibilityRole="radio"
    accessibilityState={{ checked: selected, disabled: price === null }}
    disabled={price === null}
    onPress={onPress}
    style={[s.choice, price === null && s.unavailable, selected && s.selected]}
  >
    <View style={[s.radio, selected && s.radioSelected]}>
      {selected && <View style={s.dot} />}
    </View>
    <View style={s.choiceText}>
      <Text style={s.bold}>{label}</Text>
      <Text style={s.small}>{detail}</Text>
    </View>
    {price && <Text style={s.bold}>{price}</Text>}
  </Pressable>;
}

const s = StyleSheet.create({
  overlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(33,58,47,0.4)' },
  sheet: { maxHeight: '88%', backgroundColor: colors.background, borderTopLeftRadius: 24, borderTopRightRadius: 24 },
  content: { paddingTop: 10, paddingHorizontal: 20, paddingBottom: 16, gap: 12 },
  handle: { width: 36, height: 4, borderRadius: 4, backgroundColor: colors.border, alignSelf: 'center' },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 8 },
  title: { flex: 1, color: colors.forest, fontFamily: fontFamilies.display, fontSize: fontSizes.pageTitle, lineHeight: lineHeights.pageTitle },
  close: { width: 44, height: 44, borderWidth: 1, borderColor: colors.border, borderRadius: 12, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center' },
  closeText: { color: colors.forest, fontFamily: fontFamilies.body, fontSize: fontSizes.sectionTitle },
  context: { gap: 4 },
  choices: { gap: 8 },
  bold: { color: colors.forest, fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall },
  small: { color: colors.muted, fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.caption },
  choice: { flexDirection: 'row', alignItems: 'flex-start', gap: 9, padding: 12, minHeight: 64, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  choiceText: { flex: 1, gap: 3 },
  unavailable: { backgroundColor: colors.chip },
  selected: { backgroundColor: colors.chip, borderColor: colors.forest },
  radio: { height: 16, width: 16, borderRadius: 8, marginTop: 2, borderWidth: 1, borderColor: colors.muted, alignItems: 'center', justifyContent: 'center' },
  radioSelected: { borderColor: colors.forest },
  dot: { height: 8, width: 8, borderRadius: 4, backgroundColor: colors.forest },
  confirm: { backgroundColor: colors.orange, minHeight: 48, borderRadius: 12, justifyContent: 'center', alignItems: 'center', padding: 12, marginTop: 4 },
  confirmDisabled: { backgroundColor: colors.border },
  confirmText: { color: colors.forest, fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.action, lineHeight: lineHeights.body },
});
