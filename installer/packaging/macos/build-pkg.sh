#!/usr/bin/env bash
# macOS (.pkg) — PREPARADO, NO PUBLICADO: no se ha comprobado en un Mac real (ver registro de pruebas).
# Uso (en macOS): build-pkg.sh <dist/manager> <dist/payload> <versión> <salida.pkg>
set -euo pipefail
MANAGER="$1"; PAYLOAD="$2"; VERSION="$3"; OUT="$4"
ROOT="$(mktemp -d)"
DEST="$ROOT/Library/Application Support/BK-LabStock"
mkdir -p "$DEST"
cp -R "$MANAGER" "$DEST/manager"
cp -R "$PAYLOAD" "$DEST/payload"
pkgbuild --root "$ROOT" --identifier cl.bklab.labstock --version "$VERSION" --install-location / "$OUT"
echo "Generado (sin pruebas): $OUT"
