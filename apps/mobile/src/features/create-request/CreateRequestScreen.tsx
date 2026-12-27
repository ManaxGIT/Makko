import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, BackHandler, Image, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Switch, Text, TextInput, TextInputProps, View } from 'react-native';
import { Href, Redirect, Stack, useFocusEffect, useRouter } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { SafeAreaView } from 'react-native-safe-area-context';
import { colors } from '@/theme/colors';
import { fontFamilies, fontSizes, letterSpacing, lineHeights } from '@/theme/typography';
import { RequestItem, useCreateRequest } from './CreateRequestProvider';
import { formatDeliveryAddress, isDeliveryAddressComplete } from './DeliveryAddressFields';
import { AddressPicker } from '@/features/addresses/AddressPicker';
import type { GoodsSuggestion, PurchaseOption } from './api';
import { quoteForCurrentAmount } from './api';
import { PurchaseFormatSheet } from './PurchaseFormatSheet';

const money = (value: string | number) => `${Number(value || 0).toLocaleString('vi-VN')}đ`;
const moneyInput = (value: string) => value ? Number(value).toLocaleString('vi-VN') : '';
const units = ['kg', 'gram', 'lít', 'bó', 'quả', 'hộp', 'gói', 'chai', 'con'];
const catalogUnits: Record<string, string> = {
  hop: 'hộp', goi: 'gói', chai: 'chai', lon: 'lon', bich: 'bịch', tui: 'túi', hu: 'hũ',
  tuyp: 'tuýp', khay: 'khay', vi: 'vỉ', gio: 'giỏ', thung: 'thùng', loc: 'lốc',
  bo: 'bộ', ly: 'ly', to: 'tô', binh: 'bình', can: 'can', xo: 'xô', qua: 'quả',
  trai: 'trái', cai: 'cái', chiec: 'chiếc', con: 'con', mieng: 'miếng', vien: 'viên',
  cuon: 'cuộn', doi: 'đôi', cay: 'cây', phan: 'phần', l: 'lít', kg: 'kg', g: 'g', ml: 'ml',
};
const catalogSources: Record<string, string> = {
  bhx: 'Bách Hóa Xanh', coop: 'Co.op', emart: 'Emart Mall', lotte: 'LOTTE Mart', aeon: 'AEONESHOP',
};

function catalogPriceDetails(product: NonNullable<GoodsSuggestion['items'][number]['product']>) {
  if (product.priceBasis === 'per_kg') return `Bán theo cân · ${money(product.priceVnd)}/kg`;
  const unit = catalogUnits[product.sellingUnit ?? ''];
  const quantity = product.quantityPerSellingUnit;
  const contentUnit = product.quantityUnit;
  const content = quantity != null && contentUnit
    ? `${quantity.toLocaleString('vi-VN')} ${catalogUnits[contentUnit] ?? contentUnit}`
    : null;
  const per = unit ? `1 ${unit}` : 'đơn vị bán';
  const size = content
    ? (quantity === 1 && contentUnit === product.sellingUnit ? null : `${unit ? `1 ${unit}` : 'Mỗi đơn vị bán'} = ${content}`)
    : product.packageSizeRaw;
  return [`${money(product.priceVnd)} / ${per}`, size].filter(Boolean).join(' · ');
}
function packEstimateLabel(product: NonNullable<GoodsSuggestion['items'][number]['product']>) {
  const weight = product.quantityPerSellingUnit?.toLocaleString('vi-VN');
  return `Giá tham khảo theo cân, quy từ ${weight} g giá ${money(product.priceVnd)}. Lượng mua vẫn giữ theo yêu cầu.`;
}

