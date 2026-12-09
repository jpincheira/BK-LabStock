/** Recorridos guiados (37.7): bienvenida para usuarios nuevos y recorrido de cada pantalla bajo demanda. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { usePersonalization } from "../custom";
import { Button } from "../ui";

interface Step { title: string; text: string; target?: string }

const WELCOME: Step[] = [
  { title: "Bienvenido", text: "Este recorrido breve le muestra cómo moverse por el sistema. Puede repetirlo cuando quiera con el botón de brújula de la barra superior." },
  { title: "Menú", text: "Aquí están los módulos a los que tiene acceso según su rol. Puede contraer el menú con el botón superior.", target: "[data-tour='menu']" },
  { title: "Notificaciones", text: "La campana muestra alertas de vencimientos, stock crítico, aprobaciones y tareas.", target: "[data-tour='bell']" },
  { title: "Ayuda contextual", text: "El signo de interrogación abre el manual en la sección de la pantalla en que se encuentra.", target: "[data-tour='help']" },
  { title: "Listo", text: "Cada pantalla tiene su propio recorrido. Ábralo con la brújula cuando la use por primera vez." },
];

const PAGE_TOURS: Record<string, Step[]> = {
  "/consumos": [
    { title: "Registrar consumos", text: "Lea el código del reactivo con el lector o la cámara. Si el código identifica un único lote, se descuenta de inmediato." },
    { title: "Rotación FEFO", text: "Si existe un lote que vence antes, el sistema lo advierte. Continuar con otro lote requiere permiso y justificación." },
    { title: "Corregir", text: "Un consumo erróneo no se borra: se revierte desde Movimientos, quedando ambos registros." },
  ],
  "/ingresos": [
    { title: "Registrar un ingreso", text: "Elija la sección, el proveedor y, si corresponde, la orden de compra. Agregue cada lote con su vencimiento y cantidad." },
    { title: "Etiquetas", text: "Al guardar puede imprimir las etiquetas con código interno para cada envase." },
  ],
  "/inventario": [
    { title: "Existencias", text: "Cada fila es un lote en una ubicación. Los colores indican vencidos, próximos a vencer y en cuarentena." },
    { title: "Vistas guardadas", text: "Guarde combinaciones de filtros con «Vistas» y elija columnas con «Columnas»." },
  ],
  "/personalizacion": [
    { title: "Personalización", text: "Desde aquí se adapta el sistema sin programar. Cada cambio queda en el Historial de configuración y puede revertirse." },
    { title: "Campos y formularios", text: "Agregue campos a productos, lotes, ingresos y más; arrástrelos para ordenar el formulario y use condiciones para mostrarlos solo cuando corresponda." },
    { title: "Módulos propios", text: "Cree registros nuevos (mantenciones, controles, no conformidades) con su flujo de estados y permisos." },
    { title: "Automatizaciones", text: "Defina reglas del tipo «cuando ocurra X y se cumpla Y, hacer Z»: notificar, enviar correo, crear tareas o solicitudes de compra." },
  ],
  "/tableros": [
    { title: "Tableros", text: "Cree tableros con indicadores, gráficos y listas. Los datos se limitan a sus secciones y permisos." },
  ],
};

export default function Tour() {
  const { me } = useAuth();
  const p = usePersonalization();
  const qc = useQueryClient();
  const { pathname } = useLocation();
  const pref = useQuery({ queryKey: ["ui-pref", "tour"], queryFn: () => api<{ seen?: boolean }>("/ui-preferences/tour/"), enabled: !!me, staleTime: Infinity });
  const [steps, setSteps] = useState<Step[] | null>(null);
  const [i, setI] = useState(0);
  useEffect(() => {
    if (pref.data && !pref.data.seen && p.tours_enabled !== false) { setSteps(WELCOME); setI(0); }
  }, [pref.data, p.tours_enabled]);
  useEffect(() => {
    const h = () => { setSteps(PAGE_TOURS[pathname] ?? WELCOME); setI(0); };
    window.addEventListener("labstock:tour", h);
    return () => window.removeEventListener("labstock:tour", h);
  }, [pathname]);
  const step = steps?.[i];
  useEffect(() => {
    document.querySelectorAll(".tour-target").forEach((e) => e.classList.remove("tour-target"));
    if (step?.target) document.querySelector(step.target)?.classList.add("tour-target");
  }, [step]);
  if (!steps || !step) return null;
  const finish = () => {
    setSteps(null);
    document.querySelectorAll(".tour-target").forEach((e) => e.classList.remove("tour-target"));
    if (!pref.data?.seen) { api("/ui-preferences/tour/", { method: "PUT", body: { seen: true } }).catch(() => undefined); qc.setQueryData(["ui-pref", "tour"], { seen: true }); }
  };
  return (
    <div role="dialog" aria-label={`Recorrido: ${step.title}`} className="card fixed bottom-6 left-1/2 z-50 w-[min(92vw,26rem)] -translate-x-1/2 p-4 shadow-xl">
      <div className="mb-1 text-xs text-slate-500">Paso {i + 1} de {steps.length}</div>
      <h2 className="font-semibold">{step.title}</h2>
      <p className="mt-1 text-sm">{step.text}</p>
      <div className="mt-3 flex justify-between gap-2">
        <Button variant="ghost" onClick={finish}>Omitir</Button>
        <div className="flex gap-2">
          {i > 0 && <Button variant="secondary" onClick={() => setI(i - 1)}>Anterior</Button>}
          {i < steps.length - 1 ? <Button onClick={() => setI(i + 1)}>Siguiente</Button> : <Button onClick={finish}>Terminar</Button>}
        </div>
      </div>
    </div>
  );
}
