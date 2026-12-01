import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Download, FileSpreadsheet, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { MouseEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Button, ErrorNote, Field, Modal, PageHeader, useToast } from "../ui";

interface Section { id: string; title: string; level: number; text: string }
interface Doc { slug: string; title: string; html: string; pdf: string; sections: Section[] }
interface Manuals { version: string; docs: Doc[] }
interface Article { id: number; title: string; kind: string; module: string; body: string; position: number; is_active: boolean; updated_at: string; updated_by_name: string }

const KINDS: Record<string, string> = { procedure: "Procedimiento", faq: "Pregunta frecuente", tutorial: "Tutorial" };
const norm = (s: string) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

function snippet(text: string, terms: string[]) {
  const n = norm(text);
  const at = Math.max(0, Math.min(...terms.map((t) => n.indexOf(t)).filter((i) => i >= 0)) - 60);
  return (at > 0 ? "…" : "") + text.slice(at, at + 200) + (text.length > at + 200 ? "…" : "");
}

function ArticleForm({ article, onClose }: { article: Partial<Article>; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState<Partial<Article>>({ kind: "procedure", module: "", body: "", position: 0, is_active: true, ...article });
  const [error, setError] = useState("");
  const save = async () => {
    try {
      await api(v.id ? `/help-articles/${v.id}/` : "/help-articles/", { method: v.id ? "PATCH" : "POST", body: v });
      toast("ok", "Artículo guardado."); qc.invalidateQueries({ queryKey: ["help-articles"] }); onClose();
    } catch (e) { setError((e as Error).message); }
  };
  return (
    <Modal title={v.id ? "Editar artículo" : "Nuevo artículo"} onClose={onClose} wide>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Título" required className="sm:col-span-2"><input className="input" name="title" value={v.title ?? ""} onChange={(e) => setV({ ...v, title: e.target.value })} /></Field>
        <Field label="Tipo"><select className="input" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>{Object.entries(KINDS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></Field>
        <Field label="Módulo" hint="p. ej. Consumos, Ingresos, Calidad"><input className="input" name="module" value={v.module ?? ""} onChange={(e) => setV({ ...v, module: e.target.value })} /></Field>
        <Field label="Contenido" required className="sm:col-span-2" hint="Texto simple; los saltos de línea se respetan."><textarea className="input min-h-48 font-mono text-sm" name="body" value={v.body ?? ""} onChange={(e) => setV({ ...v, body: e.target.value })} /></Field>
        <Field label="Orden"><input type="number" min="0" className="input" value={v.position ?? 0} onChange={(e) => setV({ ...v, position: Number(e.target.value) })} /></Field>
        <label className="flex items-center gap-2 self-end py-2 text-sm"><input type="checkbox" checked={!!v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} />Visible para los usuarios</label>
      </div>
      <ErrorNote>{error}</ErrorNote>
      <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button onClick={save} disabled={!v.title || !v.body}>Guardar</Button></div>
    </Modal>
  );
}

export default function Help() {
  const { info, can } = useAuth();
  const { slug } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const manage = can("help.manage");
  const manuals = useQuery({ queryKey: ["manuals"], queryFn: async () => { const r = await fetch("/manuales/index.json"); if (!r.ok) throw new Error("No se encontraron los manuales."); return (await r.json()) as Manuals; }, staleTime: Infinity });
  const articles = useQuery({ queryKey: ["help-articles"], queryFn: () => api<Article[]>("/help-articles/") });
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<Partial<Article> | null>(null);
  const content = useRef<HTMLDivElement>(null);

  const docs = manuals.data?.docs ?? [];
  const doc = docs.find((d) => d.slug === slug);
  const articleId = slug?.startsWith("articulo-") ? Number(slug.slice(9)) : null;
  const article = articles.data?.find((a) => a.id === articleId);

  useEffect(() => {
    const id = decodeURIComponent(location.hash.slice(1));
    if (id) document.getElementById(id)?.scrollIntoView({ block: "start" });
    else window.scrollTo(0, 0);
  }, [slug, location.hash, doc]);

  const results = useMemo(() => {
    const terms = norm(q).split(/\s+/).filter((t) => t.length > 1);
    if (!terms.length) return null;
    const hits: { to: string; title: string; where: string; text: string; score: number }[] = [];
    for (const d of docs) for (const s of d.sections) {
      const hay = norm(`${s.title} ${s.text}`);
      if (terms.every((t) => hay.includes(t))) hits.push({ to: `/ayuda/${d.slug}#${s.id}`, title: s.title, where: d.title, text: snippet(s.text, terms), score: terms.filter((t) => norm(s.title).includes(t)).length });
    }
    for (const a of articles.data ?? []) {
      const hay = norm(`${a.title} ${a.module} ${a.body}`);
      if (terms.every((t) => hay.includes(t))) hits.push({ to: `/ayuda/articulo-${a.id}`, title: a.title, where: `Laboratorio · ${a.module || KINDS[a.kind]}`, text: snippet(a.body, terms), score: 5 });
    }
    return hits.sort((a, b) => b.score - a.score).slice(0, 40);
  }, [q, docs, articles.data]);

  // Los enlaces internos de los manuales navegan dentro de la aplicación.
  const onContentClick = (e: MouseEvent) => {
    const a = (e.target as HTMLElement).closest("a");
    const href = a?.getAttribute("href");
    if (href?.startsWith("/ayuda/")) { e.preventDefault(); navigate(href); }
    else if (href?.startsWith("#")) { e.preventDefault(); navigate(`${location.pathname}${href}`); }
  };

  const remove = async (a: Article) => {
    try { await api(`/help-articles/${a.id}/`, { method: "DELETE" }); toast("ok", "Artículo eliminado."); qc.invalidateQueries({ queryKey: ["help-articles"] }); navigate("/ayuda"); }
    catch (e) { toast("error", (e as Error).message); }
  };

  const byModule = (articles.data ?? []).reduce<Record<string, Article[]>>((acc, a) => { (acc[a.module || "General"] ||= []).push(a); return acc; }, {});

  return (
    <div className="space-y-4">
      <PageHeader title="Ayuda" subtitle={`Manuales de LabStock Manager ${info.version} y procedimientos del laboratorio`}>
        {manage && <Button onClick={() => setEdit({})}><Plus size={16} />Nuevo artículo</Button>}
      </PageHeader>
      <div className="grid gap-5 lg:grid-cols-[18rem_1fr]">
        <aside className="space-y-4">
          <div className="relative">
            <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
            <input className="input pl-9" placeholder="Buscar en la ayuda…" aria-label="Buscar en la ayuda" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <nav className="card divide-y divide-slate-100 text-sm dark:divide-slate-800" aria-label="Manuales">
            <div className="px-3 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Manuales</div>
            {manuals.isError && <p className="p-3 text-red-600">{(manuals.error as Error).message}</p>}
            {docs.map((d) => (
              <Link key={d.slug} to={`/ayuda/${d.slug}`} className={`block px-3 py-1.5 hover:bg-slate-50 dark:hover:bg-slate-800 ${d.slug === slug ? "font-semibold text-primary" : ""}`}>{d.title}</Link>
            ))}
          </nav>
          <nav className="card divide-y divide-slate-100 text-sm dark:divide-slate-800" aria-label="Artículos del laboratorio">
            <div className="px-3 py-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Del laboratorio</div>
            {!articles.data?.length && <p className="px-3 py-2 text-slate-500">{manage ? "Agregue procedimientos propios con «Nuevo artículo»." : "Aún no hay artículos."}</p>}
            {Object.entries(byModule).map(([mod, list]) => (
              <div key={mod} className="py-1">
                <div className="px-3 pt-1 text-xs text-slate-400">{mod}</div>
                {list.map((a) => <Link key={a.id} to={`/ayuda/articulo-${a.id}`} className={`block px-3 py-1 hover:bg-slate-50 dark:hover:bg-slate-800 ${a.id === articleId ? "font-semibold text-primary" : ""} ${a.is_active ? "" : "italic text-slate-400"}`}>{a.title}{a.is_active ? "" : " (oculto)"}</Link>)}
              </div>
            ))}
          </nav>
          <div className="card space-y-1 p-3 text-sm">
            <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">Descargas</div>
            <a className="flex items-center gap-2 text-primary hover:underline" href="/manuales/protocolo_validacion.xlsx" download><FileSpreadsheet size={15} />Protocolo de validación (Excel)</a>
            {doc && <a className="flex items-center gap-2 text-primary hover:underline" href={doc.pdf} download><Download size={15} />Este manual en PDF</a>}
            {doc && <a className="flex items-center gap-2 text-primary hover:underline" href={`/manuales/html/${doc.slug}.html`} target="_blank" rel="noopener"><BookOpen size={15} />Versión para imprimir</a>}
          </div>
        </aside>

        <section className="card min-w-0 p-6" aria-live="polite">
          {results ? (
            <div className="space-y-3">
              <h2 className="text-lg font-semibold">{results.length ? `${results.length} resultado(s) para «${q}»` : `Sin resultados para «${q}»`}</h2>
              {results.map((r) => (
                <Link key={r.to} to={r.to} onClick={() => setQ("")} className="block rounded border border-slate-200 p-3 hover:border-primary dark:border-slate-700">
                  <div className="font-medium text-primary">{r.title}</div>
                  <div className="text-xs text-slate-500">{r.where}</div>
                  <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">{r.text}</p>
                </Link>
              ))}
            </div>
          ) : article ? (
            <article className="space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div><h1 className="text-2xl font-semibold text-primary">{article.title}</h1><p className="text-xs text-slate-500">{KINDS[article.kind]}{article.module ? ` · ${article.module}` : ""} · actualizado por {article.updated_by_name || "—"}</p></div>
                {manage && <div className="flex gap-1"><Button variant="ghost" onClick={() => setEdit(article)} aria-label="Editar artículo"><Pencil size={15} /></Button><Button variant="ghost" onClick={() => remove(article)} aria-label="Eliminar artículo"><Trash2 size={15} /></Button></div>}
              </div>
              <div className="whitespace-pre-wrap text-sm leading-relaxed">{article.body}</div>
            </article>
          ) : doc ? (
            // Contenido generado desde los manuales del propio programa (docs/), no desde datos de usuarios.
            <div ref={content} onClick={onContentClick} className="manual" dangerouslySetInnerHTML={{ __html: doc.html }} />
          ) : (
            <div className="space-y-4">
              <h2 className="text-lg font-semibold">Centro de ayuda</h2>
              <p className="text-sm">Busque arriba a la izquierda o elija un manual. En cada pantalla, el icono <strong>?</strong> del encabezado abre la ayuda de esa sección.</p>
              <div className="grid gap-3 sm:grid-cols-2">
                {[["12_MANUAL_USUARIO", "Manual de usuario: ingresos, consumos, transferencias, inventario físico…"], ["16_RESOLUCION_DE_PROBLEMAS", "Preguntas frecuentes y resolución de problemas"], ["00_INICIO_RAPIDO", "Instalación rápida"], ["CAMBIOS", `Novedades de la versión ${info.version}`]].map(([s, t]) => (
                  <Link key={s} to={`/ayuda/${s}`} className="rounded border border-slate-200 p-3 text-sm hover:border-primary dark:border-slate-700">{t}</Link>
                ))}
              </div>
              <p className="text-xs text-slate-500">Versión instalada: {info.version}{manuals.data && manuals.data.version !== info.version ? ` (manuales de la versión ${manuals.data.version})` : ""}</p>
            </div>
          )}
        </section>
      </div>
      {edit && <ArticleForm article={edit} onClose={() => setEdit(null)} />}
    </div>
  );
}
