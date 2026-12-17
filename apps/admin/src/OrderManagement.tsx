import { useEffect, useRef, useState } from 'react';
import { api, type Detail } from './api';
import { Overlay } from './Overlay';

export function OrderPhotos({ photos, onRefresh }: { photos: Detail['photos']; onRefresh: () => void }) {
    const groups = { reference: 'Tham khảo', goods: 'Hàng đã mua', receipt: 'Hóa đơn', delivery: 'Bàn giao' };
    const [kind, setKind] = useState<keyof typeof groups>(photos[0]?.kind || 'goods');
    const [selected, setSelected] = useState<Detail['photos'][number] | null>(null);
    const [failed, setFailed] = useState<Record<string, boolean>>({});
    useEffect(() => { setFailed({}); setSelected(null); }, [photos]);
    return <section className="box"><h3>Hình ảnh của đơn</h3><div className="photo-tabs">{Object.entries(groups).map(([key, label]) => <button key={key} aria-pressed={kind === key} className={kind === key ? 'active' : ''} onClick={() => setKind(key as keyof typeof groups)}>{label} · {photos.filter(p => p.kind === key).length}</button>)}</div><div className="admin-photo-grid">{photos.filter(p => p.kind === kind).map((p, i) => <button className="admin-photo" key={p.id} disabled={!p.url || failed[p.id]} onClick={() => setSelected(p)}>{p.url && !failed[p.id] ? <img src={p.url} alt={`${groups[p.kind]} ${i + 1}`} onError={() => setFailed(v => ({ ...v, [p.id]: true }))}/> : <span>Không tải được ảnh</span>}<span>{groups[p.kind]} · {i + 1}</span></button>)}</div>{!photos.some(p => p.kind === kind) && <p className="muted">Chưa có ảnh thuộc nhóm này.</p>}{(photos.some(p => !p.url) || Object.keys(failed).length > 0) && <button onClick={onRefresh}>Tải lại ảnh</button>}{selected && <Overlay label="Xem ảnh đơn hàng" onClose={() => setSelected(null)}><div className="confirm-box"><button onClick={() => setSelected(null)}>Đóng ảnh</button><img className="admin-photo-full" src={selected.url!} alt={groups[selected.kind]} onError={() => { setFailed(v => ({ ...v, [selected.id]: true })); setSelected(null); }}/></div></Overlay>}</section>;
}

export function OrderManagement({ order, userId, busy, setBusy, onChanged, onError }: {
    order: Detail; userId: string; busy: boolean; setBusy: (v: boolean) => void;
    onChanged: (deleted: boolean) => void; onError: (e: unknown) => string;
}) {
    const [action, setAction] = useState<'cancel' | 'delete' | null>(null), [code, setCode] = useState(''), [error, setError] = useState('');
    const controller = useRef<AbortController | null>(null), pending = useRef(false);
    useEffect(() => () => controller.current?.abort(), []);
    const shortId = order.id.slice(0, 8).toUpperCase();
    function close() { if (!pending.current) { setAction(null); setError(''); setCode(''); } }
    async function submit() {
        if (!action || pending.current || busy || (action === 'delete' && code.trim().toUpperCase() !== shortId)) return;
        pending.current = true; setBusy(true); setError('');
        const request = new AbortController(); controller.current = request;
        try {
            await api(`/admin/orders/${order.type}/${order.id}/${action}`, request.signal, { expectedStatus: order.status, confirmationId: order.id }, userId);
            if (!request.signal.aborted) { setAction(null); setBusy(false); onChanged(action === 'delete'); }
        } catch (e) { if (!request.signal.aborted) setError(onError(e)); }
        finally { pending.current = false; if (!request.signal.aborted) setBusy(false); }
    }
    return <section className="admin-danger-area"><div><b>Quản lý đơn hàng</b><p className="muted">Hủy để giữ lịch sử. Chỉ xóa vĩnh viễn khi cần loại bỏ toàn bộ dữ liệu đơn.</p></div><div className="buttons">{!['completed', 'cancelled'].includes(order.status) && <button className="danger" disabled={busy} onClick={() => setAction('cancel')}>Hủy đơn</button>}<button className="danger" disabled={busy} onClick={() => setAction('delete')}>Xóa vĩnh viễn</button></div>{action && <Overlay label={action === 'delete' ? 'Xóa vĩnh viễn đơn hàng' : 'Hủy đơn hàng'} onClose={close}><div className="confirm-box"><h2>{action === 'delete' ? 'Xóa vĩnh viễn' : 'Hủy'} đơn {shortId}?</h2><p>{order.title}</p><p>{action === 'cancel' ? 'Đơn sẽ ngừng xử lý, kể cả khi đã có người nhận giao. Lịch sử, ảnh và thông tin người nhận giao được giữ lại.' : 'Dữ liệu đơn, lịch sử, tin nhắn và đánh giá liên quan sẽ bị xóa, không thể khôi phục. Các tệp ảnh riêng tư vẫn được lưu trong kho.'}</p>{action === 'delete' && <label>Nhập mã {shortId} để xác nhận<input value={code} disabled={busy} autoComplete="off" onChange={e => setCode(e.target.value)}/></label>}{error && <p role="alert" className="error">{error}</p>}<div className="buttons"><button disabled={busy} onClick={close}>Quay lại</button><button className="danger" disabled={busy || (action === 'delete' && code.trim().toUpperCase() !== shortId)} onClick={() => void submit()}>{busy ? 'Đang xử lý…' : action === 'delete' ? 'Xóa vĩnh viễn' : 'Xác nhận hủy'}</button></div></div></Overlay>}</section>;
}
