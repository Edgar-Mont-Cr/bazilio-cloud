FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive

# Dependencias del sistema: LilyPond, TiMidity + SoundFont GM completo, FFmpeg y Poppler (pdftoppm/pdfinfo)
RUN apt-get update && apt-get install -y --no-install-recommends \
    lilypond \
    timidity \
    fluid-soundfont-gm \
    ffmpeg \
    poppler-utils \
    && if [ -f /etc/timidity/fluidr3_gm.cfg ]; then \
         echo "source /etc/timidity/fluidr3_gm.cfg" > /etc/timidity/timidity.cfg; \
       fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Pre-generar el banco acústico de Piano (0) para respuesta inmediata al primer usuario en Render
RUN mkdir -p programas/cache_notas programas/cache_pdf_paginas programas/pdfs_subidos \
    && python -c "from app import _generar_banco_sf2_mp3; _generar_banco_sf2_mp3(0)" || true

EXPOSE 5000

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 120 app:app"]
