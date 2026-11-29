import { useQuery } from "@tanstack/react-query";
import { Paperclip, Trash2, Upload } from "lucide-react";
import { useRef, useState } from "react";
import { describeError, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { ErrorNote, useToast } from "../ui";

export const KINDS: Record<string, string> = { invoice: "Factura", delivery_note: "Guía de despacho", coa: "Certificado de análisis", datasheet: "Ficha técnica / inserto", sds: "Hoja de seguridad", image: "Imagen", quote: "Cotización", other: "Otro" };

function csrf() { return document.cookie.split("; ").find((c) => c.startsWith("csrftoken="))?.split("=")[1] ?? ""; }

/** Lista de adjuntos de un registro, con subida (si `canManage`) y descarga. */
export function Attachments({ entity, id, canManage, kinds, title = "Documentos adjuntos" }: { entity: string; id: number; canManage: boolean; kinds?: string[]; title?: string }) {
  const toast = useToast();
  const { me } = useAuth();
  const q = useQuery({ queryKey: ["attachments", entity, id], queryFn: async () => { const r = await fetch(`/api/attachments/?entity=${entity}&object_id=${id}`, { credentials: "same-origin" }); if (!r.ok) throw new Error(describeError(await r.json().catch(() => null)) || `Error ${r.status}`); return r.json(); } });
  const input = useRef<HTMLInputElement>(null);
  const [kind, setKind] = useState((kinds ?? Object.keys(KINDS))[0]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const upload = async (file: File) => {
    setBusy(true); setError("");
    try {
      if (!csrf()) await fetch("/api/auth/csrf/", { credentials: "same-origin" });
      const fd = new FormData();
      fd.append("entity", entity); fd.append("object_id", String(id)); fd.append("kind", kind); fd.append("file", file);
      const r = await fetch("/api/attachments/", { method: "POST", body: fd, credentials: "same-origin", headers: { "X-CSRFToken": csrf() } });
      if (!r.ok) throw new Error(describeError(await r.json().catch(() => null)) || `Error ${r.status}`);
      toast("ok", `«${file.name}» adjuntado.`); q.refetch();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); if (input.current) input.current.value = ""; }
  };
  const remove = async (a: any) => {
    const r = await fetch(`/api/attachments/${a.id}/`, { method: "DELETE", credentials: "same-origin", headers: { "X-CSRFToken": csrf() } });
    if (r.ok) { toast("ok", "Adjunto eliminado."); q.refetch(); } else setError(describeError(await r.json().catch(() => null)));
  };
  const rows: any[] = q.data ?? [];
  void me;
  return (
    <section className="space-y-2" aria-label={title}>
      <h3 className="flex items-center gap-1.5 text-sm font-semibold"><Paperclip size={15} />{title}</h3>
      {q.isError && <ErrorNote>{(q.error as Error).message}</ErrorNote>}
      {rows.filter((a) => a.is_image).length > 0 && (
        <div className="flex flex-wrap gap-2">{rows.filter((a) => a.is_image).map((a) => <a key={a.id} href={a.url} target="_blank" rel="noopener"><img src={a.url} alt={a.original_name} className="h-20 w-20 rounded border object-cover" /></a>)}</div>
      )}
      {rows.length ? (
        <ul className="divide-y divide-slate-100 rounded border border-slate-200 text-sm dark:divide-slate-800 dark:border-slate-700">
          {rows.map((a) => (
            <li key={a.id} className="flex items-center justify-between gap-2 px-2 py-1.5">
              <span className="min-w-0"><a className="text-primary hover:underline" href={a.url} target="_blank" rel="noopener">{a.original_name}</a> <span className="text-xs text-slate-500">· {a.kind_label} · {(a.size / 1024).toFixed(0)} KiB · {a.uploaded_by_name} · {fmtDateTime(a.uploaded_at)}</span></span>
              {canManage && <button type="button" aria-label={`Eliminar ${a.original_name}`} className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800" onClick={() => remove(a)}><Trash2 size={14} /></button>}
            </li>
          ))}
        </ul>
      ) : !q.isLoading && <p className="text-xs text-slate-500">Sin documentos adjuntos.</p>}
      {canManage && (
        <div className="flex flex-wrap items-center gap-2">
          <select className="input w-auto py-1 text-sm" aria-label="Tipo de documento" value={kind} onChange={(e) => setKind(e.target.value)}>{(kinds ?? Object.keys(KINDS)).map((k) => <option key={k} value={k}>{KINDS[k]}</option>)}</select>
          <input ref={input} type="file" className="hidden" aria-label="Archivo a adjuntar" accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.xlsx,.xls,.csv,.docx,.doc,.txt,.xml,.odt,.ods" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <button type="button" disabled={busy} className="inline-flex items-center gap-1 rounded border px-2 py-1 text-sm hover:bg-slate-50 disabled:opacity-50 dark:hover:bg-slate-800" onClick={() => input.current?.click()}><Upload size={14} />{busy ? "Subiendo…" : "Adjuntar archivo"}</button>
          <span className="text-xs text-slate-500">PDF, imágenes, Excel, Word; máx. 10 MB.</span>
        </div>
      )}
      <ErrorNote>{error}</ErrorNote>
    </section>
  );
}
