#!/usr/bin/env bash
# Instalador alternativo autoextraíble (.sh) para distribuciones sin .deb/.rpm.
# Uso: build-sh.sh <dist/manager> <dist/payload> <versión> <salida.sh>
set -euo pipefail
MANAGER="$1"; PAYLOAD="$2"; VERSION="$3"; OUT="$4"
for f in "$MANAGER/bk-labstock-manager" "$MANAGER/bk-labstock-engine" "$PAYLOAD/docker-compose.yml"; do
  [ -s "$f" ] || { echo "ERROR: falta $f (construya primero el Manager y el payload)"; exit 1; }
done
HERE="$(cd "$(dirname "$0")" && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/bk-labstock"
cp -a "$MANAGER" "$STAGE/bk-labstock/manager"
cp -a "$PAYLOAD" "$STAGE/bk-labstock/payload"
cp "$HERE/bk-labstock-manager.desktop" "$HERE/bk-labstock.png" "$HERE/cl.bklab.labstock.policy" "$STAGE/bk-labstock/"
tar -C "$STAGE" -czf "$STAGE/archive.tar.gz" bk-labstock
SUM=$(sha256sum "$STAGE/archive.tar.gz" | cut -d' ' -f1)
cat > "$OUT" <<HEADER
#!/bin/sh
# BK-LabStock ${VERSION} — instalador autoextraíble para Linux.
# Doble clic (si su gestor de archivos permite ejecutar scripts) o: sh $(basename "$OUT")
# Copia BK-LabStock Manager en /opt/bk-labstock y abre el asistente gráfico.
set -e
EXPECTED="${SUM}"
SELF="\$(readlink -f "\$0")"
if [ "\$(id -u)" -ne 0 ]; then
  if command -v pkexec >/dev/null 2>&1; then exec pkexec env DISPLAY="\$DISPLAY" XAUTHORITY="\$XAUTHORITY" WAYLAND_DISPLAY="\$WAYLAND_DISPLAY" XDG_RUNTIME_DIR="\$XDG_RUNTIME_DIR" BKLAB_USER="\$(id -un)" sh "\$SELF" "\$@"; fi
  exec sudo BKLAB_USER="\$(id -un)" sh "\$SELF" "\$@"
fi
TMP="\$(mktemp -d)"
trap 'rm -rf "\$TMP"' EXIT
LINE=\$(awk '/^__ARCHIVO__\$/{print NR + 1; exit 0}' "\$SELF")
tail -n +"\$LINE" "\$SELF" > "\$TMP/a.tar.gz"
ACTUAL=\$(sha256sum "\$TMP/a.tar.gz" | cut -d' ' -f1)
if [ "\$ACTUAL" != "\$EXPECTED" ]; then echo "ERROR: el instalador está dañado (SHA-256 no coincide)."; exit 1; fi
tar -xzf "\$TMP/a.tar.gz" -C "\$TMP"
mkdir -p /opt/bk-labstock
rm -rf /opt/bk-labstock/manager /opt/bk-labstock/payload
cp -a "\$TMP/bk-labstock/manager" "\$TMP/bk-labstock/payload" /opt/bk-labstock/
install -m 644 "\$TMP/bk-labstock/bk-labstock-manager.desktop" /usr/share/applications/ 2>/dev/null || true
mkdir -p /usr/share/icons/hicolor/256x256/apps /usr/share/polkit-1/actions
install -m 644 "\$TMP/bk-labstock/bk-labstock.png" /usr/share/icons/hicolor/256x256/apps/bk-labstock.png
install -m 644 "\$TMP/bk-labstock/cl.bklab.labstock.policy" /usr/share/polkit-1/actions/
ln -sf /opt/bk-labstock/manager/bk-labstock-manager /usr/local/bin/bk-labstock-manager
ln -sf /opt/bk-labstock/manager/bk-labstock-engine /usr/local/bin/bk-labstock-engine
echo "BK-LabStock Manager ${VERSION} instalado en /opt/bk-labstock."
if [ -n "\${BKLAB_USER:-}" ] && [ "\${1:-}" != "--sin-asistente" ]; then
  su "\$BKLAB_USER" -c "DISPLAY='\$DISPLAY' XAUTHORITY='\$XAUTHORITY' WAYLAND_DISPLAY='\$WAYLAND_DISPLAY' XDG_RUNTIME_DIR='\$XDG_RUNTIME_DIR' /opt/bk-labstock/manager/bk-labstock-manager --wizard" >/dev/null 2>&1 &
fi
exit 0
__ARCHIVO__
HEADER
cat "$STAGE/archive.tar.gz" >> "$OUT"
chmod 755 "$OUT"
echo "Generado: $OUT"
