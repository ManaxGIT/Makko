import { useCallback, useRef, useState } from 'react';
import { useFocusEffect } from 'expo-router';
import { getOrderAcceptanceQuota, type OrderAcceptanceQuota } from './api';
import { acceptanceQuotaEntry, acceptanceQuotaFreshMs, fetchAcceptanceQuota, patchAcceptanceQuota } from './listCache';

export function useOrderAcceptanceQuota(userId?: string) {
  const entry = userId ? acceptanceQuotaEntry(userId) : undefined;
  const [quota, setQuota] = useState(entry?.data);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(false);
  const focused = useRef(false);

  const refresh = useCallback(async () => {
    if (!userId || !entry) return;
    const version = entry.version;
    setLoading(true);
    setError(false);
    try {
      const result = await fetchAcceptanceQuota(userId, () => getOrderAcceptanceQuota(userId));
      if (focused.current && result) setQuota(result);
    } catch {
      if (focused.current && entry.version === version) setError(true);
    } finally {
      if (focused.current) setLoading(false);
    }
  }, [entry, userId]);

  useFocusEffect(useCallback(() => {
    if (!entry) return;
    focused.current = true;
    setLoading(false);
    if (entry.data) setQuota(entry.data);
    if (!entry.data || Date.now() - entry.updatedAt >= acceptanceQuotaFreshMs
      || Date.parse(entry.data.resetsAt) <= Date.now()) void refresh();
    return () => { focused.current = false; };
  }, [entry, refresh]));

  const resetsAt = quota?.resetsAt;
  useFocusEffect(useCallback(() => {
    if (!userId || !resetsAt) return;
    const delay = Date.parse(resetsAt) - Date.now();
    if (delay <= 0) return;
    const timer = setTimeout(() => { void refresh(); }, delay + 100);
    return () => clearTimeout(timer);
  }, [userId, resetsAt, refresh]));

  const receiveQuota = (latest: OrderAcceptanceQuota) => {
    if (userId && entry && patchAcceptanceQuota(userId, entry, latest) && focused.current) {
      setQuota(latest);
      setError(false);
    }
  };

  return { quota: userId ? quota : undefined, error: !!userId && error, loading: !!userId && loading, refresh, receiveQuota };
}
