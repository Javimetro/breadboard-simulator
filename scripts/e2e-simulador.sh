#!/usr/bin/env bash
# Pruebas de navegador de simulador.html en Chromium headless (Docker).
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p shots
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/work" -w /work \
  mcr.microsoft.com/playwright/python:v1.63.0-noble python3 tests/e2e-simulador.py "$@"
