import { useQuery } from "@tanstack/react-query";
import { Beaker, Boxes, Calendar, ClipboardCheck, ClipboardList, Cpu, FileText, FlaskConical, Gauge, HeartPulse, Microscope, Package, Shield, Snowflake, Thermometer, Truck, Users, Wrench, LucideIcon } from "lucide-react";
import { api } from "../api";
import { useAuth } from "../auth";
import { LOCKED_ROUTES, NAV, NavItem } from "../nav";

/** Clave estable de un grupo del menú (su nombre original, aunque la personalización cambie el texto visible). */
export type EffectiveNavGroup = { key: string; group: string; icon?: LucideIcon; items: (NavItem & { _pos: number })[] };
import { usePersonalization, useTerm } from ".";

export interface CustomModule { id: number; code: string; name: string; description: string; icon: string; menu_position: number; number_prefix: string; section_scoped: boolean; statuses: Status[]; transitions: Transition[]; is_active: boolean; archived: boolean; record_count: number; can: { view: boolean; manage: boolean; approve: boolean } }
export interface Status { key: string; label: string; color?: string; initial?: boolean; final?: boolean; kind?: string }
export interface Transition { from: string; to: string; label?: string; perm?: string; require_comment?: boolean; notify?: string; condition?: string }

export const MODULE_ICONS: Record<string, LucideIcon> = {
  Boxes, Beaker, Calendar, ClipboardCheck, ClipboardList, Cpu, FileText, FlaskConical, Gauge, HeartPulse, Microscope, Package,
  Shield, Snowflake, Thermometer, Truck, Users, Wrench,
};
export const iconByName = (name: string): LucideIcon => MODULE_ICONS[name] ?? Boxes;

export function useCustomModules(enabled = true) {
  const q = useQuery({ queryKey: ["custom-modules"], queryFn: () => api<CustomModule[]>("/custom-modules/"), enabled, staleTime: 60_000 });
  return q.data ?? [];
}

/** Menú efectivo: permisos, módulos desactivados o renombrados, orden propio y módulos personalizados. */
export function useNavGroups(): EffectiveNavGroup[] {
  const { me, can } = useAuth();
  const p = usePersonalization();
  const t = useTerm();
  const modules = useCustomModules(!!me);
  // Módulo de muestras desactivado: se oculta (salvo su configuración, para poder reactivarlo).
  const samples = useQuery({ queryKey: ["samples-status"], queryFn: () => api<{ enabled: boolean }>("/samples/status/"), enabled: !!me, staleTime: 60_000 });
  const samplesOff = samples.data?.enabled === false;
  const cfg = p.modules || {};
  const myRoles = me?.roles ?? [];
  const visible = (i: NavItem) => {
    if (i.perm && !can(i.perm)) return false;
    if (samplesOff && i.to.startsWith("/muestras") && i.to !== "/muestras/configuracion") return false;
    const c = cfg[i.to];
    if (!c || LOCKED_ROUTES.includes(i.to)) return true;
    if (c.enabled === false) return false;
    if (c.roles?.length && !me?.is_superuser && !c.roles.some((r) => myRoles.includes(r))) return false;
    return true;
  };
  const groups: EffectiveNavGroup[] = NAV.map((g) => ({
    key: g.group, group: t(g.group), icon: g.icon,
    items: g.items.filter(visible)
      .map((i, idx) => ({ ...i, label: cfg[i.to]?.label || t(i.label), _pos: cfg[i.to]?.position ?? idx * 10 }))
      .sort((a, b) => a._pos - b._pos),
  }));
  const mods = modules.filter((m) => m.is_active && m.can.view).sort((a, b) => a.menu_position - b.menu_position || a.name.localeCompare(b.name));
  if (mods.length) {
    const items = mods.map((m) => ({ to: `/m/${m.code}`, label: m.name, icon: iconByName(m.icon), perm: "", _pos: m.menu_position }));
    groups.splice(1, 0, { key: "Módulos", group: "Módulos", icon: Boxes, items });
  }
  return groups.filter((g) => g.items.length);
}
