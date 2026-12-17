import { useEffect, useState } from "react";
import { message, request } from "./api";
import type { components } from "./contract";

type TextResponse = components["schemas"]["Text"];
export function useChapter(url: string) {
  const [result, set] = useState<
    { url: string; error?: string } & Partial<TextResponse>
  >();
  const [attempt, retry] = useState(0);
  useEffect(() => {
    const c = new AbortController();
    set(undefined);
    request<TextResponse>(url, "GET", undefined, c.signal)
      .then((data) => {
        if (!c.signal.aborted) set({ ...data, url });
      })
      .catch((e) => {
        if (!c.signal.aborted) set({ url, error: message(e) });
      });
    return () => c.abort();
  }, [url, attempt]);
  return {
    url,
    current: result?.url === url ? result : undefined,
    retry: () => retry((n) => n + 1),
  };
}
