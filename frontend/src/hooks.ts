import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, Page } from "./api";

/** Lista paginada de un recurso de la API. */
export function useList<T = any>(resource: string, params: Record<string, any> = {}, enabled = true) {
  return useQuery({
    queryKey: [resource, params],
    queryFn: async () => {
      const data = await api<Page<T> | T[]>(`/${resource}/`, { params });
      return Array.isArray(data) ? { count: data.length, results: data } : data;
    },
    enabled,
    placeholderData: (prev) => prev,
  });
}

/** Opciones para selectores: todos los registros de un recurso. */
export function useOptions<T = any>(resource: string, params: Record<string, any> = {}, enabled = true) {
  const q = useList<T>(resource, { page_size: 500, ...params }, enabled);
  return q.data?.results ?? [];
}

/**
 * Filtros persistentes: viven en la URL (sobreviven a la recarga y son compartibles) y se
 * recuerdan por página en el navegador (sobreviven a la navegación entre módulos).
 */
export function useFilters<T extends Record<string, string>>(key: string, defaults: T) {
  const [sp, setSp] = useSearchParams();
  const storageKey = `labstock:filters:${key}`;
  const [restored, setRestored] = useState(false);

  useEffect(() => {
    if (!restored) {
      if ([...sp.keys()].length === 0) {
        try {
          const saved = JSON.parse(localStorage.getItem(storageKey) || "null");
          if (saved && Object.keys(saved).length) setSp(saved, { replace: true });
        } catch { /* sin preferencias guardadas */ }
      }
      setRestored(true);
    }
  }, [restored, sp, setSp, storageKey]);

  const values = { ...defaults } as T;
  for (const k of Object.keys(defaults)) if (sp.has(k)) (values as any)[k] = sp.get(k)!;

  const set = useCallback((patch: Partial<T>) => {
    const next: Record<string, string> = {};
    const merged = { ...values, ...patch } as Record<string, string>;
    if (!("page" in patch)) merged.page = "1";
    for (const [k, v] of Object.entries(merged)) if (v !== "" && v !== (defaults as any)[k]) next[k] = v;
    try { const { page, ...keep } = next; void page; localStorage.setItem(storageKey, JSON.stringify(keep)); } catch { /* almacenamiento no disponible */ }
    setSp(next, { replace: true });
  }, [values, defaults, setSp, storageKey]);

  return [values, set] as const;
}
