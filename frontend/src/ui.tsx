import { AlertTriangle, Ban, CheckCircle2, ChevronLeft, ChevronRight, Clock, MinusCircle, X, XCircle } from "lucide-react";
import { ButtonHTMLAttributes, createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";

import { useTerm } from "./custom";

const cx = (...c: (string | false | undefined | null)[]) => c.filter(Boolean).join(" ");

export function Button({ variant = "primary", className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" | "ghost" }) {
  const styles = {
    primary: "bg-primary text-white hover:bg-primary/90",
    secondary: "border border-slate-300 bg-white hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:hover:bg-slate-800",
    danger: "bg-red-600 text-white hover:bg-red-700",
    ghost: "hover:bg-slate-100 dark:hover:bg-slate-800",
  }[variant];
  return <button type="button" {...p} className={cx("inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50", styles, className)} />;
}

export function Field({ label, children, hint, required, className }: { label: string; children: ReactNode; hint?: string; required?: boolean; className?: string }) {
  const t = useTerm();
  label = t(label);
  return (
    <label className={cx("block text-sm", className)}>
      <span className="mb-1 block font-medium text-slate-700 dark:text-slate-300">{label}{required && <span className="text-red-600"> *</span>}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}
    </label>
  );
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  title = useTerm()(title);
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && !e.defaultPrevented && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/50 p-4" role="dialog" aria-modal="true" aria-label={title}>
      <div className={cx("card my-8 w-full", wide ? "max-w-4xl" : "max-w-lg")}>
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3 dark:border-slate-800">
          <h2 className="text-base font-semibold">{title}</h2>
          <button onClick={onClose} aria-label="Cerrar" className="rounded p-1 hover:bg-slate-100 dark:hover:bg-slate-800"><X size={18} /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

/** Estados con color semántico, siempre acompañados de icono y texto. */
const STATES: Record<string, { label: string; cls: string; Icon: any }> = {
  approved: { label: "Aprobado", cls: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300", Icon: CheckCircle2 },
  available: { label: "Disponible", cls: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300", Icon: CheckCircle2 },
  active: { label: "Activo", cls: "bg-green-100 text-green-800 dark:bg-green-950 dark:text-green-300", Icon: CheckCircle2 },
  warning: { label: "Advertencia", cls: "bg-yellow-100 text-yellow-800 dark:bg-yellow-950 dark:text-yellow-300", Icon: AlertTriangle },
  expiring: { label: "Próximo a vencer", cls: "bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300", Icon: Clock },
  low: { label: "Stock crítico", cls: "bg-orange-100 text-orange-800 dark:bg-orange-950 dark:text-orange-300", Icon: AlertTriangle },
  expired: { label: "Vencido", cls: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300", Icon: XCircle },
  rejected: { label: "Rechazado", cls: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300", Icon: XCircle },
  withdrawn: { label: "Retirado", cls: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300", Icon: Ban },
  depleted: { label: "Agotado", cls: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300", Icon: MinusCircle },
  pending: { label: "Pendiente de evaluación", cls: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300", Icon: Clock },
  quarantine: { label: "En cuarentena", cls: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300", Icon: Clock },
  in_evaluation: { label: "En evaluación", cls: "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-300", Icon: Clock },
  inactive: { label: "Inactivo", cls: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300", Icon: MinusCircle },
};
export function StateBadge({ state, label }: { state: string; label?: string }) {
  const s = STATES[state] ?? STATES.inactive;
  return <span className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium", s.cls)}><s.Icon size={12} aria-hidden />{label ?? s.label}</span>;
}
export const ActiveBadge = ({ active }: { active: boolean }) => <StateBadge state={active ? "active" : "inactive"} />;

/** Estado de una existencia considerando la anticipación de alerta de vencimiento. */
export function stockState(state: string, days: number | null | undefined, alertDays = 30) {
  return state === "approved" && days !== null && days !== undefined && days <= alertDays ? "expiring" : state;
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: string; children?: ReactNode }) {
  const t = useTerm();
  title = t(title);
  subtitle = subtitle && t(subtitle);
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="text-sm text-slate-500 dark:text-slate-400">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

export interface Column<T> { header: string; cell: (row: T) => ReactNode; className?: string }
export function DataTable<T>({ columns, rows, loading, empty = "No hay registros que coincidan con los filtros.", rowKey }: { columns: Column<T>[]; rows: T[]; loading?: boolean; empty?: string; rowKey: (r: T) => string | number }) {
  const t = useTerm();
  return (
    <div className="card overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200 dark:divide-slate-800">
        <thead className="bg-slate-50 dark:bg-slate-900/60"><tr>{columns.map((c, i) => <th key={`${i}-${c.header}`} className={cx("th", c.className)}>{t(c.header)}</th>)}</tr></thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
          {rows.map((r) => <tr key={rowKey(r)} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">{columns.map((c, i) => <td key={`${i}-${c.header}`} className={cx("td", c.className)}>{c.cell(r)}</td>)}</tr>)}
          {!rows.length && <tr><td colSpan={columns.length} className="td py-8 text-center text-slate-500">{loading ? "Cargando…" : empty}</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({ page, count, pageSize = 25, onPage }: { page: number; count: number; pageSize?: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / pageSize));
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600 dark:text-slate-400">
      <span>{count.toLocaleString("es-CL")} registro{count === 1 ? "" : "s"}</span>
      <div className="flex items-center gap-2">
        <Button variant="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Página anterior"><ChevronLeft size={16} /></Button>
        <span>Página {page} de {pages}</span>
        <Button variant="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Página siguiente"><ChevronRight size={16} /></Button>
      </div>
    </div>
  );
}

export function ErrorNote({ children }: { children: ReactNode }) {
  if (!children) return null;
  return <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950 dark:text-red-200">{children}</div>;
}

/** Confirmación dentro de la aplicación (sin diálogos del navegador). Uso: const [ask, dialog] = useConfirm(); if (await ask("¿…?")) … */
export function useConfirm(): [(text: string, yes?: string) => Promise<boolean>, ReactNode] {
  const [state, setState] = useState<{ text: string; yes: string; resolve: (v: boolean) => void } | null>(null);
  const ask = useCallback((text: string, yes = "Sí, continuar") => new Promise<boolean>((resolve) => setState({ text, yes, resolve })), []);
  const close = (v: boolean) => { state?.resolve(v); setState(null); };
  const dialog = state ? (
    <Modal title="Confirmar" onClose={() => close(false)}>
      <p className="mb-4 text-sm">{state.text}</p>
      <div className="flex justify-end gap-2"><Button variant="secondary" onClick={() => close(false)}>Cancelar</Button><Button variant="danger" onClick={() => close(true)}>{state.yes}</Button></div>
    </Modal>
  ) : null;
  return [ask, dialog];
}

type Toast = { id: number; kind: "ok" | "error" | "warn"; text: string };
const ToastCtx = createContext<(kind: Toast["kind"], text: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, kind, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "ok" ? 3500 : 7000);
  }, []);
  const cls = { ok: "bg-green-700", error: "bg-red-700", warn: "bg-amber-600" };
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex w-80 flex-col gap-2" aria-live="polite">
        {items.map((t) => <div key={t.id} className={cx("rounded-md px-4 py-3 text-sm text-white shadow-lg", cls[t.kind])}>{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}
