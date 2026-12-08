import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, type Dataset, type DatasetId, type Model } from "../api/client";

interface Workspace {
  dataset: DatasetId;
  setDataset: (d: DatasetId) => void;
  datasets: Dataset[];
  current: Dataset | undefined;
  models: Model[];
  model: Model | undefined; // the model whose scores are shown (selected or active)
  modelId: number | undefined; // explicit selection, undefined = active model
  setModelId: (id: number | undefined) => void;
  /** params to attach to every request */
  params: { dataset: DatasetId; model_id?: number };
  loading: boolean;
  error: unknown;
}

const Ctx = createContext<Workspace | null>(null);

function stored<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [dataset, setDatasetState] = useState<DatasetId>(() => stored("ll.dataset", "synthetic"));
  const [modelId, setModelId] = useState<number | undefined>(undefined);
  const ds = useQuery({ queryKey: ["datasets"], queryFn: () => api<Dataset[]>("/datasets") });
  const models = useQuery({
    queryKey: ["models", dataset],
    queryFn: () => api<Model[]>("/models", { dataset }),
    enabled: !!ds.data?.some((d) => d.id === dataset),
  });

  // fall back to a loaded dataset if the stored one is not available
  useEffect(() => {
    if (ds.data && ds.data.length && !ds.data.some((d) => d.id === dataset)) setDatasetState(ds.data[0].id);
  }, [ds.data, dataset]);

  const value = useMemo<Workspace>(() => {
    const list = models.data ?? [];
    const model = list.find((m) => m.id === modelId) ?? list.find((m) => m.is_active);
    return {
      dataset,
      setDataset: (d) => {
        try { localStorage.setItem("ll.dataset", JSON.stringify(d)); } catch { /* storage unavailable */ }
        setModelId(undefined);
        setDatasetState(d);
      },
      datasets: ds.data ?? [],
      current: ds.data?.find((d) => d.id === dataset),
      models: list,
      model,
      modelId,
      setModelId,
      params: modelId ? { dataset, model_id: modelId } : { dataset },
      loading: ds.isLoading || models.isLoading,
      error: ds.error ?? models.error,
    };
  }, [dataset, ds.data, ds.isLoading, ds.error, models.data, models.isLoading, models.error, modelId]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useWorkspace(): Workspace {
  const c = useContext(Ctx);
  if (!c) throw new Error("useWorkspace outside WorkspaceProvider");
  return c;
}
