import { useCallback, useEffect, useState } from 'react';
import { request } from './api';

/** Fetch `url`, again whenever it or `version` changes. Old data stays up while new data loads. */
export function useApi<T>(url: string, version = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    request<T>(url, { signal: controller.signal })
      .then((result) => { setData(result); setError(null); setLoading(false); })
      .catch((reason: Error) => {
        if (controller.signal.aborted) return;
        setError(reason.message);
        setLoading(false);
      });
    return () => controller.abort();
  }, [url, version, attempt]);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { data, error, loading, reload };
}
