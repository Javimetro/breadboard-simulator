#!/usr/bin/env bash
# Publica simulador.html en GitHub Pages: https://javimetro.github.io/simulador/
# (repo público Javimetro/Javimetro.github.io, como /simulador/index.html). Este repo sigue privado.
set -euo pipefail
cd "$(dirname "$0")/.."
SITE=".deploy/site"
if [ ! -d "$SITE/.git" ]; then
  mkdir -p .deploy
  git clone -q https://github.com/Javimetro/Javimetro.github.io.git "$SITE"
fi
git -C "$SITE" pull -q --ff-only || true
mkdir -p "$SITE/simulador"
cp simulador.html "$SITE/simulador/index.html"
touch "$SITE/.nojekyll"
if git -C "$SITE" status --porcelain | grep -q .; then
  git -C "$SITE" add -A
  git -C "$SITE" commit -q -m "simulador: deploy $(git rev-parse --short HEAD)"
  git -C "$SITE" push -q origin HEAD
  echo "Publicado → https://javimetro.github.io/simulador/ (en ~1 min)"
else echo "Sin cambios."; fi
