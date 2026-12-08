import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, type Params } from "../api/client";
import { useWorkspace } from "./workspace";

/** GET `path` with the workspace's dataset/model params merged in. */
export function useApi<T>(path: string | null, params: Params = {}, opts: { keepPrevious?: boolean; withModel?: boolean } = {}) {
  const ws = useWorkspace();
  const base = opts.withModel === false ? { dataset: ws.dataset } : ws.params;
  const all = { ...base, ...params };
  return useQuery({
    queryKey: [path, all],
    queryFn: () => api<T>(path!, all),
    enabled: !!path && !!ws.current,
    placeholderData: opts.keepPrevious ? keepPreviousData : undefined,
  });
}
