#!/usr/bin/env bash
# Paquete .deb (Ubuntu 24.04 / Debian 12): BK-LabStock Manager + programa (payload).
# Uso: build-deb.sh <dist/manager> <dist/payload> <versión> <salida.deb>
set -euo pipefail
MANAGER="$1"; PAYLOAD="$2"; VERSION="$3"; OUT="$4"
for f in "$MANAGER/bk-labstock-manager" "$MANAGER/bk-labstock-engine" "$PAYLOAD/docker-compose.yml"; do
  [ -s "$f" ] || { echo "ERROR: falta $f (construya primero el Manager y el payload)"; exit 1; }
done
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(mktemp -d)"
chmod 755 "$ROOT"
trap 'rm -rf "$ROOT"' EXIT
mkdir -p "$ROOT/DEBIAN" "$ROOT/opt/bk-labstock" "$ROOT/usr/bin" "$ROOT/usr/share/applications" \
         "$ROOT/usr/share/icons/hicolor/256x256/apps" "$ROOT/usr/share/polkit-1/actions" "$ROOT/usr/share/doc/bk-labstock"
cp -a "$MANAGER" "$ROOT/opt/bk-labstock/manager"
cp -a "$PAYLOAD" "$ROOT/opt/bk-labstock/payload"
ln -s /opt/bk-labstock/manager/bk-labstock-manager "$ROOT/usr/bin/bk-labstock-manager"
ln -s /opt/bk-labstock/manager/bk-labstock-engine "$ROOT/usr/bin/bk-labstock-engine"
install -m 644 "$HERE/bk-labstock-manager.desktop" "$ROOT/usr/share/applications/"
install -m 644 "$HERE/bk-labstock.png" "$ROOT/usr/share/icons/hicolor/256x256/apps/bk-labstock.png"
install -m 644 "$HERE/cl.bklab.labstock.policy" "$ROOT/usr/share/polkit-1/actions/"
cp "$PAYLOAD/docs/instalador/01_MANUAL_DE_INSTALACION.md" "$ROOT/usr/share/doc/bk-labstock/" 2>/dev/null || true
SIZE=$(du -sk "$ROOT" | cut -f1)
ARCH=$(dpkg --print-architecture)
cat > "$ROOT/DEBIAN/control" <<CTRL
Package: bk-labstock
Version: ${VERSION}
Section: science
Priority: optional
Architecture: ${ARCH}
Maintainer: BKLAB <soporte@bklab.cl>
Installed-Size: ${SIZE}
Depends: pkexec | policykit-1, libegl1, libgl1, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-xkb1, libfontconfig1, libdbus-1-3, xdg-utils
Recommends: gnupg, ca-certificates
Description: BK-LabStock: inventario de reactivos de laboratorio clínico (instalador y Manager)
 Instala BK-LabStock Manager, que guía la instalación gráfica de BK-LabStock (Docker se instala
 automáticamente desde la fuente oficial si falta) y permite iniciar, respaldar, restaurar,
 actualizar, reparar, resetear y desinstalar. Abra «BK-LabStock Manager» desde el menú de aplicaciones.
CTRL
cat > "$ROOT/DEBIAN/postinst" <<'POST'
#!/bin/sh
set -e
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
command -v update-desktop-database >/dev/null && update-desktop-database -q || true
echo "BK-LabStock Manager instalado. Ábralo desde el menú de aplicaciones para instalar o administrar BK-LabStock."
exit 0
POST
cat > "$ROOT/DEBIAN/prerm" <<'PRERM'
#!/bin/sh
# Quitar el paquete NO elimina instancias ni datos: use «Desinstalar» en BK-LabStock Manager antes si lo desea.
if [ -f /etc/bk-labstock/registry.json ] && grep -q '"instances": {[^}]' /etc/bk-labstock/registry.json 2>/dev/null; then
  echo "Aviso: hay instancias de BK-LabStock registradas; sus datos y contenedores se conservan."
fi
exit 0
PRERM
chmod 755 "$ROOT/DEBIAN/postinst" "$ROOT/DEBIAN/prerm"
find "$ROOT/opt" -type d -exec chmod 755 {} +
dpkg-deb --root-owner-group --build "$ROOT" "$OUT"
echo "Generado: $OUT"
