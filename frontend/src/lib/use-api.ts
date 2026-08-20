"use client";

import { useCallback, useEffect, useState } from "react";

import { ApiError } from "./api-client";

interface ApiState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  /**
   * HTTP status of the failure, when there was one.
   *
   * Lets a page distinguish "this genuinely broke" from "there is nothing here
   * yet" - a 404 on a fresh database is an empty state, and rendering it as a
   * red error makes a clean install look broken.
   */
  status: number | null;
  reload: () => void;
}

/**
 * Fetch-on-mount with loading, error and retry.
 *
 * Deliberately small - no cache, no dedupe, no TanStack Query. The screens each
 * make one or two calls and a reload button is the only cache invalidation the
 * demo needs; a query library would be more surface than benefit here.
 *
 * `deps` follows the useEffect convention: pass values the fetcher closes over.
 */
export function useApi<T>(fetcher: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [nonce, setNonce] = useState(0);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setStatus(null);

    fetcher()
      .then((result) => {
        if (!cancelled) setData(result);
      })
      .catch((cause) => {
        if (cancelled) return;
        setError(
          cause instanceof ApiError ? cause.message : "Unexpected error loading data.",
        );
        setStatus(cause instanceof ApiError ? cause.status : null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);

  return { data, loading, error, status, reload };
}
