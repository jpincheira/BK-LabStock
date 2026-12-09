import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, ReactNode, useContext, useEffect } from "react";
import { api } from "./api";

export interface Me { id: number; username: string; email: string; first_name: string; last_name: string; is_superuser: boolean; permissions: string[]; default_section: number | null; section_ids: number[] | null; totp_enabled: boolean; must_setup_2fa: boolean; roles?: string[] }
export interface PublicInfo { app_name: string; lab_name: string; primary_color: string; needs_setup: boolean; version: string; setup_completed?: boolean; theme?: { logo?: string; favicon?: string; density?: string; font_scale?: number; secondary_color?: string; navy_color?: string; accent_color?: string; sidebar_style?: "institutional" | "light"; dark_default?: boolean }; icon?: { url: string; mime: string; version: string; source: "custom" | "theme" | "default"; width?: number | null; height?: number | null; filename?: string } }

interface Ctx { me: Me | null; info: PublicInfo; can: (perm: string) => boolean; refresh: () => Promise<void> }
const AuthContext = createContext<Ctx>(null as any);
export const useAuth = () => useContext(AuthContext);

export function applyPrimary(hex: string) {
  const m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
  if (m) document.documentElement.style.setProperty("--primary", m.slice(1).map((h) => parseInt(h, 16)).join(" "));
}

function applyIcon(url?: string) {
  if (!url) return;
  for (const rel of ["icon", "apple-touch-icon"]) {
    let link = document.querySelector<HTMLLinkElement>(`link[rel='${rel}']`);
    if (!link) { link = document.createElement("link"); link.rel = rel; document.head.appendChild(link); }
    if (link.getAttribute("href") !== url) link.href = url;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ["public-info"], queryFn: () => api<PublicInfo>("/public-info/") });
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me/").catch(() => null), enabled: !!info.data && !info.data.needs_setup });

  useEffect(() => {
    if (info.data) { applyPrimary(info.data.primary_color); document.title = info.data.app_name; applyIcon(info.data.icon?.url); }
  }, [info.data]);
  useEffect(() => {
    const h = () => qc.setQueryData(["me"], null);
    window.addEventListener("labstock:unauthenticated", h);
    return () => window.removeEventListener("labstock:unauthenticated", h);
  }, [qc]);

  if (info.isError) return <div className="p-10 text-center text-red-600">No fue posible conectar con el servidor. Verifique que el servicio esté en ejecución.</div>;
  if (!info.data || (me.isLoading && !info.data.needs_setup)) return <div className="p-10 text-center text-slate-500">Cargando…</div>;
  const user = me.data ?? null;
  const value: Ctx = {
    me: user,
    info: info.data,
    // «a+b» exige ambos permisos; «a|b» basta con uno.
    can: (perm) => !!user && perm.split("|").some((alt) => alt.split("+").every((p) => user.permissions.includes(p))),
    refresh: async () => { await qc.invalidateQueries({ queryKey: ["public-info"] }); await qc.invalidateQueries({ queryKey: ["me"] }); },
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
