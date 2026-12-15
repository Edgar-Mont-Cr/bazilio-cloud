#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "[v2.2 Offline] Verificando bancos acústicos SF2 locales (0, 4, 24, 40, 42, 73) y rutas estáticas..."
./venv/bin/python -c '
from app import app, _generar_banco_sf2_mp3

for prog in (0, 4, 24, 40, 42, 73):
    _generar_banco_sf2_mp3(prog)

c = app.test_client()
for ruta in (
    "/", "/estilos.css", "/pianoroll88.js", "/bazilio-ui.js",
    "/almacenamiento.js", "/vendor/pdfjs/pdf.min.js", "/vendor/pdfjs/pdf.worker.min.js",
    "/vendor/tailwind/tailwindcss.js", "/vendor/fontawesome/css/all.min.css"
):
    r = c.get(ruta)
    assert r.status_code == 200, f"Ruta fallida: {ruta} ({r.status_code})"
print("[v2.2 Offline] Todas las rutas locales respondieron HTTP 200 y los 6 bancos SF2 están listos.")
'

echo "[v2.2 Offline] Iniciando servidor local sin red en http://127.0.0.1:5000 ..."
exec ./venv/bin/python app.py
