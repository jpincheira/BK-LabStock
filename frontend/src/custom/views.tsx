/** Vistas guardadas y selección de columnas por usuario (36.10). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Columns3, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, Column, useToast } from "../ui";

interface SavedView { id: number; page: string; name: string; filters: Record<string, string>; columns: string[]; shared: boolean; is_default: boolean; mine: boolean }

function useOutside(ref: React.RefObject<HTMLElement | null>, close: () => void) {
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) close(); };
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, [ref, close]);
}

export function useColumnPrefs<T>(key: string, columns: Column<T>[]) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["ui-pref", key], queryFn: () => api<{ hidden?: string[] }>(`/ui-preferences/${key}.columns/`), staleTime: Infinity });
  const hidden = q.data?.hidden ?? [];
  const save = (h: string[]) => {
    qc.setQueryData(["ui-pref", key], { hidden: h });
    api(`/ui-preferences/${key}.columns/`, { method: "PUT", body: { hidden: h } }).catch(() => undefined);
  };
  const visible = columns.filter((c) => !c.header || !hidden.includes(c.header));
  return { visible, hidden, setHidden: save };
}

export function ColumnChooser<T>({ columns, hidden, setHidden }: { columns: Column<T>[]; hidden: string[]; setHidden: (h: string[]) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useOutside(ref, () => setOpen(false));
  const named = columns.filter((c) => c.header);
  return (
    <div className="relative" ref={ref}>
      <Button variant="secondary" onClick={() => setOpen(!open)} aria-expanded={open} title="Elegir columnas"><Columns3 size={15} />Columnas</Button>
      {open && (
        <div className="card absolute right-0 z-30 mt-1 max-h-80 w-56 overflow-y-auto p-2 shadow-lg">
          {named.map((c) => (
            <label key={c.header} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50 dark:hover:bg-slate-800">
              <input type="checkbox" checked={!hidden.includes(c.header)} onChange={(e) => setHidden(e.target.checked ? hidden.filter((h) => h !== c.header) : [...hidden, c.header])} />
              {c.header}
            </label>
          ))}
          <button className="mt-1 w-full rounded px-2 py-1 text-left text-xs text-primary hover:underline" onClick={() => setHidden([])}>Mostrar todas</button>
        </div>
      )}
    </div>
  );
}

export function SavedViews({ page, filters, apply, hidden, setHidden }: { page: string; filters: Record<string, string>; apply: (f: Record<string, string>) => void; hidden?: string[]; setHidden?: (h: string[]) => void }) {
  const { can } = useAuth();
  const toast = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [shared, setShared] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useOutside(ref, () => setOpen(false));
  const views = useQuery({ queryKey: ["saved-views", page], queryFn: () => api<SavedView[]>("/saved-views/", { params: { page } }) });
  const applied = useRef(false);
  useEffect(() => {
    if (applied.current || !views.data) return;
    applied.current = true;
    const def = views.data.find((v) => v.is_default && v.mine) ?? views.data.find((v) => v.is_default);
    const empty = !Object.entries(filters).some(([k, v]) => k !== "page" && v);
    if (def && empty) { apply(def.filters); if (def.columns?.length && setHidden) setHidden(def.columns); }
  }, [views.data]);
  const save = useMutation({
    mutationFn: (isDefault: boolean) => {
      const { page: _p, ...f } = filters;
      void _p;
      return api("/saved-views/", { method: "POST", body: { page, name, filters: Object.fromEntries(Object.entries(f).filter(([, v]) => v)), columns: hidden ?? [], shared, is_default: isDefault } });
    },
    onSuccess: () => { setName(""); toast("ok", "Vista guardada."); qc.invalidateQueries({ queryKey: ["saved-views", page] }); },
    onError: (e) => toast("error", (e as Error).message),
  });
  const del = useMutation({
    mutationFn: (id: number) => api(`/saved-views/${id}/`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["saved-views", page] }),
  });
  return (
    <div className="relative" ref={ref}>
      <Button variant="secondary" onClick={() => setOpen(!open)} aria-expanded={open} title="Vistas guardadas"><Bookmark size={15} />Vistas</Button>
      {open && (
        <div className="card absolute right-0 z-30 mt-1 w-72 p-2 shadow-lg">
          {(views.data ?? []).map((v) => (
            <div key={v.id} className="flex items-center gap-1 rounded px-2 py-1 hover:bg-slate-50 dark:hover:bg-slate-800">
              <button className="flex-1 text-left text-sm" onClick={() => { apply(v.filters); if (setHidden && v.columns) setHidden(v.columns); setOpen(false); }}>
                {v.name}{v.is_default && <span className="ml-1 text-xs text-slate-500">(predeterminada)</span>}{v.shared && <span className="ml-1 text-xs text-slate-500">(compartida)</span>}
              </button>
              {(v.mine || can("custom.manage")) && <button aria-label={`Eliminar vista ${v.name}`} className="p-1 text-slate-400 hover:text-red-600" onClick={() => del.mutate(v.id)}><Trash2 size={13} /></button>}
            </div>
          ))}
          {!views.data?.length && <p className="px-2 py-1 text-sm text-slate-500">Aún no hay vistas guardadas.</p>}
          <div className="mt-2 space-y-2 border-t border-slate-200 pt-2 dark:border-slate-800">
            <input className="input" placeholder="Nombre de la vista actual" value={name} onChange={(e) => setName(e.target.value)} aria-label="Nombre de la vista" />
            {can("custom.manage") && <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={shared} onChange={(e) => setShared(e.target.checked)} />Compartir con todos</label>}
            <div className="flex gap-2">
              <Button className="flex-1" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(false)}>Guardar</Button>
              <Button variant="secondary" disabled={!name.trim() || save.isPending} onClick={() => save.mutate(true)} title="Guardar y usar al abrir esta pantalla">Predeterminada</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
