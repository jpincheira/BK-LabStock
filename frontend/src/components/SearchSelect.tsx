import { Check, ChevronDown, Search, X } from "lucide-react";
import { ReactNode, useEffect, useMemo, useRef, useState } from "react";

export interface Opt { value: string; label: string; hint?: string; muted?: boolean }

const norm = (s: string) => s.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();

/**
 * Menú desplegable con buscador, de selección simple o múltiple. `value` es un id (simple) o una lista de ids
 * (múltiple). `footer` permite acciones al pie de la lista (p. ej. «+ Nueva marca»). Accesible con teclado.
 */
export function SearchSelect({ options, value, onChange, multiple, placeholder = "— Seleccione —", disabled, name, ariaLabel, footer, emptyText = "Sin coincidencias.", compact, clearable = true }: {
  options: Opt[];
  value: string | string[] | null | undefined;
  onChange: (v: any) => void;
  multiple?: boolean;
  placeholder?: string;
  disabled?: boolean;
  name?: string;
  ariaLabel?: string;
  footer?: (query: string, close: () => void) => ReactNode;
  emptyText?: string;
  /** Variante angosta para barras de filtros. */
  compact?: boolean;
  clearable?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [cursor, setCursor] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const selected: string[] = multiple ? (Array.isArray(value) ? value.map(String) : []) : value ? [String(value)] : [];
  const filtered = useMemo(() => {
    const n = norm(q);
    return n ? options.filter((o) => norm(`${o.label} ${o.hint ?? ""}`).includes(n)) : options;
  }, [options, q]);

  useEffect(() => {
    if (!open) return;
    const h = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    // Escape cierra solo la lista desplegable, no la ventana que la contiene.
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); setOpen(false); setQ(""); } };
    document.addEventListener("mousedown", h);
    window.addEventListener("keydown", k, true);
    setTimeout(() => input.current?.focus(), 0);
    return () => { document.removeEventListener("mousedown", h); window.removeEventListener("keydown", k, true); };
  }, [open]);
  useEffect(() => setCursor(0), [q]);

  const toggle = (v: string) => {
    if (multiple) onChange(selected.includes(v) ? selected.filter((x) => x !== v) : [...selected, v]);
    else { onChange(v); setOpen(false); setQ(""); }
  };
  const labelOf = (v: string) => options.find((o) => o.value === v)?.label ?? `#${v}`;
  const close = () => { setOpen(false); setQ(""); };

  return (
    <div ref={box} className={`relative ${compact ? "w-auto min-w-[11rem]" : "w-full"}`}>
      <button type="button" name={name} disabled={disabled} aria-label={ariaLabel} aria-haspopup="listbox" aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onKeyDown={(e) => { if (e.key === "ArrowDown" || e.key === "Enter") { e.preventDefault(); setOpen(true); } }}
        className={`input flex min-h-[38px] w-full items-center gap-1 text-left ${disabled ? "cursor-not-allowed opacity-60" : ""}`}>
        <span className="flex flex-1 flex-wrap gap-1">
          {!selected.length && <span className="text-slate-500">{placeholder}</span>}
          {!multiple && selected.length > 0 && <span>{labelOf(selected[0])}</span>}
          {multiple && (compact && selected.length > 1
            ? <span>{ariaLabel}: {selected.length}</span>
            : selected.map((v) => (
              <span key={v} className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-xs dark:bg-slate-800">
                {labelOf(v)}
                {!disabled && <span role="button" tabIndex={-1} aria-label={`Quitar ${labelOf(v)}`} className="text-slate-500 hover:text-red-700"
                  onClick={(e) => { e.stopPropagation(); onChange(selected.filter((x) => x !== v)); }}><X size={12} /></span>}
              </span>)))}
        </span>
        {clearable && !disabled && selected.length > 0 && !multiple && (
          <span role="button" tabIndex={-1} aria-label="Quitar selección" className="text-slate-400 hover:text-red-700" onClick={(e) => { e.stopPropagation(); onChange(null); }}><X size={14} /></span>
        )}
        <ChevronDown size={15} className="shrink-0 text-slate-400" />
      </button>
      {open && (
        <div className="absolute z-50 mt-1 w-full min-w-[16rem] rounded-md border border-slate-200 bg-white shadow-lg dark:border-slate-700 dark:bg-slate-900">
          <div className="relative border-b border-slate-100 p-2 dark:border-slate-800">
            <Search size={14} className="pointer-events-none absolute left-4 top-4 text-slate-400" />
            <input ref={input} className="input pl-7" placeholder="Buscar…" aria-label="Buscar opción" value={q} onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown") { e.preventDefault(); setCursor((c) => Math.min(c + 1, filtered.length - 1)); }
                else if (e.key === "ArrowUp") { e.preventDefault(); setCursor((c) => Math.max(c - 1, 0)); }
                else if (e.key === "Enter") { e.preventDefault(); if (filtered[cursor]) toggle(filtered[cursor].value); }
                else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
              }} />
          </div>
          <ul role="listbox" aria-multiselectable={multiple} className="max-h-60 overflow-y-auto py-1 text-sm">
            {filtered.map((o, i) => {
              const on = selected.includes(o.value);
              return (
                <li key={o.value} role="option" aria-selected={on} onMouseEnter={() => setCursor(i)}
                  onClick={(e) => {
                    // Evitar que el label de Field active de nuevo el botón al seleccionar una opción.
                    e.preventDefault();
                    toggle(o.value);
                  }}
                  className={`flex cursor-pointer items-center gap-2 px-3 py-1.5 ${i === cursor ? "bg-slate-100 dark:bg-slate-800" : ""} ${o.muted ? "text-slate-500" : ""}`}>
                  <span className="w-4">{on && <Check size={14} className="text-primary" />}</span>
                  <span className="flex-1">{o.label}{o.hint && <span className="ml-2 text-xs text-slate-500">{o.hint}</span>}</span>
                </li>
              );
            })}
            {!filtered.length && <li className="px-3 py-2 text-slate-500">{emptyText}</li>}
          </ul>
          {footer && <div className="border-t border-slate-100 p-2 dark:border-slate-800">{footer(q, close)}</div>}
        </div>
      )}
    </div>
  );
}

/** Filtro de selección múltiple para las barras de filtros: guarda los ids separados por coma. */
export function MultiFilter({ label, options, value, onChange }: { label: string; options: Opt[]; value: string; onChange: (v: string) => void }) {
  const list = value ? value.split(",").filter(Boolean) : [];
  return <SearchSelect compact multiple ariaLabel={label} placeholder={label} options={options} value={list} onChange={(v: string[]) => onChange(v.join(","))} />;
}