function Action({ label, onPress, danger = false, disabled = false, compact = false, expanded }: {
  label: string; onPress: () => void; danger?: boolean; disabled?: boolean; compact?: boolean; expanded?: boolean;
}) {
  return <Pressable accessibilityRole="button" onPress={onPress} disabled={disabled} accessibilityState={{ disabled, expanded }} style={[s.action, compact && s.compactAction, disabled && { opacity: 0.5 }]}><Text style={[s.actionText, compact && s.compactActionText, danger && s.danger]}>{label}</Text></Pressable>;
}
function Field({ label, ...props }: TextInputProps & { label: string }) {
  return <View style={s.field}><Text style={s.label}>{label}</Text><TextInput accessibilityLabel={label} placeholderTextColor={colors.mutedLight} {...props} style={[s.input, props.multiline && s.multiline, props.style]} /></View>;
}
function Choice({ label, selected, onPress }: { label: string; selected: boolean; onPress: () => void }) {
  return <Pressable accessibilityRole="radio" accessibilityState={{ selected }} onPress={onPress} style={[s.choice, selected && s.selected]}><Text style={s.body}>{label}</Text></Pressable>;
}
function ReviewDetail({ label, value, last = false }: { label: string; value: string; last?: boolean }) {
  return <View style={[s.reviewDetail, !last && s.reviewDivider]}><Text style={s.small}>{label}</Text><Text style={s.reviewValue}>{value}</Text></View>;
}
export function CreateRequestScreen({ step }: { step: 1 | 2 | 3 | 4 }) {
  const router = useRouter();
  const { editId, editLoading, editError, reloadEdit, form, patch, reset, loadGoodsSuggestion, applyPurchaseOption, goodsSuggestion, goodsAmount, suggestingGoods, goodsSuggestionStatus, addressLoading, addressError, reloadAddress, selectDeliveryAddress, publishRequest, publishing, requestLocked, publishedRequest } = useCreateRequest();
  const suggestedAmount = goodsSuggestion?.amount;
  const combinedAmount = Number(goodsAmount) > 0 ? money(Number(goodsAmount) + Number(form.fee)) : 'Chưa xác định';
  const route = (page: string) => (editId ? `/edit/${editId}/${page}` : `/create/${page}`) as Href;
  const [item, setItem] = useState<RequestItem | null>(null);
  const [customUnit, setCustomUnit] = useState(false);
  const [addressOpen, setAddressOpen] = useState(false);
  const [openOptionsId, setOpenOptionsId] = useState<string | null>(null);
  const [pendingFormat, setPendingFormat] = useState<{ requested: RequestItem; option: PurchaseOption } | null>(null);
  const [error, setError] = useState('');
  const [modalError, setModalError] = useState('');
  const nextId = useRef(0);
  useFocusEffect(useCallback(() => {
    if (step === 2) loadGoodsSuggestion();
  }, [step, loadGoodsSuggestion]));
  useFocusEffect(useCallback(() => {
    if (step === 1 && publishedRequest) reset();
  }, [step, publishedRequest, reset]));
  useFocusEffect(useCallback(() => {
    if (!requestLocked) return;
    const subscription = BackHandler.addEventListener('hardwareBackPress', () => true);
    return () => subscription.remove();
  }, [requestLocked]));
  function closeEditor() { setItem(null); }
  function renderPurchaseFormat(requested: RequestItem, option: PurchaseOption) {
    const { quantity, unit } = option.purchaseOption;
    const label = catalogUnits[unit] ?? unit;
    const keepQuote = quoteForCurrentAmount(option, requested);
    return <PurchaseFormatSheet
      item={requested.name}
      currentAmount={`${requested.quantity} ${requested.unit}`}
      newAmount={`${quantity.toLocaleString('vi-VN')} ${label}`}
      listing={`${option.name} · ${catalogSources[option.source] ?? option.source}\n${catalogPriceDetails(option)}`}
      keepTotal={keepQuote ? money(keepQuote.total) : null}
      keepEstimateDetail={keepQuote?.estimatedFromPack ? packEstimateLabel(option) : undefined}
      changeTotal={money(option.priceVnd)}
      onClose={() => setPendingFormat(null)}
      onConfirm={mode => {
        applyPurchaseOption(requested, option, label, mode === 'keep');
        setPendingFormat(null);
        setOpenOptionsId(null);
      }}
    />;
  }
  function goBack() {
    if (requestLocked) return;
    if (router.canGoBack()) router.back();
    else router.replace(step === 3 ? route('delivery') : step === 2 ? route('items') : editId ? '/(tabs)/orders' : '/(tabs)');
  }
  function openItem(existing?: RequestItem) {
    setModalError('');
    setCustomUnit(!!existing && !units.includes(existing.unit));
    setItem(existing ? { ...existing } : { id: `item-${Date.now()}-${nextId.current++}`, name: '', quantity: '1', unit: 'kg', note: '', allowSubstitution: false });
  }
  function saveItem() {
    if (!item) return;
    const quantity = Number(item.quantity.replace(',', '.'));
    if (!item.name.trim() || !Number.isFinite(quantity) || quantity <= 0 || !/^\d+(?:[.,]\d{1,3})?$/.test(item.quantity)) {
      setModalError('Nhập tên vật phẩm và số lượng lớn hơn 0 (tối đa 3 số thập phân).'); return;
    }
    if (!item.unit.trim()) { setModalError('Vui lòng nhập đơn vị mua.'); return; }
    const saved = { ...item, name: item.name.trim(), unit: item.unit.trim(), note: item.note.trim() };
    patch({ items: form.items.some(i => i.id === item.id) ? form.items.map(i => i.id === item.id ? saved : i) : [...form.items, saved] });
    setItem(null); setError('');
  }
  async function proceed() {
    setError('');
    if (step === 1) {
      const titleLength = Array.from((form.title ?? '').trim()).length;
      if (titleLength && (titleLength < 3 || titleLength > 120)) { setError('Tiêu đề cần từ 3 đến 120 ký tự.'); return; }
      if (!form.items.length) { setError('Thêm ít nhất một vật phẩm để tiếp tục.'); return; }
      router.push(route('delivery'));
    } else if (step === 2) {
      if (!isDeliveryAddressComplete(form)) { setError('Chọn tỉnh/thành, xã/phường và nhập số nhà, tên đường, số điện thoại liên hệ.'); return; }
      if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(form.time)) { setError('Nhập giờ giao theo định dạng HH:mm, ví dụ 18:00.'); return; }
      if (!goodsAmount || Number(goodsAmount) <= 0) { setError('Nhập tiền mua hàng lớn hơn 0đ để chốt trước khi đăng.'); return; }
      if (!form.fee || !Number.isFinite(Number(form.fee))) { setError('Vui lòng nhập phí đi chợ.'); return; }
      router.push(route('review'));
    } else if (step === 3) {
      if (!form.items.length) { router.dismissTo(route('items')); return; }
      try {
        await publishRequest();
        if (editId) router.dismissTo('/(tabs)/orders');
        else router.replace('/create/success');
      } catch (error) {
        setError(error instanceof Error ? error.message : 'Không đăng được yêu cầu. Vui lòng thử lại.');
      }
    } else { reset(); router.dismissTo(route('items')); }
  }
  if (editId && (editLoading || editError)) return <SafeAreaView style={s.safe}><View style={s.content}><Action label="Quay lại Đơn hàng" onPress={() => router.dismissTo('/(tabs)/orders')} /><Text style={s.description}>{editLoading ? 'Đang tải đơn hàng…' : editError}</Text>{!!editError && <Action label="Thử tải lại" onPress={reloadEdit} />}</View></SafeAreaView>;
  if (step === 4 && !publishedRequest) return <Redirect href="/create/items" />;
  const heading = ['Hôm nay mua gì?', 'Giao đến bạn.', editId ? 'Kiểm tra thay đổi.' : 'Mọi thứ đã\nđúng ý bạn?', 'Đã đăng yêu cầu.'][step - 1];
  const intro = ['Thêm những vật phẩm bạn cần, Makko giúp bạn kết nối với người đi chợ.', 'Chọn nơi nhận và thời gian bạn cần hàng.', editId ? 'Kiểm tra thông tin trước khi lưu vào đơn hiện tại.' : 'Kiểm tra thông tin lần cuối trước khi nhờ đi chợ.', 'Bạn có thể theo dõi người nhận và tiến trình trong Đơn hàng.'][step - 1];
  return <SafeAreaView style={s.safe} edges={['top', 'bottom']}><Stack.Screen options={{ gestureEnabled: !requestLocked }} /><KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <View style={s.header}>{step < 4 && <Pressable accessibilityRole="button" accessibilityLabel="Quay lại" onPress={goBack} disabled={requestLocked} hitSlop={7} style={({ pressed }) => [s.backButton, pressed && { opacity: 0.62 }]}><SymbolView name={{ ios: 'chevron.left', android: 'chevron_left', web: 'chevron_left' }} size={19} tintColor="#000000" /></Pressable>}<Text style={s.headerTitle}>{editId ? 'Chỉnh sửa yêu cầu' : 'Đăng yêu cầu'}</Text><Text style={s.small}>{step === 4 ? 'Hoàn tất' : `Bước ${step} / 3`}</Text></View>
    <View style={s.progress}>{[1, 2, 3].map(i => <View key={i} style={[s.segment, i <= step && (step === 3 ? s.reviewActiveSegment : s.activeSegment)]} />)}</View>
    <ScrollView style={s.flex} contentContainerStyle={[s.content, step === 4 && s.successContent]} keyboardShouldPersistTaps="handled">
      {step === 4 && <View style={s.successIcon}><Text style={s.check}>✓</Text></View>}
      <Text style={s.eyebrow}>{['DANH SÁCH ĐI CHỢ', 'GIAO HÀNG & CHI PHÍ', 'KIỂM TRA & XÁC NHẬN', 'ĐÃ ĐĂNG YÊU CẦU'][step - 1]}</Text>
      <Text style={[s.heading, step === 4 && s.center]}>{heading}</Text><Text style={[s.description, step === 4 && s.center]}>{intro}</Text>
      {step === 1 && <>
        <Field label="Tiêu đề yêu cầu · Không bắt buộc" value={form.title ?? ''} onChangeText={title => patch({ title })} maxLength={120} placeholder="Ví dụ: Trái cây cho cả nhà" />
        <Text style={s.small}>Để trống để tự đặt tiêu đề từ các vật phẩm. Nếu nhập, dùng từ 3 đến 120 ký tự.</Text>
        <View style={s.sectionRow}><Text style={s.bold}>Vật phẩm cần mua</Text><Text style={s.bold}>{form.items.length} vật phẩm</Text></View>
        {form.items.map(i => <View key={i.id} style={[s.card, s.row]}><View style={s.cart}><Text style={s.cartText}>🛒</Text></View><View style={s.flex}><Text style={s.bold}>{i.name}</Text><Text style={s.small}>{i.quantity} {i.unit}{i.note ? ` · ${i.note}` : ''}</Text></View><Action label="Sửa" onPress={() => openItem(i)} /><Action label="Xóa" danger onPress={() => patch({ items: form.items.filter(row => row.id !== i.id) })} /></View>)}
        {!form.items.length && <Text style={s.description}>Danh sách còn trống. Thêm vật phẩm đầu tiên bên dưới.</Text>}
        <Pressable accessibilityRole="button" onPress={() => openItem()} style={s.add}><Text style={s.bold}>＋ Thêm vật phẩm</Text></Pressable>
        <View style={s.soft}><Text style={s.bold}>Chốt tiền trước khi đăng.</Text><Text style={s.description}>Ghi đủ vật phẩm và số lượng. Bạn sẽ chốt tiền mua hàng cho cả giỏ ở bước tiếp theo.</Text></View>

      </>}
      {step === 2 && <>
        <View style={s.sectionRow}><Text style={s.bold}>Địa chỉ nhận</Text><Action disabled={requestLocked} label="Thay đổi" onPress={() => setAddressOpen(true)} /></View>
        <View style={s.card}><Text style={s.bold}>{form.phone || 'Chưa có số điện thoại liên hệ'}</Text><Text style={s.description}>{formatDeliveryAddress(form) || 'Chọn Thay đổi để nhập địa chỉ'}</Text><Text style={s.small}>{form.savedAddress ? 'Địa chỉ đã lưu · Dùng cho yêu cầu này' : form.orderAddress ? 'Địa chỉ đang dùng cho đơn này' : 'Lưu địa chỉ để dùng cho lần này và lần sau'}</Text></View>
        {addressLoading && <Text style={s.small}>Đang tải địa chỉ đã lưu…</Text>}
        {!!addressError && <View><Text accessibilityRole="alert" style={s.error}>{addressError}</Text><Action label="Thử tải lại" onPress={reloadAddress} /></View>}
        {form.originalDeliverBy && <Text style={s.small}>Ngày nhận hiện tại: {new Date(form.originalDeliverBy).toLocaleDateString('vi-VN')}. Chọn bên dưới nếu muốn đổi ngày.</Text>}<Text style={s.label}>Ngày nhận</Text><View style={s.row}><Choice label="Hôm nay" selected={!form.originalDeliverBy && form.day === 'today'} onPress={() => patch({ day: 'today', originalDeliverBy: null })} /><Choice label="Ngày mai" selected={!form.originalDeliverBy && form.day === 'tomorrow'} onPress={() => patch({ day: 'tomorrow', originalDeliverBy: null })} /></View>
        <View style={s.row}><View style={s.flex}><Field label="Giao trước (HH:mm)" value={form.time} onChangeText={time => patch({ time })} placeholder="18:00" maxLength={5} keyboardType="numbers-and-punctuation" /></View><Image source={require('../../../assets/images/request-clock.png')} style={s.clock} /></View>
        {!editId && <View style={[s.card, s.suggestion]}>
          <Text style={s.bold}>Giá Makko gợi ý</Text>
          {suggestingGoods && <View style={s.row} accessibilityState={{ busy: true }}>
            <ActivityIndicator size="small" color={colors.statusGreen} />
            <Text accessibilityLiveRegion="polite" style={s.small}>Đang tra giá từng món…</Text>
          </View>}
          {goodsSuggestion && <>
            {goodsSuggestion.items.map(({ requested, total, product, purchaseOptions, estimatedFromPack, failed }) =>
              <View key={requested.id} style={s.suggestionItem}>
                <View style={s.reviewPriceRow}>
                  <Text style={[s.bold, s.flex]}>{requested.name} · {requested.quantity} {requested.unit}</Text>
                  {!!product && <Text style={s.bold}>{estimatedFromPack ? '≈ ' : ''}{money(total)}</Text>}
                </View>
                {product ? <>
                  <Text style={s.small}>{product.name} · {catalogSources[product.source] ?? product.source}</Text>
                  <Text style={s.small}>{estimatedFromPack ? packEstimateLabel(product) : catalogPriceDetails(product)}</Text>
                </> : <Text style={s.small}>{failed ? 'Chưa tải được giá cho món này' : 'Chưa có giá khớp với loại hàng và quy cách'}</Text>}
                {!failed && (!product || purchaseOptions.length > 0) && <>
                  <Action
                    label={openOptionsId === requested.id ? 'Ẩn quy cách khác' : 'Xem quy cách khác'}
                    compact
                    expanded={openOptionsId === requested.id}
                    disabled={requestLocked}
                    onPress={() => setOpenOptionsId(openOptionsId === requested.id ? null : requested.id)}
                  />
                  {openOptionsId === requested.id && <View style={s.purchaseOptions}>{purchaseOptions.length ? purchaseOptions.map((option, index) => {
                    const { quantity, unit } = option.purchaseOption;
                    const label = catalogUnits[unit] ?? unit;
                    const disabled = requestLocked || suggestingGoods;
                    return <Pressable
                      key={`${option.source}:${option.sku}:${index}`}
                      accessibilityRole="button"
                      accessibilityHint="Mở cửa sổ đổi quy cách mua"
                      accessibilityState={{ disabled }}
                      disabled={disabled}
                      onPress={() => setPendingFormat({ requested, option })}
                      style={({ pressed }) => [s.purchaseOption, pressed && s.purchaseOptionPressed]}
                    >
                      <View style={s.purchaseOptionDetails}>
                        <Text style={s.purchaseOptionName}>{option.name}</Text>
                        <Text style={s.small}>{catalogSources[option.source] ?? option.source} · {money(option.priceVnd)} cho {quantity.toLocaleString('vi-VN')} {label}</Text>
                      </View>
                      <SymbolView name={{ ios: 'chevron.right', android: 'chevron_right', web: 'chevron_right' }} size={14} tintColor={colors.statusGreen} accessible={false} />
                    </Pressable>;
                  }) : <Text style={s.small}>Chưa tìm được quy cách bán khác có giá xác minh.</Text>}</View>}
                </>}
              </View>
            )}
            {!!suggestedAmount && <>
              <View style={[s.reviewPriceRow, s.suggestionItem]} accessibilityLiveRegion="polite">
                <Text style={[s.bold, s.flex]}>Tổng tiền hàng gợi ý</Text>
                <Text style={s.bold}>{money(suggestedAmount)}</Text>
              </View>
              <Text style={s.small}>Để trống ô tiền mua hàng để dùng giá gợi ý, hoặc nhập số tiền bạn muốn chốt.</Text>
            </>}
          </>}
          {goodsSuggestionStatus === 'missing' && <Text accessibilityLiveRegion="polite" style={s.small}>Chưa tính được giá cho cả giỏ. Bạn có thể tự nhập tiền mua hàng.</Text>}
          {goodsSuggestionStatus === 'error' && <View style={s.row}>
            <Text accessibilityLiveRegion="polite" style={[s.small, s.flex]}>Bạn có thể thử lại hoặc tự nhập tiền mua hàng.</Text>
            <Action label="Thử lại" onPress={() => loadGoodsSuggestion(true)} />
          </View>}
        </View>}
        <Field label="Tiền mua hàng (đ)" value={moneyInput(form.budget)} onChangeText={v => patch({ budget: v.replace(/\D/g, '').slice(0, 10) })} placeholder={suggestedAmount ? moneyInput(suggestedAmount) : undefined} keyboardType="number-pad" />
        <Text style={s.small}>Số tiền cho cả giỏ, chưa gồm phí đi chợ. Người nhận giữ phần tiết kiệm và chịu phần vượt khi mua đủ, đúng yêu cầu.</Text>
        <Field label="Phí đi chợ bạn đề nghị (đ)" value={moneyInput(form.fee)} onChangeText={v => patch({ fee: v.replace(/\D/g, '').slice(0, 10) })} keyboardType="number-pad" />
        <View style={s.soft}><View style={s.sectionRow}><Text style={s.body}>Tổng tiền sẽ chốt</Text><Text style={s.totalText}>{combinedAmount}</Text></View><Text style={s.small}>Gồm tiền mua hàng và phí đi chợ. Thiếu hoặc thay vật phẩm cần bạn đồng ý và điều chỉnh tiền.</Text></View>
        <Text style={s.label}>Thanh toán</Text><View style={s.row}><Choice label="Tiền mặt" selected={form.payment === 'cash'} onPress={() => patch({ payment: 'cash' })} /><Choice label="Chuyển khoản" selected={form.payment === 'bank_transfer'} onPress={() => patch({ payment: 'bank_transfer' })} /></View>
        <Field label="Lưu ý giao hàng · Không bắt buộc" value={form.deliveryNote} onChangeText={deliveryNote => patch({ deliveryNote })} multiline placeholder="Ví dụ: Gọi mình khi đến sảnh." maxLength={500} />
      </>}
      {step === 3 && <>
        <View style={s.reviewTitleBlock}><Text style={s.small}>Tiêu đề yêu cầu</Text><Text style={s.reviewTitle}>{(form.title ?? '').trim() || `Đi chợ: ${form.items.map(item => item.name.trim()).join(', ')}`.slice(0, 120)}</Text></View>
        <View style={s.reviewSection}><Text style={s.bold}>Vật phẩm cần mua</Text><Text style={s.small}>{form.items.length} vật phẩm</Text></View>
        <View style={s.reviewCard}>{form.items.map((i, index) => <View key={i.id} style={[s.reviewItem, index < form.items.length - 1 && s.reviewDivider]}>
          <View style={s.reviewItemHead}><Text style={[s.bold, s.flex]}>{i.name}</Text><Text style={s.reviewQuantity}>{i.quantity} {i.unit}</Text></View>
          <Text style={s.reviewItemNote}>{i.note ? `${i.note} · ` : ''}{i.allowSubstitution ? 'Có thể đề xuất loại tương tự, cần xác nhận' : 'Không tự thay loại khác'}</Text>
        </View>)}</View>
        <View style={s.reviewSection}><Text style={s.bold}>Giao hàng & thanh toán</Text></View>
        <View style={s.reviewCard}>
          <ReviewDetail label="Số điện thoại liên hệ" value={form.phone} />
          <ReviewDetail label="Địa chỉ" value={formatDeliveryAddress(form)} />
          <ReviewDetail label="Thời gian" value={`${form.originalDeliverBy ? new Date(form.originalDeliverBy).toLocaleDateString('vi-VN') : form.day === 'today' ? 'Hôm nay' : 'Ngày mai'} · Giao trước ${form.time}`} />
          <ReviewDetail label="Thanh toán" value={form.payment === 'cash' ? 'Tiền mặt' : 'Chuyển khoản'} last={!form.deliveryNote.trim()} />
          {!!form.deliveryNote.trim() && <ReviewDetail label="Lưu ý giao hàng" value={form.deliveryNote} last />}
        </View>
        <View style={s.reviewPrices}><View style={s.reviewPriceRow}><Text style={[s.body, s.flex]}>Tiền hàng đã thỏa thuận</Text><Text style={s.bold}>{goodsAmount ? money(goodsAmount) : 'Chưa nhập'}</Text></View><View style={s.reviewPriceRow}><Text style={[s.body, s.flex]}>Phí đi chợ</Text><Text style={s.bold}>{money(form.fee)}</Text></View><Text style={s.small}>Tiền hàng cố định, tách riêng phí đi chợ. Mua đủ, đúng yêu cầu: người nhận giữ phần tiết kiệm và chịu phần vượt. Thiếu hoặc thay vật phẩm cần bạn đồng ý và điều chỉnh tiền.</Text></View>
        <Text style={s.small}>Cần thay đổi thông tin? Quay lại bước trước.{editId ? '\nThay đổi chỉ được lưu khi đơn chưa có người nhận.' : ''}</Text>
      </>}
      {step === 4 && <View style={s.soft}><Text style={[s.body, s.center]}>Yêu cầu đã được lưu và đăng thành công. Bạn có thể theo dõi trong Đơn hàng.</Text></View>}
      {!!error && <Text accessibilityRole="alert" style={s.error}>{error}</Text>}
    </ScrollView>
    <View style={s.footer}>{step === 3 && <View style={s.reviewFooterTotal}><Text style={s.small}>Tổng thanh toán</Text><Text style={s.reviewTotal}>{combinedAmount}</Text></View>}{step === 4 && <Action label="Xem đơn hàng" onPress={() => router.replace('/(tabs)/orders')} />}<Pressable accessibilityRole="button" onPress={proceed} disabled={publishing} accessibilityState={{ disabled: publishing, busy: publishing }} style={[s.primary, publishing && { opacity: 0.6 }]}><Text style={s.primaryText}>{step === 4 ? 'Tạo yêu cầu khác' : publishing ? editId ? 'Đang lưu…' : 'Đang đăng…' : step === 3 ? requestLocked ? 'Thử lại' : editId ? 'Lưu thay đổi' : 'Xác nhận & đăng yêu cầu' : 'Tiếp tục →'}</Text></Pressable><Text style={[s.small, s.footerHint]}>{step === 1 ? 'Tiếp theo: địa chỉ, thời gian và chi phí' : step === 2 ? 'Tiếp theo: kiểm tra thông tin' : step === 4 ? 'Đã đăng thành công' : 'Kiểm tra thông tin trước khi lưu'}</Text></View>
  </KeyboardAvoidingView>
  {pendingFormat && renderPurchaseFormat(pendingFormat.requested, pendingFormat.option)}
  <Modal visible={!!item} transparent animationType="slide" onRequestClose={closeEditor}><View style={s.overlay}><SafeAreaView style={s.modalSafe}><KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined}><ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={s.modal}>
    <View style={s.sectionRow}><Text style={s.bold}>Thông tin vật phẩm</Text><Action label="Đóng" onPress={closeEditor} /></View>
    {item ? <><Field label="Tên vật phẩm" value={item.name} onChangeText={name => setItem({ ...item, name })} maxLength={160} placeholder="Ví dụ: Thịt heo nạc vai" /><Field label="Số lượng" value={item.quantity} onChangeText={quantity => setItem({ ...item, quantity })} keyboardType="decimal-pad" /><Text style={s.label}>Đơn vị</Text><View style={s.wrap}>{units.map(unit => <Choice key={unit} label={unit} selected={!customUnit && item.unit === unit} onPress={() => { setCustomUnit(false); setItem({ ...item, unit }); }} />)}<Choice label="Khác" selected={customUnit} onPress={() => { setCustomUnit(true); if (!customUnit) setItem({ ...item, unit: '' }); }} /></View>{customUnit && <Field label="Đơn vị tự nhập" value={item.unit} onChangeText={unit => setItem({ ...item, unit })} placeholder="Ví dụ: nải, lon, mớ…" maxLength={30} />}<Field label="Dặn người mua · Không bắt buộc" value={item.note} onChangeText={note => setItem({ ...item, note })} multiline maxLength={500} /><View style={s.row}><Switch accessibilityLabel="Cho phép đề xuất loại tương tự" value={item.allowSubstitution} onValueChange={allowSubstitution => setItem({ ...item, allowSubstitution })} /><Text style={[s.body, s.flex]}>Có thể đề xuất loại tương tự nếu hết hàng (cần bạn xác nhận)</Text></View></> : null}
    {!!modalError && <Text accessibilityRole="alert" style={s.error}>{modalError}</Text>}<Pressable accessibilityRole="button" style={s.primary} onPress={saveItem}><Text style={s.primaryText}>Xong</Text></Pressable>
  </ScrollView></KeyboardAvoidingView></SafeAreaView></View></Modal>
  {addressOpen && <AddressPicker currentId={form.savedAddress?.id} onClose={() => setAddressOpen(false)} onSelect={selectDeliveryAddress} />}
  </SafeAreaView>;
}
const s = StyleSheet.create({
  backButton: { width: 34, height: 34, borderRadius: 11, backgroundColor: colors.surface, alignItems: 'center', justifyContent: 'center' },
  safe: { flex: 1, backgroundColor: colors.background }, flex: { flex: 1 },
  body: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.forest }, bold: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.forest },
  small: { fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.caption, color: colors.muted },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 20, minHeight: 60, borderBottomWidth: 1, borderColor: colors.border }, headerTitle: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.body, color: colors.forest },
  progress: { flexDirection: 'row', gap: 6, marginHorizontal: 20, marginTop: 18 }, segment: { flex: 1, height: 4, borderRadius: 4, backgroundColor: colors.timelinePending }, activeSegment: { backgroundColor: colors.forest },
  content: { padding: 20, paddingTop: 14 }, eyebrow: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.caption, letterSpacing: letterSpacing.eyebrow, color: colors.coral }, heading: { fontFamily: fontFamilies.display, fontSize: fontSizes.pageTitle, lineHeight: lineHeights.pageTitle, color: colors.forest, marginTop: 8, marginBottom: 10 }, description: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.body, color: colors.muted, marginVertical: 5 },
  sectionRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginVertical: 10 }, row: { flexDirection: 'row', alignItems: 'center', gap: 8 }, card: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, padding: 14, borderRadius: 14, marginBottom: 12 }, cart: { width: 40, height: 40, borderRadius: 10, backgroundColor: colors.chip, alignItems: 'center', justifyContent: 'center' }, cartText: { fontSize: fontSizes.sectionTitle }, action: { paddingHorizontal: 6, minHeight: 44, justifyContent: 'center' }, actionText: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, color: colors.statusGreen }, danger: { color: colors.coral },
  add: { borderWidth: 1, borderStyle: 'dashed', borderColor: colors.statusGreen, borderRadius: 12, padding: 14, alignItems: 'center', backgroundColor: colors.chip }, soft: { backgroundColor: colors.requestMeta, padding: 14, borderRadius: 14, marginVertical: 17, width: '100%' }, field: { marginVertical: 12 }, label: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.bodySmall, color: colors.forest, marginBottom: 7 }, input: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 10, padding: 12, minHeight: 46, color: colors.forest, fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall }, multiline: { minHeight: 70, textAlignVertical: 'top' }, choice: { borderWidth: 1, borderColor: colors.border, borderRadius: 10, padding: 12, backgroundColor: colors.surface, minHeight: 44 }, selected: { borderColor: colors.forest, backgroundColor: colors.chip }, wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 }, clock: { width: 12.59, height: 12.59, marginTop: 18 },
  reviewTitleBlock: { marginTop: 18, gap: 6 },
  reviewTitle: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.body, lineHeight: lineHeights.body, color: colors.forest },
  reviewSection: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginTop: 23, marginBottom: 10 },
  reviewCard: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderRadius: 16, paddingHorizontal: 14 },
  reviewItem: { paddingVertical: 12 },
  reviewItemHead: { flexDirection: 'row', alignItems: 'flex-start', gap: 12 },
  reviewQuantity: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.bodySmall, color: colors.muted, flexShrink: 1, textAlign: 'right', maxWidth: '45%' },
  reviewDivider: { borderBottomWidth: 1, borderBottomColor: colors.border },
  reviewItemNote: { fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.caption, color: colors.muted, marginTop: 5 },
  reviewDetail: { paddingVertical: 12, gap: 5 },
  reviewValue: { fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, lineHeight: lineHeights.body, color: colors.forest },
  reviewPrices: { backgroundColor: colors.cream, padding: 15, borderRadius: 15, marginVertical: 18, gap: 10 },
  reviewPriceRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 },
  suggestion: { gap: 9 },
  suggestionItem: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border, paddingTop: 9, gap: 4 },
  purchaseOptions: { marginLeft: 10, gap: 8 },
  purchaseOption: { flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 44, padding: 10, borderWidth: 1, borderColor: colors.border, borderRadius: 10, backgroundColor: colors.chip },
  purchaseOptionPressed: { borderColor: colors.forest, backgroundColor: colors.requestMeta },
  purchaseOptionDetails: { flex: 1, gap: 3 },
  purchaseOptionName: { fontFamily: fontFamilies.body, fontSize: fontSizes.caption, lineHeight: lineHeights.caption, color: colors.forest },
  compactAction: { alignSelf: 'flex-start', paddingHorizontal: 0 },
  compactActionText: { fontSize: fontSizes.caption, lineHeight: lineHeights.caption },
  reviewFooterTotal: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 5 },
  reviewTotal: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.sectionTitle, lineHeight: lineHeights.sectionTitle, color: colors.forest },
  reviewActiveSegment: { backgroundColor: colors.orange },
  total: { borderTopWidth: 1, borderStyle: 'dashed', borderColor: colors.border, paddingTop: 12 }, totalText: { fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.sectionTitle, color: colors.forest }, footer: { borderTopWidth: 1, borderColor: colors.border, paddingHorizontal: 20, paddingTop: 14, paddingBottom: 10 }, primary: { backgroundColor: colors.orange, borderRadius: 12, padding: 16, minHeight: 50, alignItems: 'center', marginTop: 8 }, primaryText: { color: colors.forest, fontFamily: fontFamilies.bodyBold, fontSize: fontSizes.action }, footerHint: { textAlign: 'center', marginTop: 8 }, center: { textAlign: 'center' }, successContent: { alignItems: 'center', paddingTop: 55 }, successIcon: { width: 90, height: 90, borderRadius: 45, backgroundColor: colors.vegetable, justifyContent: 'center', alignItems: 'center', marginBottom: 25 }, check: { fontSize: fontSizes.display, color: colors.forest }, error: { color: colors.coral, fontFamily: fontFamilies.body, fontSize: fontSizes.bodySmall, marginVertical: 12 }, overlay: { flex: 1, backgroundColor: 'rgba(33,58,47,0.5)', justifyContent: 'center', padding: 20 }, modalSafe: { maxHeight: '100%' }, modal: { backgroundColor: colors.background, borderRadius: 20, padding: 20 },
});
