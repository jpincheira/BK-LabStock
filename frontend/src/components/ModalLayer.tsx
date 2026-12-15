import { ReactNode, RefObject, useEffect, useRef } from "react";
import { createPortal } from "react-dom";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/**
 * Capa modal global (1.7.1). Se dibuja con un portal en `document.body`, fuera de cualquier contexto de apilamiento
 * de la aplicación (la barra lateral `sticky`, los gráficos, los encabezados fijos), de modo que su posición en la
 * jerarquía de capas no depende de dónde se abra. La jerarquía está definida una sola vez en `index.css` (`--z-*`).
 *
 * Mientras está abierta:
 * - el resto de la página queda `inert`: no recibe clics ni foco (tampoco el que piden por programa los campos de
 *   escaneo) y desaparece del árbol de accesibilidad;
 * - la página no se desplaza y el foco del teclado no sale de la ventana (Tab y Shift+Tab circulan dentro);
 * - las teclas que no van dirigidas a la ventana se descartan, para que una lectura de código de barras no
 *   dispare atajos ni operaciones en la pantalla de fondo;
 * - Escape y un clic en el fondo la cierran; al cerrar, el foco vuelve al elemento que la abrió.
 *
 * El portal conserva los contextos de React (sesión, personalización, consultas) y hereda el tema y las variables
 * CSS, que viven en `<html>`.
 */
export function ModalLayer({ onClose, labelledBy, panelRef, testId, children }: { onClose: () => void; labelledBy: string; panelRef: RefObject<HTMLElement | null>; testId?: string; children: ReactNode }) {
  const layerRef = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    const layer = layerRef.current!;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // Todo lo que no es la capa modal queda inerte (se recuerda lo que ya lo estaba, para no reactivarlo al cerrar).
    const background = Array.from(document.body.children).filter((el): el is HTMLElement => el instanceof HTMLElement && el !== layer && !el.inert);
    background.forEach((el) => { el.inert = true; });
    const { overflow, paddingRight } = document.body.style;
    const scrollbar = window.innerWidth - document.documentElement.clientWidth;
    document.body.style.overflow = "hidden";
    if (scrollbar > 0) document.body.style.paddingRight = `${scrollbar}px`; // evita el salto al ocultar la barra
    const focusPanel = () => panelRef.current?.focus({ preventScroll: true });
    focusPanel();

    const onKey = (e: KeyboardEvent) => {
      const panel = panelRef.current;
      if (!panel) return;
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close.current(); return; }
      if (e.key === "Tab") {
        const items = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => !el.closest("[hidden], [inert]"));
        const active = document.activeElement as HTMLElement | null;
        const i = active ? items.indexOf(active) : -1;
        e.preventDefault();
        if (!items.length) focusPanel();
        else items[e.shiftKey ? (i <= 0 ? items.length - 1 : i - 1) : (i === -1 || i === items.length - 1 ? 0 : i + 1)].focus();
        return;
      }
      // Tecla dirigida a la pantalla de fondo (o a nadie): se descarta y no llega a los atajos globales.
      if (!(e.target instanceof Node) || !panel.contains(e.target)) { e.preventDefault(); e.stopPropagation(); focusPanel(); return; }
      // Con el foco en el marco de la ventana (no en un control), ninguna tecla hace nada: un lector de códigos
      // «teclea» y pulsa Enter, y eso no debe activar ni cerrar nada.
      if (e.target === panel && !e.ctrlKey && !e.metaKey && !e.altKey && !/^(Arrow|Page|Home|End)/.test(e.key)) { e.preventDefault(); e.stopPropagation(); }
    };
    const onFocus = (e: FocusEvent) => { if (panelRef.current && e.target instanceof Node && !panelRef.current.contains(e.target)) focusPanel(); };
    window.addEventListener("keydown", onKey, true);
    document.addEventListener("focusin", onFocus);
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.removeEventListener("focusin", onFocus);
      background.forEach((el) => { el.inert = false; });
      document.body.style.overflow = overflow;
      document.body.style.paddingRight = paddingRight;
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, [panelRef]);

  return createPortal(
    <div ref={layerRef} data-testid={testId} role="dialog" aria-modal="true" aria-labelledby={labelledBy}
      className="modal-layer" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      {children}
    </div>,
    document.body,
  );
}
