import { useEffect, useState } from "react";

const cache = new Map<string, Promise<unknown>>();

export function loadData<T>(name: string): Promise<T> {
  let request = cache.get(name) as Promise<T> | undefined;
  if (!request) {
    const url = new URL(`data/ui/${name}.json`, document.baseURI).toString();
    request = fetch(url).then((response) => {
      if (!response.ok) throw new Error(`Could not load ${name} (${response.status})`);
      return response.json() as Promise<T>;
    });
    request.catch(() => cache.delete(name));
    cache.set(name, request);
  }
  return request;
}

/** Load a supporting file; the page works without it, so failures are reported, not thrown. */
export function useData<T>(name: string, enabled = true): { data: T | null; failed: boolean } {
  const [state, setState] = useState<{ data: T | null; failed: boolean }>({
    data: null,
    failed: false,
  });
  useEffect(() => {
    if (!enabled) return;
    let active = true;
    loadData<T>(name).then(
      (data) => active && setState({ data, failed: false }),
      () => active && setState({ data: null, failed: true }),
    );
    return () => {
      active = false;
    };
  }, [name, enabled]);
  return state;
}
