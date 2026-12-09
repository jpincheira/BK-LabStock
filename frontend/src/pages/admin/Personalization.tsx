/** Centro de personalización: punto único para adaptar el sistema sin programar (sección 36). */
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { PageHeader } from "../../ui";
import { Integrations, MenuModules, SectionSettings, Terminology, Theme } from "./Appearance";
import AutomationsAdmin from "./AutomationsAdmin";
import FieldsAdmin from "./FieldsAdmin";
import ModulesAdmin from "./ModulesAdmin";

const TABS = [
  { key: "campos", label: "Campos y formularios" },
  { key: "modulos", label: "Módulos propios" },
  { key: "automatizaciones", label: "Automatizaciones" },
  { key: "terminologia", label: "Terminología" },
  { key: "menu", label: "Menú" },
  { key: "apariencia", label: "Apariencia" },
  { key: "secciones", label: "Ajustes por sección" },
  { key: "integraciones", label: "Integraciones" },
];

export default function Personalization() {
  const [sp, setSp] = useSearchParams();
  const tab = sp.get("tab") ?? "campos";
  const [entity, setEntity] = useState<string | undefined>(sp.get("entity") ?? undefined);
  const go = (t: string) => setSp({ tab: t }, { replace: true });
  return (
    <div>
      <PageHeader title="Personalización" subtitle="Adapte campos, formularios, módulos, flujos, automatizaciones, nombres y apariencia sin programar. Cada cambio queda versionado en el Historial de configuración." />
      <div role="tablist" className="mb-4 flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {TABS.map((t) => (
          <button key={t.key} role="tab" aria-selected={tab === t.key} onClick={() => go(t.key)}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === t.key ? "border-primary font-medium text-primary" : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400"}`}>{t.label}</button>
        ))}
      </div>
      {tab === "campos" && <FieldsAdmin initialEntity={entity} />}
      {tab === "modulos" && <ModulesAdmin onFields={(e) => { setEntity(e); go("campos"); }} />}
      {tab === "automatizaciones" && <AutomationsAdmin />}
      {tab === "terminologia" && <Terminology />}
      {tab === "menu" && <MenuModules />}
      {tab === "apariencia" && <Theme />}
      {tab === "secciones" && <SectionSettings />}
      {tab === "integraciones" && <Integrations />}
    </div>
  );
}
