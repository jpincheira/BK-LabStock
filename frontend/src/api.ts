export class ApiError extends Error {
  status: number;
  data: any;
  constructor(status: number, data: any) {
    super(describeError(data) || `Error ${status}`);
    this.status = status;
    this.data = data;
  }
}

/** Convierte la respuesta de error de la API en un mensaje comprensible. */
export function describeError(data: any): string {
  if (!data) return "";
  if (typeof data === "string") return data.length > 300 ? "Error interno del servidor." : data;
  if (data.detail) return String(data.detail);
  if (Array.isArray(data)) return data.map(describeError).join(" ");
  return Object.entries(data)
    .map(([k, v]) => `${k === "non_field_errors" ? "" : k + ": "}${Array.isArray(v) ? v.map(describeError).join(" ") : describeError(v)}`)
    .join(" · ");
}

function csrfToken(): string {
  return document.cookie.split("; ").find((c) => c.startsWith("csrftoken="))?.split("=")[1] ?? "";
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any; params?: Record<string, any> } = {}): Promise<T> {
  const method = opts.method ?? "GET";
  let url = `/api${path}`;
  if (opts.params) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(opts.params)) if (v !== "" && v !== undefined && v !== null) q.set(k, String(v));
    const s = q.toString();
    if (s) url += `?${s}`;
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (method !== "GET") {
    if (!csrfToken()) await fetch("/api/auth/csrf/", { credentials: "same-origin" });
    headers["X-CSRFToken"] = csrfToken();
    headers["Content-Type"] = "application/json";
  }
  const res = await fetch(url, { method, headers, credentials: "same-origin", body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: any = text;
  try { data = text ? JSON.parse(text) : null; } catch { /* respuesta no JSON */ }
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/me/") window.dispatchEvent(new Event("labstock:unauthenticated"));
    throw new ApiError(res.status, data);
  }
  return data as T;
}

export interface Page<T> { count: number; results: T[] }

export const fmtDate = (v?: string | null) => {
  if (!v) return "—";
  const [y, m, d] = v.slice(0, 10).split("-");
  return `${d}-${m}-${y}`;
};
export const fmtDateTime = (v?: string | null) => {
  if (!v) return "—";
  const d = new Date(v);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getDate())}-${p(d.getMonth() + 1)}-${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
};
export const fmtQty = (v: any) => (v === null || v === undefined || v === "" ? "—" : Number(v).toLocaleString("es-CL", { maximumFractionDigits: 3 }));
export const fmtMoney = (v: any, currency = "CLP") =>
  v === null || v === undefined || v === "" ? "—" : Number(v).toLocaleString("es-CL", { style: "currency", currency, maximumFractionDigits: currency === "CLP" ? 0 : 2 });

export function downloadCsv(filename: string, rows: (string | number | null | undefined)[][]) {
  const esc = (v: any) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const blob = new Blob(["﻿" + rows.map((r) => r.map(esc).join(";")).join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Envío de archivos (multipart). */
export async function upload<T = any>(path: string, form: FormData): Promise<T> {
  if (!csrfToken()) await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  const res = await fetch(`/api${path}`, { method: "POST", body: form, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken(), Accept: "application/json" } });
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data);
  return data as T;
}
