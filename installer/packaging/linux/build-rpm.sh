#!/usr/bin/env bash
# Paquete .rpm (Fedora / RHEL y compatibles). Uso: build-rpm.sh <dist/manager> <dist/payload> <versión> <salida.rpm>
set -euo pipefail
MANAGER="$(realpath "$1")"; PAYLOAD="$(realpath "$2")"; VERSION="$3"; OUT="$(realpath -m "$4")"
for f in "$MANAGER/bk-labstock-manager" "$MANAGER/bk-labstock-engine" "$PAYLOAD/docker-compose.yml"; do
  [ -s "$f" ] || { echo "ERROR: falta $f (construya primero el Manager y el payload)"; exit 1; }
done
HERE="$(cd "$(dirname "$0")" && pwd)"
TOP="$(mktemp -d)"
trap 'rm -rf "$TOP"' EXIT
mkdir -p "$TOP"/{BUILD,RPMS,SOURCES,SPECS,SRPMS,BUILDROOT}
cat > "$TOP/SPECS/bk-labstock.spec" <<SPEC
Name: bk-labstock
Version: ${VERSION}
Release: 1
Summary: BK-LabStock: inventario de reactivos de laboratorio clínico (instalador y Manager)
License: Propietaria
URL: https://github.com/jpincheira/bk-labstock
AutoReqProv: no
Requires: polkit, mesa-libEGL, libxkbcommon-x11, xcb-util-cursor, fontconfig, xdg-utils

%description
BK-LabStock Manager guía la instalación gráfica de BK-LabStock y permite iniciar, respaldar,
restaurar, actualizar, reparar, resetear y desinstalar.

%install
mkdir -p %{buildroot}/opt/bk-labstock %{buildroot}/usr/bin %{buildroot}/usr/share/applications \
         %{buildroot}/usr/share/icons/hicolor/256x256/apps %{buildroot}/usr/share/polkit-1/actions
cp -a ${MANAGER} %{buildroot}/opt/bk-labstock/manager
cp -a ${PAYLOAD} %{buildroot}/opt/bk-labstock/payload
ln -s /opt/bk-labstock/manager/bk-labstock-manager %{buildroot}/usr/bin/bk-labstock-manager
ln -s /opt/bk-labstock/manager/bk-labstock-engine %{buildroot}/usr/bin/bk-labstock-engine
install -m 644 ${HERE}/bk-labstock-manager.desktop %{buildroot}/usr/share/applications/
install -m 644 ${HERE}/bk-labstock.png %{buildroot}/usr/share/icons/hicolor/256x256/apps/bk-labstock.png
install -m 644 ${HERE}/cl.bklab.labstock.policy %{buildroot}/usr/share/polkit-1/actions/

%files
/opt/bk-labstock
/usr/bin/bk-labstock-manager
/usr/bin/bk-labstock-engine
/usr/share/applications/bk-labstock-manager.desktop
/usr/share/icons/hicolor/256x256/apps/bk-labstock.png
/usr/share/polkit-1/actions/cl.bklab.labstock.policy
SPEC
rpmbuild --define "_topdir $TOP" --define "__strip /bin/true" --define "_build_id_links none" -bb "$TOP/SPECS/bk-labstock.spec" >/dev/null
cp "$TOP"/RPMS/*/bk-labstock-*.rpm "$OUT"
echo "Generado: $OUT"
