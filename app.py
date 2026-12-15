import base64
import glob
import hashlib
import io
import os
import re
import subprocess
import tempfile
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
from antlr4 import CommonTokenStream, FileStream, InputStream

from BazilioLexer import BazilioLexer
from BazilioParser import BazilioParser
from bazilio import (
    ALIAS_INSTRUMENTOS,
    ErrorBazilio,
    INSTRUMENTOS_GM,
    Interprete,
    MAX_CANALES,
    a_lilypond,
    a_midi,
    a_midi_num,
    ejecutar,
    escribir_midi,
    extraer_metadatos_bazilio_pdf,
    generar_salida,
    incrustar_metadatos_bazilio_pdf,
    info_nota,
    nota_a_lilypond,
    parsear,
    parsear_texto,
    resolver_instrumento,
    texto_lilypond,
    valor_nota,
)

app = Flask(__name__, static_folder='Fronted', static_url_path='')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB límite de seguridad en la nube
MAX_CODIGO_CHARS = 64_000
CORS(app)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PROGRAMAS_DIR = os.path.join(BASE_DIR, 'programas')
PRUEBAS_AUDIO_DIR = os.path.join(BASE_DIR, 'pruevasaudi')
PDF_UPLOAD_DIR = os.path.join(PROGRAMAS_DIR, 'pdfs_subidos')
PDF_RENDER_CACHE_DIR = os.path.join(PROGRAMAS_DIR, 'cache_pdf_paginas')
os.makedirs(PROGRAMAS_DIR, exist_ok=True)
os.makedirs(PDF_UPLOAD_DIR, exist_ok=True)
os.makedirs(PDF_RENDER_CACHE_DIR, exist_ok=True)


def _separar_doble_igual(texto):
    """Separa una secuencia de notas con '==' en (voz_sol, voz_fa)."""
    limpio = (texto or "").strip()
    if not limpio or "|:" in limpio or "==" not in limpio:
        return limpio, None
    partes = [p.strip() for p in limpio.split("==")]
    voz_sol = partes[0]
    voz_fa = " ".join(p for p in partes[1:] if p)
    return voz_sol, (voz_fa if voz_fa else None)


def _parsear_secuencia_polifonica(texto_mano):
    """
    Analiza una secuencia de notas simples y acordes entre paréntesis o corchetes:
    Ejemplo: '(E4 A4 C5) B4 [D4 G#4 B4] C5' ->
      - pasos_valores: [[val(E4), val(A4), val(C5)], val(B4), [val(D4), val(G#4), val(B4)], val(C5)]
      - notas_planas: ['E4', 'A4', 'C5', 'B4', 'D4', 'G#4', 'B4', 'C5']
    """
    limpio = (texto_mano or "").strip()
    if not limpio or "|:" in limpio:
        return [], []

    limpio = re.sub(r"###[\s\S]*?###", " ", limpio)
    limpio = re.sub(r"~~~[\s\S]*?~~~", " ", limpio)

    patron = re.compile(r"\(([^()]+)\)|\[([^\[\]]+)\]|([A-G][#b]?[0-8]?|r4?|R|-)")
    pasos_valores = []
    notas_planas = []

    for m in patron.finditer(limpio):
        grupo_acorde = m.group(1) or m.group(2)
        tok_simple = m.group(3)
        if grupo_acorde:
            sub_notas = []
            for sub in grupo_acorde.replace(",", " ").split():
                if re.fullmatch(r"[A-G][#b]?[0-8]?", sub):
                    v = valor_nota(sub)
                    sub_notas.append(v)
                    notas_planas.append(sub)
            if sub_notas:
                pasos_valores.append(sub_notas if len(sub_notas) > 1 else sub_notas[0])
        elif tok_simple:
            if tok_simple in ("r", "r4", "R", "-"):
                pasos_valores.append(None)
            else:
                v = valor_nota(tok_simple)
                pasos_valores.append(v)
                notas_planas.append(tok_simple)

    return pasos_valores, notas_planas


def _envolver_codigo(codigo, instrumento=None, tempo=None):
    """Convierte notas directas o acordes (ej. '(E4 A4 C5) B4') en un bloque Main válido para Bazilio."""
    codigo_limpio = (codigo or "").strip()
    if not codigo_limpio:
        return ""
    if "|:" in codigo_limpio:
        return codigo_limpio
    lineas = codigo_limpio.split('\n')
    cuerpo = []
    if instrumento is not None and str(instrumento).strip() != "":
        inst_str = str(instrumento).strip()
        if inst_str.isdigit():
            cuerpo.append(f"    instrumento {inst_str}")
        else:
            cuerpo.append(f'    instrumento "{inst_str}"')
    if tempo is not None and str(tempo).strip() != "":
        cuerpo.append(f"    tempo {int(tempo)}")
    for l in lineas:
        notas_linea = l.strip()
        if not notas_linea:
            continue
        if notas_linea.startswith("###") or notas_linea.startswith("~~~"):
            cuerpo.append(f"    {notas_linea}")
        elif (notas_linea.startswith("instrumento ")
              or notas_linea.startswith("tempo ")
              or notas_linea.startswith("canal ")
              or notas_linea.startswith("clave ")
              or notas_linea == "silencio"
              or notas_linea.startswith("silencio ")
              or notas_linea.startswith("(:)")
              or notas_linea.startswith("<w>")):
            cuerpo.append(f"    {notas_linea}")
        else:
            # Extraer todas las notas individuales (incluyendo las que están dentro de paréntesis de acorde)
            tokens_limpios = " ".join(
                t for t in re.sub(r"[|()\[\],]", " ", notas_linea).split()
                if t not in ("==", "r", "r4", "R", "-")
            )
            if not tokens_limpios:
                continue
            if " " in tokens_limpios:
                cuerpo.append(f"    (:) {{{tokens_limpios}}}")
            else:
                cuerpo.append(f"    (:) {tokens_limpios}")
    return "Main |:\n" + "\n".join(cuerpo) + "\n:|"


def _lilypond_token_a_nota(token_ly):
    """Convierte un token LilyPond absoluto (ej. cis'4, ees''4, a,,4) a notación Bazilio (C#4, Eb5, A0)."""
    m = re.fullmatch(r"([a-g])(is|es|s|f)?('+|,+)?(?:1|2|4|8|16|32|64)?\.?", token_ly.strip())
    if not m:
        return None
    letra_ly, alt_ly, marcas = m.groups()
    letra = letra_ly.upper()
    octava = 3
    if marcas:
        if marcas.startswith("'"):
            octava += len(marcas)
        elif marcas.startswith(","):
            octava -= len(marcas)
    alt = ""
    if alt_ly in ("is", "s"):
        alt = "#"
    elif alt_ly in ("es", "f"):
        alt = "b"
    candidato = f"{letra}{alt}{octava}"
    try:
        valor_nota(candidato)
        return candidato
    except ErrorBazilio:
        return None


def _extraer_anotaciones_lilypond_pdf(ruta_pdf):
    """Extrae de un PDF generado por LilyPond las cajas normalizadas pdf_rect por página y posición (linea, col)."""
    if not ruta_pdf or not os.path.exists(ruta_pdf):
        return []
    try:
        with open(ruta_pdf, "rb") as f:
            raw_txt = f.read().decode("latin-1", errors="ignore")
    except OSError:
        return []

    objs = dict(re.findall(r"(\d+)\s+0\s+obj\b([\s\S]*?)endobj", raw_txt))
    # Mapear cada id de anotación a su número de página (1..N) y dimensiones MediaBox
    annot_a_pagina = {}
    pagina_num = 0
    for oid_str, body in sorted(objs.items(), key=lambda x: int(x[0])):
        if re.search(r"/Type\s*/Page\b", body):
            pagina_num += 1
            mb = re.search(
                r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]",
                body,
            )
            w_pt = float(mb.group(3)) - float(mb.group(1)) if mb else 595.28
            h_pt = float(mb.group(4)) - float(mb.group(2)) if mb else 841.89

            ann_ids = []
            ann_inline = re.search(r"/Annots\s*\[([\d\sR]+)\]", body)
            if ann_inline:
                ann_ids = re.findall(r"(\d+)\s+0\s+R", ann_inline.group(1))
            else:
                ann_ref = re.search(r"/Annots\s+(\d+)\s+0\s+R", body)
                if ann_ref and ann_ref.group(1) in objs:
                    ann_ids = re.findall(r"(\d+)\s+0\s+R", objs[ann_ref.group(1)])

            for aid in ann_ids:
                annot_a_pagina[aid] = (pagina_num, w_pt, h_pt)

    anotaciones = []
    for oid_str, body in objs.items():
        m_rect = re.search(
            r"/Rect\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]",
            body,
        )
        m_uri = re.search(r"textedit://([^:)\s]+\.ly):(\d+):(\d+):(\d+)", body)
        if not m_rect or not m_uri:
            continue

        x1, y1, x2, y2 = (float(m_rect.group(i)) for i in range(1, 5))
        ancho_pt = x2 - x1
        alto_pt = y2 - y1
        # Filtrar marcas anchas como '\tempo 4 = 120' para quedarnos solo con cabezas de nota
        if not (2.5 <= ancho_pt <= 18.0 and 2.5 <= alto_pt <= 16.0):
            continue

        pag, w_pt, h_pt = annot_a_pagina.get(oid_str, (1, 595.28, 841.89))
        # Coordenadas normalizadas [0..1] con origen arriba-izquierda para superponer sobre Canvas
        nx = max(0.0, min(1.0, x1 / w_pt))
        ny = max(0.0, min(1.0, 1.0 - (y2 / h_pt)))
        nw = max(0.008, min(1.0, ancho_pt / w_pt))
        nh = max(0.008, min(1.0, alto_pt / h_pt))

        anotaciones.append({
            "ly_file": os.path.basename(m_uri.group(1)),
            "linea": int(m_uri.group(2)),
            "col": int(m_uri.group(3)),
            "y1_pt": y1,
            "pdf_rect": {
                "pagina": pag,
                "x": round(nx, 4),
                "y": round(ny, 4),
                "w": round(nw, 4),
                "h": round(nh, 4),
            },
        })

    anotaciones.sort(key=lambda a: (a["linea"], a["col"]))
    return anotaciones


def _tokenizar_posiciones_ly(contenido_ly):
    """Localiza cada nota y acorde (<...>) en un archivo .ly con su (linea, col), pulso y voz ('sol' o 'fa')."""
    tempo_m = re.search(r"\\tempo\s+4\s*=\s*(\d+)", contenido_ly)
    tempo = int(tempo_m.group(1)) if tempo_m else 120
    inst_m = re.search(r'midiInstrument\s*=\s*#"([^"]+)"', contenido_ly)
    instrumento = inst_m.group(1) if inst_m else "piano"

    notas_con_pos = []
    voz_actual = "sol"
    staff_count = 0
    pulso_por_voz = {"sol": 0, "fa": 0}
    en_acorde = False

    for idx_linea, linea_raw in enumerate(contenido_ly.splitlines(), start=1):
        linea_sin_com = re.sub(r"%.*", "", linea_raw)
        if "\\new Staff" in linea_sin_com:
            staff_count += 1
            if '"fa"' in linea_sin_com or '"mi"' in linea_sin_com or staff_count >= 2:
                voz_actual = "fa"
            elif '"sol"' in linea_sin_com or '"md"' in linea_sin_com:
                voz_actual = "sol"
        if "\\clef bass" in linea_sin_com:
            voz_actual = "fa"
        elif "\\clef treble" in linea_sin_com:
            voz_actual = "sol"

        # Enmascarar comillas y comandos \palabra manteniendo columnas exactas
        limpia_cols = re.sub(r'"[^"]*"', lambda m: " " * len(m.group(0)), linea_sin_com)
        limpia_cols = re.sub(r"\\(?:version|header|score|new|with|clef|key|time|tempo|bar|layout|context|override|midi|absolute|major|minor)\b", lambda m: " " * len(m.group(0)), limpia_cols)
        limpia_cols = re.sub(r"\\[a-zA-Z]+", lambda m: " " * len(m.group(0)), limpia_cols)

        patron_tok = re.compile(r"(<<|>>|<|>|\br(?:1|2|4|8|16|32)?\b|\b([a-g](?:is|es|s|f)?(?:'+|,+)?(?:1|2|4|8|16|32)?\.?)\b)")
        for m in patron_tok.finditer(limpia_cols):
            tok = m.group(1)
            nota_raw = m.group(2)
            if tok in ("<<", ">>"):
                continue
            if tok == "<":
                en_acorde = True
                continue
            if tok == ">":
                if en_acorde:
                    en_acorde = False
                    pulso_por_voz[voz_actual] += 1
                continue
            if tok.startswith("r") and not nota_raw:
                if not en_acorde:
                    pulso_por_voz[voz_actual] += 1
                continue
            if nota_raw:
                nota_bz = _lilypond_token_a_nota(nota_raw)
                if nota_bz:
                    pulso_actual = pulso_por_voz[voz_actual]
                    notas_con_pos.append({
                        "nota": nota_bz,
                        "voz": voz_actual,
                        "pulso": pulso_actual,
                        "linea": idx_linea,
                        "col": m.start(2),
                    })
                    if not en_acorde:
                        pulso_por_voz[voz_actual] += 1

    return {
        "tempo": tempo,
        "instrumento": instrumento,
        "notas_pos": notas_con_pos,
    }


def _construir_eventos_sincronizados(notas_sol, notas_fa, tempo, rects_sol=None, rects_fa=None, pulsos_sol=None, pulsos_fa=None):
    """
    Construye la lista unificada de eventos musicales polifónicos v2.3 a doble mano
    conservando compatibilidad directa con los campos de cada nota (voz, midi, nota, pdf_rect)
    y agrupando acordes simultáneos en el arreglo 'notas'.
    """
    dur_seg = round(60.0 / max(20, min(300, tempo or 120)), 4)
    grupos = {}  # (pulso, voz) -> list of {midi, nombre, pdf_rect}

    for idx, n_txt in enumerate(notas_sol):
        val = valor_nota(n_txt)
        rect = rects_sol[idx] if rects_sol and idx < len(rects_sol) else None
        pulso = pulsos_sol[idx] if pulsos_sol and idx < len(pulsos_sol) else idx
        clave = (pulso, "sol")
        grupos.setdefault(clave, []).append({
            "midi": a_midi_num(val),
            "nombre": n_txt,
            "pdf_rect": rect,
        })

    for idx, n_txt in enumerate(notas_fa):
        val = valor_nota(n_txt)
        rect = rects_fa[idx] if rects_fa and idx < len(rects_fa) else None
        pulso = pulsos_fa[idx] if pulsos_fa and idx < len(pulsos_fa) else idx
        clave = (pulso, "fa")
        grupos.setdefault(clave, []).append({
            "midi": a_midi_num(val),
            "nombre": n_txt,
            "pdf_rect": rect,
        })

    eventos = []
    for (pulso, voz), lista_notas in sorted(grupos.items(), key=lambda kv: (kv[0][0], 0 if kv[0][1] == "sol" else 1)):
        primera = lista_notas[0]
        mano = "derecha" if voz == "sol" else "izquierda"
        compas_num = int(pulso // 4) + 1
        eventos.append({
            "compas": compas_num,
            "inicio": round(pulso * dur_seg, 4),
            "duracion": dur_seg,
            "beat_inicio": pulso,
            "duracion_beats": 0.92,
            "mano": mano,
            "clave": voz,
            "voz": voz,
            "midi": primera["midi"],
            "nota": primera["nombre"],
            "pdf_rect": primera["pdf_rect"],
            "notas": lista_notas,
        })

    return eventos


def _construir_eventos_multicanal(interprete, eventos_pdf=None):
    """
    Construye eventos sincronizados a partir de interprete.canales (Actividad 2),
    conservando exactamente los silencios (inicio), clave (sol/fa) e instrumento GM
    por canal, y enlazando cada nota con su caja pdf_rect del PDF generado por LilyPond.
    """
    dur_seg = round(60.0 / max(20, min(300, interprete.tempo or 120)), 4)

    rects_por_voz = {"sol": [], "fa": []}
    for ev_pdf in (eventos_pdf or []):
        voz_pdf = "fa" if (ev_pdf.get("clave") == "fa" or ev_pdf.get("voz") == "fa" or ev_pdf.get("mano") == "izquierda") else "sol"
        sub_notas = ev_pdf.get("notas") or []
        if sub_notas:
            for sn in sub_notas:
                if sn.get("pdf_rect"):
                    rects_por_voz[voz_pdf].append(sn["pdf_rect"])
        elif ev_pdf.get("pdf_rect"):
            rects_por_voz[voz_pdf].append(ev_pdf["pdf_rect"])

    cursor_rect = {"sol": 0, "fa": 0}
    eventos = []

    for num_canal in sorted(interprete.canales):
        canal_obj = interprete.canales[num_canal]
        if not canal_obj["eventos"]:
            continue
        voz = "fa" if canal_obj["clave"] == "fa" else "sol"
        mano = "izquierda" if voz == "fa" else "derecha"
        inst_num = int(canal_obj["instrumento"])
        inst_nombre = INSTRUMENTOS_GM[inst_num] if 0 <= inst_num < len(INSTRUMENTOS_GM) else "acoustic grand"

        for ev in sorted(canal_obj["eventos"], key=lambda x: x["inicio"]):
            meta_n = info_nota(ev["nota"])
            pulso = ev["inicio"]
            dur_b = float(ev.get("dur", 1))
            idx_r = cursor_rect[voz]
            rect = rects_por_voz[voz][idx_r] if idx_r < len(rects_por_voz[voz]) else None
            cursor_rect[voz] = idx_r + 1

            eventos.append({
                "compas": int(pulso // 4) + 1,
                "inicio": round(pulso * dur_seg, 4),
                "duracion": round(dur_b * dur_seg, 4),
                "beat_inicio": pulso,
                "duracion_beats": round(max(0.25, dur_b * 0.92), 4),
                "mano": mano,
                "clave": voz,
                "voz": voz,
                "canal_num": num_canal,
                "instrumento": inst_num,
                "instrumento_nombre": inst_nombre,
                "midi": meta_n["midi"],
                "nota": meta_n["nombre"],
                "pdf_rect": rect,
                "notas": [{
                    "midi": meta_n["midi"],
                    "nombre": meta_n["nombre"],
                    "pdf_rect": rect,
                }],
            })

    eventos.sort(key=lambda e: (e["beat_inicio"], e.get("canal_num", 1), e["midi"]))
    return eventos


def _unescape_pdf_literal(s):
    r"""Convierte una cadena literal PDF (...) con secuencias octales \ddd en lista de bytes."""
    out = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if "0" <= nxt <= "7":
                oct_s = nxt
                i += 2
                for _ in range(2):
                    if i < n and "0" <= s[i] <= "7":
                        oct_s += s[i]
                        i += 1
                    else:
                        break
                out.append(int(oct_s, 8))
                continue
            mapa_esc = {"n": 10, "r": 13, "t": 9, "b": 8, "f": 12, "(": 40, ")": 41, "\\": 92}
            out.append(mapa_esc.get(nxt, ord(nxt)))
            i += 2
        else:
            out.append(ord(ch))
            i += 1
    return out


def _extraer_partitura_vectorial_smufl_pdf(ruta_pdf):
    """
    Nivel 4 · Intérprete Vectorial Directo de Flujos PDF + Glifos SMuFL Individuales (0 fusiones):
    Lee partituras editoriales complejas a doble pentagrama como Beethoven Virus (7 páginas, 140 compases)
    directamente desde los objetos /ToUnicode y operadores BT/Tm/Tj + geometría vectorial de plicas (2.5 w),
    barras de unión (polígonos de corchea/semicorchea/fusa), puntillos, silencios, articulaciones (staccato/acento),
    propagación exacta de alteraciones por compás, corchetes 8va/8vb y cambios metronómicos (160 -> 60 -> 160 BPM).
    """
    import zlib

    try:
        with open(ruta_pdf, "rb") as f:
            raw_pdf = f.read()
    except OSError:
        return None

    objs = {}
    for m_obj in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)endobj", raw_pdf, re.S):
        objs[int(m_obj.group(1))] = m_obj.group(2)

    def obtener_stream(oid):
        body = objs.get(oid, b"")
        ms = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
        if not ms:
            return ""
        try:
            return zlib.decompress(ms.group(1)).decode("latin1", "ignore")
        except Exception:
            return ""

    def parsear_cmap(txt):
        cmap = {}
        es_2bytes = "<0000>" in txt or "<ffff>" in txt.lower()
        for mc in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", txt):
            if len(mc.group(2)) <= 4 and mc.group(1).lower() not in ("00", "ff", "0000", "ffff"):
                cmap[int(mc.group(1), 16)] = chr(int(mc.group(2), 16))
        return cmap, es_2bytes

    paginas_pdf = []
    for oid in sorted(objs):
        b_str = objs[oid].decode("latin1", "ignore")
        if re.search(r"/Type\s*/Page\b", b_str):
            mb = re.search(r"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]", b_str)
            W = float(mb.group(3)) - float(mb.group(1)) if mb else 2976.0
            H = float(mb.group(4)) - float(mb.group(2)) if mb else 4209.0
            c_m = re.search(r"/Contents\s+(\d+)\s+0\s+R", b_str)
            r_m = re.search(r"/Resources\s+(\d+)\s+0\s+R", b_str)
            res_body = objs.get(int(r_m.group(1)), b"").decode("latin1", "ignore") if r_m else b_str
            font_cmaps = {}
            for fn, foid in re.findall(r"/(FN\d+|F\d+)\s+(\d+)\s+0\s+R", res_body):
                fb = objs.get(int(foid), b"").decode("latin1", "ignore")
                tu = re.search(r"/ToUnicode\s+(\d+)\s+0\s+R", fb)
                if tu:
                    font_cmaps[fn] = parsear_cmap(obtener_stream(int(tu.group(1))))
            st_contenido = obtener_stream(int(c_m.group(1))) if c_m else ""
            paginas_pdf.append((W, H, st_contenido, font_cmaps))

    if not paginas_pdf:
        return None

    letras_diat = "CDEFGAB"
    eventos_totales = []
    notas_sol_planas = []
    notas_fa_planas = []
    tempos_detectados = []
    compas_global_actual = 1
    bpm_actual = 160
    tiempo_acumulado_seg = 0.0
    beat_acumulado_global = 0.0
    armadura_global_bemoles = set()

    for p_idx, (W, H, st_txt, font_cmaps) in enumerate(paginas_pdf):
        pag_num = p_idx + 1
        if not st_txt or not font_cmaps:
            continue

        # 1. Extraer cada glifo individual con su matriz exacta (tx, H - ty) sin fusiones de palabras
        glyphs = []
        text_runs = []
        cur_font = None
        cur_size = 12.0
        cur_scale = 1.0
        tx, ty = 0.0, 0.0
        in_bt = False
        bt_chars = []
        bt_x0, bt_y0 = 0.0, 0.0

        for line in st_txt.splitlines():
            ls = line.strip()
            if ls == "BT":
                in_bt = True
                bt_chars = []
            elif ls == "ET":
                if bt_chars:
                    s_join = "".join(bt_chars).strip()
                    if s_join:
                        text_runs.append({"txt": s_join, "x": bt_x0, "y": H - bt_y0})
                in_bt = False
            elif ls.endswith(" Tf"):
                parts = ls.split()
                cur_font = parts[0].lstrip("/")
                cur_size = float(parts[1])
            elif ls.endswith(" Tm"):
                parts = ls.split()
                cur_scale = float(parts[0])
                tx = float(parts[4])
                ty = float(parts[5])
                if not bt_chars:
                    bt_x0, bt_y0 = tx, ty
            elif ls.endswith(" Td"):
                parts = ls.split()
                tx += float(parts[0]) * cur_scale
                ty += float(parts[1]) * cur_scale
            elif ls.endswith(" Tj") and in_bt and cur_font in font_cmaps:
                cmap, es_2b = font_cmaps[cur_font]
                if ls.startswith("<"):
                    hex_str = ls[1:ls.rfind(">")]
                    paso_hex = 4 if es_2b else 2
                    codes = [
                        int(hex_str[i:i + paso_hex], 16)
                        for i in range(0, len(hex_str), paso_hex)
                        if len(hex_str[i:i + paso_hex]) == paso_hex
                    ]
                elif ls.startswith("("):
                    codes = _unescape_pdf_literal(ls[1:ls.rfind(")")])
                else:
                    codes = []
                for code_val in codes:
                    ch = cmap.get(code_val, "")
                    if not ch:
                        continue
                    bt_chars.append(ch)
                    if ord(ch) >= 0xE000:
                        glyphs.append({
                            "ch": ch,
                            "x": tx,
                            "y": H - ty,
                            "scale": cur_scale * cur_size,
                        })

        if not any(g["ch"] in ("\ue0a4", "\ue0a3", "\ue0a2") for g in glyphs):
            continue

        # 2. Extraer vectores: barras (4.5 w), plicas/stems (2.5 w), bloques punteados 8va/8vb (2.75 w) y barras rítmicas (polígonos f)
        bar_segs = []
        stems = []
        bloques_ottava = []
        vert_hooks = []

        for m_bar in re.finditer(r"4\.5 w\s+([\d.]+)\s+([\d.]+)\s+m\s+\1\s+([\d.]+)\s+l", st_txt):
            bx = float(m_bar.group(1))
            by1, by2 = H - float(m_bar.group(2)), H - float(m_bar.group(3))
            bar_segs.append((bx, min(by1, by2), max(by1, by2)))

        for m_st in re.finditer(r"2\.5 w\s+([\d.]+)\s+([\d.]+)\s+m\s+\1\s+([\d.]+)\s+l", st_txt):
            sx = float(m_st.group(1))
            sy1, sy2 = H - float(m_st.group(2)), H - float(m_st.group(3))
            stems.append({"x": sx, "y0": min(sy1, sy2), "y1": max(sy1, sy2)})

        for m_275 in re.finditer(r"2\.75 w\s+((?:[\d.]+\s+[\d.]+\s+[ml]\s*)+)S", st_txt):
            ops = re.findall(r"([\d.]+)\s+([\d.]+)\s+([ml])", m_275.group(1))
            pts = [(float(ox), H - float(oy), op) for ox, oy, op in ops]
            if len(ops) > 4:
                xs_d = [pt[0] for pt in pts]
                ys_d = [pt[1] for pt in pts]
                if (max(ys_d) - min(ys_d)) < 3.0:
                    bloques_ottava.append((min(xs_d), max(xs_d), sum(ys_d) / len(ys_d)))
            for k in range(len(pts) - 1):
                if pts[k + 1][2] == "l":
                    x0, y0, _ = pts[k]
                    x1, y1, _ = pts[k + 1]
                    if abs(x1 - x0) < 0.5 and 8.0 <= abs(y1 - y0) <= 30.0:
                        vert_hooks.append((x0, min(y0, y1), max(y0, y1)))

        beams = []
        for m_bm in re.finditer(
            r"([\d.]+)\s+([\d.]+)\s+m\s+([\d.]+)\s+([\d.]+)\s+l\s+([\d.]+)\s+([\d.]+)\s+l\s+([\d.]+)\s+([\d.]+)\s+l\s+f\b",
            st_txt,
        ):
            vals = [float(v) for v in m_bm.groups()]
            bx0, bx1 = min(vals[0], vals[2]), max(vals[0], vals[2])
            by_left = H - (vals[1] + vals[7]) / 2.0
            by_right = H - (vals[3] + vals[5]) / 2.0
            beams.append({"x0": bx0, "x1": bx1, "y0": by_left, "y1": by_right})

        # 3. Emparejar pentagramas iniciales en sistemas de doble pentagrama (MD arriba, MI abajo)
        init_clefs = sorted(
            [g for g in glyphs if g["ch"] in ("\ue050", "\ue062") and g["x"] < W * 0.14 and g["scale"] > 90],
            key=lambda g: g["y"],
        )
        if len(init_clefs) < 2:
            continue

        d = 25.0
        sistemas = []
        for i in range(0, len(init_clefs) - 1, 2):
            cu, cl = init_clefs[i], init_clefs[i + 1]
            up_top = cu["y"] - (1.5 * d if cu["ch"] == "\ue050" else 0.5 * d)
            lo_top = cl["y"] - (1.5 * d if cl["ch"] == "\ue050" else 0.5 * d)
            sistemas.append({
                "d": d,
                "up_top": up_top,
                "up_bot": up_top + 4 * d,
                "lo_top": lo_top,
                "lo_bot": lo_top + 4 * d,
                "mid_y": (up_top + 4 * d + lo_top) / 2.0,
                "clefs_up": [(cu["x"], cu["ch"], cu["y"])],
                "clefs_lo": [(cl["x"], cl["ch"], cl["y"])],
                "init_ids": {id(cu), id(cl)},
                "glyphs": [],
                "stems": [],
                "beams": [],
                "barlines_x": [],
                "text_runs": [],
            })

        for s in sistemas:
            xs_b = sorted(
                set(
                    round(bx, 1)
                    for bx, by0, by1 in bar_segs
                    if (s["up_top"] - 2 * d) <= ((by0 + by1) / 2.0) <= (s["lo_bot"] + 2 * d)
                )
            )
            limpias = []
            for bx in xs_b:
                if not limpias or (bx - limpias[-1]) > d * 1.2:
                    limpias.append(bx)
            s["barlines_x"] = limpias

        # Asignar plicas (stems) a su sistema y mano real (evita fugas entre sistemas en notas muy graves/agudas)
        for st in stems:
            ym = (st["y0"] + st["y1"]) / 2.0
            best_s = min(
                sistemas,
                key=lambda s: 0.0 if s["up_top"] <= ym <= s["lo_bot"]
                else min(abs(st["y0"] - s["lo_bot"]), abs(st["y1"] - s["up_top"]), abs(ym - s["mid_y"])),
            )
            dist_up = max(0.0, best_s["up_top"] - st["y1"], st["y0"] - best_s["up_bot"])
            dist_lo = max(0.0, best_s["lo_top"] - st["y1"], st["y0"] - best_s["lo_bot"])
            st["es_mi"] = dist_lo < dist_up
            best_s["stems"].append(st)

        # Asignar glifos usando su plica conectada + fase exacta de rejilla de 12.5 puntos
        for g in glyphs:
            if g["ch"] in ("\ue0a4", "\ue0a3", "\ue0a2"):
                mejor_stem_sis = None
                mejor_err = 999999.0
                for s in sistemas:
                    for st in s["stems"]:
                        if -6.0 <= (st["x"] - g["x"]) <= 36.0 and (st["y0"] - 14.0) <= g["y"] <= (st["y1"] + 14.0):
                            err = abs(st["x"] - g["x"])
                            if err < mejor_err:
                                mejor_err = err
                                mejor_stem_sis = (s, st["es_mi"], st)
                if mejor_stem_sis is not None:
                    g["es_mi"] = mejor_stem_sis[1]
                    g["stem"] = mejor_stem_sis[2]
                    mejor_stem_sis[0]["glyphs"].append(g)
                    continue

            def _puntaje_sistema(s):
                base_d = 0.0 if s["up_top"] <= g["y"] <= s["lo_bot"] else min(abs(g["y"] - s["up_top"]), abs(g["y"] - s["lo_bot"]))
                ref_y = s["up_top"] if g["y"] < s["mid_y"] else s["lo_top"]
                rem = abs(((g["y"] - ref_y) / 12.5) - round((g["y"] - ref_y) / 12.5)) * 12.5
                return base_d + (rem * 8.0 if g["ch"] in ("\ue0a4", "\ue0a3", "\ue0a2") else 0.0)

            best_s = min(sistemas, key=_puntaje_sistema)
            g["es_mi"] = g["y"] >= best_s["mid_y"]
            g["stem"] = None
            best_s["glyphs"].append(g)

        for bm in beams:
            ym = (bm["y0"] + bm["y1"]) / 2.0
            best_s = min(sistemas, key=lambda s: abs(ym - s["mid_y"]))
            best_s["beams"].append(bm)

        for tr in text_runs:
            best_s = min(sistemas, key=lambda s: abs(tr["y"] - s["up_top"]))
            best_s["text_runs"].append(tr)

        # 4. Evaluar cada sistema y compás
        for s in sistemas:
            half_d = d / 2.0
            sg = s["glyphs"]

            for tr in s["text_runs"]:
                if tr["txt"].isdigit() and tr["x"] < W * 0.09 and abs(tr["y"] - s["up_top"]) < d * 4.5:
                    val_c = int(tr["txt"])
                    if 1 <= val_c <= 200:
                        compas_global_actual = val_c

            # Registrar todos los cambios de clave (incluidos los inmediatos tras la armadura como en c. 139)
            for g in sorted(sg, key=lambda item: item["x"]):
                if g["ch"] in ("\ue050", "\ue062") and id(g) not in s["init_ids"]:
                    if g["es_mi"]:
                        s["clefs_lo"].append((g["x"], g["ch"], g["y"]))
                    else:
                        s["clefs_up"].append((g["x"], g["ch"], g["y"]))

            # Detectar rangos exactos [x_start, x_end] de 8va / 8vb
            ottavas = []
            for g in sg:
                if g["ch"] == "\ue510":
                    y8, x8 = g["y"], g["x"]
                    cand_blks = [
                        blk for blk in bloques_ottava
                        if abs(blk[2] - y8) <= 55.0 and blk[0] >= x8 - 15.0 and (blk[0] - x8) <= 120.0
                    ]
                    if cand_blks:
                        blk = min(cand_blks, key=lambda b: abs(b[0] - x8))
                        x_end = blk[1] + 15.0
                        y_dash = blk[2]
                    else:
                        x_end = x8 + d * 4.0
                        y_dash = y8

                    hooks_cerca = [
                        hk for hk in vert_hooks
                        if abs(hk[0] - x_end) <= 28.0 and abs((hk[1] + hk[2]) / 2.0 - y_dash) <= 28.0
                    ]
                    if y8 < s["up_top"] + d:
                        es_mi_ott, shift_oct = False, 1
                    elif y8 > s["lo_bot"] - d:
                        es_mi_ott, shift_oct = True, -1
                    elif hooks_cerca:
                        hk = hooks_cerca[0]
                        if hk[1] < y_dash - 4.0:
                            es_mi_ott, shift_oct = False, -1
                        else:
                            es_mi_ott, shift_oct = True, 1
                    else:
                        es_mi_ott, shift_oct = False, -1

                    ottavas.append((x8 - 16.0, x_end, es_mi_ott, shift_oct))

            b_xs = s["barlines_x"]
            if len(b_xs) >= 2:
                intervalos_compas = [(b_xs[k], b_xs[k + 1]) for k in range(len(b_xs) - 1)]
            else:
                x_ini_s, x_fin_s = W * 0.07, W * 0.93
                ancho_c = (x_fin_s - x_ini_s) / 4.0
                intervalos_compas = [(x_ini_s + k * ancho_c, x_ini_s + (k + 1) * ancho_c) for k in range(4)]

            # Detectar indicaciones metronómicas (\uECA5 = 160 / 60 / 160)
            for g_t in sorted([g for g in sg if g["ch"] == "\ueca5"], key=lambda item: item["x"]):
                nums_t = [
                    int(re.sub(r"\D", "", tr["txt"]))
                    for tr in s["text_runs"]
                    if re.sub(r"\D", "", tr["txt"]).isdigit()
                    and 0 < (tr["x"] - g_t["x"]) < d * 12
                    and abs(tr["y"] - g_t["y"]) < d * 6
                ]
                if nums_t:
                    nuevo_bpm = nums_t[0]
                    off_c = 0
                    for idx_int, (cx0, _cx1) in enumerate(intervalos_compas):
                        if g_t["x"] >= cx0 - d * 2.5:
                            off_c = idx_int
                    compas_tempo = compas_global_actual + off_c
                    if not tempos_detectados or tempos_detectados[-1]["bpm"] != nuevo_bpm:
                        tempos_detectados.append({"compas": compas_tempo, "bpm": nuevo_bpm})

            # Evaluar compás por compás con duraciones rítmicas exactas y propagación de alteraciones
            for idx_c, (cx0, cx1) in enumerate(intervalos_compas):
                num_compas = compas_global_actual + idx_c
                for td in tempos_detectados:
                    if td["compas"] == num_compas:
                        bpm_actual = td["bpm"]

                dur_beat_seg = 60.0 / max(20, min(300, bpm_actual))
                m_izq = cx0 - (d * 1.5 if idx_c == 0 else d * 0.35)
                cg = [g for g in sg if m_izq <= g["x"] <= cx1 + d * 0.25]

                # Detectar armadura de 3 bemoles (Do menor a partir del compás 119)
                bemoles_arm = sorted([g for g in cg if g["ch"] == "\ue260" and not g["es_mi"]], key=lambda g: g["x"])
                if len(bemoles_arm) >= 3 and (bemoles_arm[2]["x"] - bemoles_arm[0]["x"]) < d * 3.2:
                    notas_entre = [
                        g for g in cg
                        if g["ch"] in ("\ue0a4", "\ue0a3") and bemoles_arm[0]["x"] <= g["x"] <= bemoles_arm[2]["x"] + 5
                    ]
                    if not notas_entre:
                        armadura_global_bemoles = {"B", "E", "A"}

                xs_armadura = set()
                if armadura_global_bemoles:
                    for es_m in (False, True):
                        b_list = sorted([g for g in cg if g["ch"] == "\ue260" and g["es_mi"] == es_m], key=lambda g: g["x"])
                        if len(b_list) >= 3 and (b_list[2]["x"] - b_list[0]["x"]) < d * 3.2:
                            notas_m_xs = [g["x"] for g in cg if g["ch"] in ("\ue0a4", "\ue0a3", "\ue0a2") and g["es_mi"] == es_m]
                            if not notas_m_xs or b_list[2]["x"] < min(notas_m_xs) - 5.0:
                                for b_it in b_list[:3]:
                                    xs_armadura.add((round(b_it["x"], 1), round(b_it["y"], 1)))

                accs = [
                    g for g in cg
                    if g["ch"] in ("\ue262", "\ue260", "\ue261")
                    and (round(g["x"], 1), round(g["y"], 1)) not in xs_armadura
                ]
                dots_c = [g for g in cg if g["ch"] == "\ue1e7"]
                flags_c = [g for g in cg if g["ch"] in ("\ue240", "\ue241", "\ue242", "\ue243")]
                staccatos_c = [g for g in cg if g["ch"] in ("\ue4a2", "\ue4a3")]
                acentos_c = [g for g in cg if g["ch"] == "\ue4a1"]

                for es_mi_flag, mano_nombre, voz_cod, lista_plana in (
                    (False, "derecha", "sol", notas_sol_planas),
                    (True, "izquierda", "fa", notas_fa_planas),
                ):
                    clefs_l = s["clefs_lo"] if es_mi_flag else s["clefs_up"]
                    accs_m = [a for a in accs if a["es_mi"] == es_mi_flag]
                    accs_usados = set()
                    estado_acc_compas = {}

                    notas_m = [g for g in cg if g["ch"] in ("\ue0a4", "\ue0a3", "\ue0a2") and g["es_mi"] == es_mi_flag]
                    rests_m = [g for g in cg if g["ch"] in ("\ue4e3", "\ue4e4", "\ue4e5", "\ue4e6", "\ue4e7") and g["es_mi"] == es_mi_flag]

                    # Agrupar cabezas en acordes (por plica compartida o coincidencia simultánea de voces en X <= 28 pt)
                    notas_m.sort(key=lambda g: (g["x"], g["y"]))
                    grupos_ac = []
                    for g in notas_m:
                        agregado = False
                        for grp in grupos_ac:
                            if (g["stem"] is not None and grp[0]["stem"] is g["stem"]) or abs(g["x"] - grp[0]["x"]) <= 28.0:
                                grp.append(g)
                                agregado = True
                                break
                        if not agregado:
                            grupos_ac.append([g])

                    items_tiempo = []
                    for grp in grupos_ac:
                        x_ref = min(g["x"] for g in grp)
                        st_obj = next((g["stem"] for g in grp if g["stem"] is not None), None)
                        ch_tipo = grp[0]["ch"]

                        n_beams = 0
                        if st_obj is not None:
                            sx = st_obj["x"]
                            for bm in s["beams"]:
                                if (bm["x0"] - 4.5) <= sx <= (bm["x1"] + 4.5):
                                    t_ratio = (sx - bm["x0"]) / max(1.0, bm["x1"] - bm["x0"])
                                    by_at_s = bm["y0"] + t_ratio * (bm["y1"] - bm["y0"])
                                    if (st_obj["y0"] - 14.0) <= by_at_s <= (st_obj["y1"] + 14.0):
                                        n_beams += 1

                        tiene_flag16 = False
                        tiene_flag8 = False
                        if n_beams == 0 and st_obj is not None:
                            for fl in flags_c:
                                if abs(fl["x"] - st_obj["x"]) <= 12.0 and (st_obj["y0"] - 20.0) <= fl["y"] <= (st_obj["y1"] + 20.0):
                                    if fl["ch"] in ("\ue242", "\ue243"):
                                        tiene_flag16 = True
                                    else:
                                        tiene_flag8 = True

                        if ch_tipo == "\ue0a2":
                            dur_b = 4.0
                        elif ch_tipo == "\ue0a3":
                            dur_b = 2.0
                        elif n_beams >= 3:
                            dur_b = 0.125
                        elif n_beams == 2 or tiene_flag16:
                            dur_b = 0.25
                        elif n_beams == 1 or tiene_flag8:
                            dur_b = 0.5
                        else:
                            dur_b = 1.0

                        max_x_grp = max(g["x"] for g in grp)
                        tiene_puntillo = any(
                            8.0 <= (dt["x"] - max_x_grp) <= 55.0
                            and any(abs(dt["y"] - g["y"]) <= 16.0 for g in grp)
                            for dt in dots_c
                        )
                        if tiene_puntillo:
                            dur_b *= 1.5

                        es_staccato = any(abs(st_g["x"] - x_ref) <= 22.0 and any(abs(st_g["y"] - g["y"]) <= 45.0 for g in grp) for st_g in staccatos_c)
                        es_acento = any(abs(ac_g["x"] - x_ref) <= 24.0 and any(abs(ac_g["y"] - g["y"]) <= 58.0 for g in grp) for ac_g in acentos_c)

                        items_tiempo.append({
                            "tipo": "acorde",
                            "x": x_ref,
                            "dur": dur_b,
                            "grp": grp,
                            "staccato": es_staccato,
                            "acento": es_acento,
                        })

                    mapa_rest_dur = {"\ue4e3": 4.0, "\ue4e4": 2.0, "\ue4e5": 1.0, "\ue4e6": 0.5, "\ue4e7": 0.25}
                    for r_g in rests_m:
                        dur_r = mapa_rest_dur.get(r_g["ch"], 0.5)
                        if any(8.0 <= (dt["x"] - r_g["x"]) <= 48.0 and abs(dt["y"] - r_g["y"]) <= 18.0 for dt in dots_c):
                            dur_r *= 1.5
                        items_tiempo.append({"tipo": "silencio", "x": r_g["x"], "dur": dur_r})

                    items_tiempo.sort(key=lambda it: it["x"])

                    beat_rel = 0.0
                    for it in items_tiempo:
                        if it["tipo"] == "silencio":
                            beat_rel += it["dur"]
                            continue

                        notas_ev = []
                        clave_acorde = "sol"
                        vistos_midi = set()

                        for g in it["grp"]:
                            cl_act = clefs_l[0]
                            for cl in clefs_l:
                                if cl[0] <= g["x"] + d * 0.4:
                                    cl_act = cl
                            _, c_ch, c_y = cl_act
                            clave_acorde = "sol" if c_ch == "\ue050" else "fa"
                            ref_diat = 32 if c_ch == "\ue050" else 24
                            pasos = int(round((c_y - g["y"]) / half_d))
                            idx_diat = ref_diat + pasos

                            for ox0, ox1, o_mi, o_sh in ottavas:
                                if o_mi == es_mi_flag and ox0 <= g["x"] <= ox1:
                                    idx_diat += o_sh * 7
                                    break

                            octava = max(0, min(8, idx_diat // 7))
                            letra = letras_diat[idx_diat % 7]

                            mejor_acc = None
                            mejor_dx = 999.0
                            mejor_idx_a = None
                            for idx_a, a_g in enumerate(accs_m):
                                if idx_a in accs_usados:
                                    continue
                                dx = g["x"] - a_g["x"]
                                dy = abs(g["y"] - a_g["y"])
                                if 4.0 <= dx <= 56.0 and dy <= 6.5 and dx < mejor_dx:
                                    mejor_dx = dx
                                    mejor_acc = a_g["ch"]
                                    mejor_idx_a = idx_a

                            if mejor_idx_a is not None:
                                accs_usados.add(mejor_idx_a)
                                if mejor_acc == "\ue262":
                                    estado_acc_compas[(letra, octava)] = "#"
                                elif mejor_acc == "\ue260":
                                    estado_acc_compas[(letra, octava)] = "b"
                                elif mejor_acc == "\ue261":
                                    estado_acc_compas[(letra, octava)] = ""

                            if (letra, octava) in estado_acc_compas:
                                alt_s = estado_acc_compas[(letra, octava)]
                            elif letra in armadura_global_bemoles:
                                alt_s = "b"
                            else:
                                alt_s = ""

                            nombre_nota = f"{letra}{alt_s}{octava}"
                            try:
                                val_n = valor_nota(nombre_nota)
                            except ErrorBazilio:
                                nombre_nota = f"{letra}{octava}"
                                try:
                                    val_n = valor_nota(nombre_nota)
                                except ErrorBazilio:
                                    continue

                            midi_val = a_midi_num(val_n)
                            if midi_val in vistos_midi:
                                continue
                            vistos_midi.add(midi_val)

                            ancho_cab = d * 1.30
                            alto_cab = d * 1.25
                            rect_nota = {
                                "pagina": pag_num,
                                "x": round(max(0.0, min(1.0, g["x"] / W)), 4),
                                "y": round(max(0.0, min(1.0, (g["y"] - alto_cab / 2.0) / H)), 4),
                                "w": round(max(0.010, min(1.0, ancho_cab / W)), 4),
                                "h": round(max(0.010, min(1.0, alto_cab / H)), 4),
                            }
                            notas_ev.append({
                                "midi": midi_val,
                                "nombre": nombre_nota,
                                "pdf_rect": rect_nota,
                            })

                        if notas_ev and beat_rel < 3.98:
                            notas_ev.sort(key=lambda item: item["midi"])
                            for n_it in notas_ev:
                                lista_plana.append(n_it["nombre"])

                            dur_b_real = min(it["dur"], 4.0 - beat_rel)
                            factor_art = 0.62 if it["staccato"] else 0.96
                            vel_factor = 1.12 if it["acento"] else 1.0
                            inicio_seg = round(tiempo_acumulado_seg + beat_rel * dur_beat_seg, 4)
                            dur_seg_ev = round(dur_b_real * factor_art * dur_beat_seg, 4)
                            beat_abs = round(beat_acumulado_global + beat_rel, 4)
                            prim = notas_ev[0]

                            eventos_totales.append({
                                "compas": num_compas,
                                "inicio": inicio_seg,
                                "duracion": dur_seg_ev,
                                "beat_inicio": beat_abs,
                                "duracion_beats": round(dur_b_real * factor_art, 4),
                                "velocidad": vel_factor,
                                "mano": mano_nombre,
                                "clave": clave_acorde,
                                "voz": voz_cod,
                                "midi": prim["midi"],
                                "nota": prim["nombre"],
                                "pdf_rect": prim["pdf_rect"],
                                "notas": notas_ev,
                            })

                        beat_rel += it["dur"]

                tiempo_acumulado_seg += 4.0 * dur_beat_seg
                beat_acumulado_global += 4.0

            compas_global_actual += len(intervalos_compas)

    if not eventos_totales:
        return None

    eventos_totales.sort(key=lambda e: (e["beat_inicio"], 0 if e["mano"] == "derecha" else 1))
    if not tempos_detectados:
        tempos_detectados = [{"compas": 1, "bpm": 160}]

    return {
        "version": "2.3",
        "origen": "omr_doble_pentagrama",
        "compas": "4/4",
        "tempos": tempos_detectados,
        "tempo": tempos_detectados[0]["bpm"],
        "instrumento": "piano",
        "notas_sol": notas_sol_planas,
        "notas_fa": notas_fa_planas,
        "eventos": eventos_totales,
        "metodo": "Motor Vectorial SMuFL Exacto v2.3 (Sin Fusiones + Ritmo Real 4/4)",
    }


def _dimensiones_pdf_info(ruta_pdf):
    """Obtiene (num_pages, width_pt, height_pt) reales de un archivo PDF mediante pdfinfo."""
    num_pages = 1
    w_pt, h_pt = 595.28, 841.89
    try:
        info = subprocess.run(["pdfinfo", ruta_pdf], capture_output=True, text=True, timeout=5).stdout
        m_p = re.search(r"Pages:\s+(\d+)", info)
        if m_p:
            num_pages = int(m_p.group(1))
        m_s = re.search(r"Page size:\s+([\d.]+)\s+x\s+([\d.]+)\s+pts", info)
        if m_s:
            w_pt, h_pt = float(m_s.group(1)), float(m_s.group(2))
    except Exception:
        pass
    return num_pages, w_pt, h_pt


def _omr_desde_pdf_imagen(ruta_pdf):
    """
    Nivel 5 · Motor OMR Polifónico de Doble Pentagrama (300 DPI Equivalente Offline con pdftoppm + numpy):
    Analiza páginas rasterizadas, empareja pentagramas superior (MD) e inferior (MI),
    aísla cabezas de nota y acordes simultáneos en la misma columna X y devuelve eventos v2.3 con pdf_rect.
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return None

    num_pages, w_pt, h_pt = _dimensiones_pdf_info(ruta_pdf)
    # Escalar DPI respecto a A4 (595.28 pt) para obtener resolución equivalente a 220-300 DPI sin desbordar memoria
    escala_pt = 595.28 / max(100.0, w_pt)
    dpi_efectivo = max(36, min(300, int(round(220 * escala_pt))))

    letras_diatonicas = "CDEFGAB"
    paso_e4 = 4 * 7 + 2  # E4 línea inferior Clave de Sol
    paso_g2 = 2 * 7 + 4  # G2 línea inferior Clave de Fa

    eventos_omr = []
    notas_sol_omr = []
    notas_fa_omr = []
    beat_global = 0.0
    dur_beat = 0.5  # 120 BPM por defecto

    with tempfile.TemporaryDirectory() as tmp:
        paginas_a_leer = min(num_pages, 7)
        for pag in range(1, paginas_a_leer + 1):
            prefijo = os.path.join(tmp, f"page_{pag}")
            r = subprocess.run(
                ["pdftoppm", "-png", "-gray", "-r", str(dpi_efectivo), "-f", str(pag), "-l", str(pag), "-singlefile", ruta_pdf, prefijo],
                capture_output=True,
                text=True,
            )
            ruta_png = prefijo + ".png"
            if r.returncode != 0 or not os.path.exists(ruta_png):
                continue

            img = Image.open(ruta_png).convert("L")
            arr = np.array(img)
            oscuro = (arr < 175).astype(np.uint8)
            H, W = oscuro.shape

            proy_h = oscuro.sum(axis=1)
            filas_linea = np.where(proy_h > W * 0.26)[0]
            if len(filas_linea) < 5:
                continue

            lineas_y = []
            grupo = [filas_linea[0]]
            for y in filas_linea[1:]:
                if y - grupo[-1] <= 3:
                    grupo.append(y)
                else:
                    lineas_y.append(float(np.mean(grupo)))
                    grupo = [y]
            lineas_y.append(float(np.mean(grupo)))

            pentagramas = []
            i = 0
            while i + 4 < len(lineas_y):
                bloque = lineas_y[i:i + 5]
                diffs = np.diff(bloque)
                if np.std(diffs) < 3.5 and 5.0 <= np.mean(diffs) <= 42.0:
                    pentagramas.append((bloque, float(np.mean(diffs))))
                    i += 5
                else:
                    i += 1

            if not pentagramas:
                continue

            # Emparejar en sistemas de doble pentagrama (MD arriba, MI abajo) cuando hay >= 2 pentagramas
            for idx_p, (bloque, espaciado) in enumerate(pentagramas):
                es_mano_izq = (len(pentagramas) >= 2) and (idx_p % 2 == 1)
                voz = "fa" if es_mano_izq else "sol"
                mano = "izquierda" if es_mano_izq else "derecha"
                paso_base = paso_g2 if es_mano_izq else paso_e4

                y_top, y_bot = bloque[0], bloque[4]
                paso_semilinea = espaciado / 2.0
                margen = int(espaciado * 2.8)
                y0 = max(0, int(y_top - margen))
                y1 = min(H, int(y_bot + margen))

                banda = oscuro[y0:y1, :].copy()
                for ly in bloque:
                    ry = int(round(ly)) - y0
                    for dy in (-1, 0, 1):
                        if 0 <= ry + dy < banda.shape[0]:
                            banda[ry + dy, :] = 0

                x_inicio = int(W * 0.12)
                x_fin = int(W * 0.94)
                col_sum = banda[:, x_inicio:x_fin].sum(axis=0)
                min_pix = max(4, int(espaciado * 0.42))
                max_pix = int(espaciado * 3.4)
                ancho_min = max(4, int(espaciado * 0.42))

                x = 0
                pulso_local = 0
                while x < len(col_sum):
                    if min_pix <= col_sum[x] <= max_pix:
                        x_end = x
                        while x_end < len(col_sum) and col_sum[x_end] >= min_pix:
                            x_end += 1
                        if ancho_min <= (x_end - x) <= int(espaciado * 2.0):
                            sub = banda[:, x_inicio + x:x_inicio + x_end]
                            fila_sum = sub.sum(axis=1)
                            filas_activas = np.where(fila_sum >= max(2, int((x_end - x) * 0.35)))[0]
                            if len(filas_activas) > 0:
                                # Segmentar posibles múltiples cabezas de nota apiladas (acorde) en la misma columna X
                                grupos_y = [[filas_activas[0]]]
                                for fy in filas_activas[1:]:
                                    if fy - grupos_y[-1][-1] <= max(3, int(espaciado * 0.55)):
                                        grupos_y[-1].append(fy)
                                    else:
                                        grupos_y.append([fy])

                                notas_acorde = []
                                for gy in grupos_y[:4]:
                                    y_centro = y0 + float(np.mean(gy))
                                    pasos = int(round((y_bot - y_centro) / paso_semilinea))
                                    if -9 <= pasos <= 15:
                                        idx_abs = paso_base + pasos
                                        octava = max(1, min(7, idx_abs // 7))
                                        letra = letras_diatonicas[idx_abs % 7]
                                        cand = f"{letra}{octava}"
                                        try:
                                            v_n = valor_nota(cand)
                                            rect_n = {
                                                "pagina": pag,
                                                "x": round((x_inicio + x) / W, 4),
                                                "y": round(max(0.0, (y_centro - espaciado * 0.55) / H), 4),
                                                "w": round(max(0.01, (x_end - x) / W), 4),
                                                "h": round(max(0.01, (espaciado * 1.1) / H), 4),
                                            }
                                            notas_acorde.append({
                                                "midi": a_midi_num(v_n),
                                                "nombre": cand,
                                                "pdf_rect": rect_n,
                                            })
                                        except ErrorBazilio:
                                            pass

                                if notas_acorde:
                                    notas_acorde.sort(key=lambda item: item["midi"])
                                    for n_it in notas_acorde:
                                        if es_mano_izq:
                                            notas_fa_omr.append(n_it["nombre"])
                                        else:
                                            notas_sol_omr.append(n_it["nombre"])
                                    b_pos = beat_global + pulso_local
                                    prim = notas_acorde[0]
                                    eventos_omr.append({
                                        "compas": int(b_pos // 4) + 1,
                                        "inicio": round(b_pos * dur_beat, 4),
                                        "duracion": dur_beat,
                                        "beat_inicio": b_pos,
                                        "duracion_beats": 0.92,
                                        "mano": mano,
                                        "clave": voz,
                                        "voz": voz,
                                        "midi": prim["midi"],
                                        "nota": prim["nombre"],
                                        "pdf_rect": prim["pdf_rect"],
                                        "notas": notas_acorde,
                                    })
                                    pulso_local += 1
                        x = x_end + max(3, int(espaciado * 0.5))
                    else:
                        x += 1

                if not es_mano_izq and len(pentagramas) < 2:
                    beat_global += pulso_local
                elif es_mano_izq:
                    beat_global += max(pulso_local, 4)

    if not eventos_omr:
        return None

    eventos_omr.sort(key=lambda e: (e["beat_inicio"], 0 if e["mano"] == "derecha" else 1))
    return {
        "version": "2.3",
        "origen": "omr_doble_pentagrama",
        "compas": "4/4",
        "tempos": [{"compas": 1, "bpm": 120}],
        "tempo": 120,
        "instrumento": "piano",
        "notas_sol": notas_sol_omr,
        "notas_fa": notas_fa_omr,
        "eventos": eventos_omr,
        "metodo": "Reconocimiento Óptico Polifónico de Doble Pentagrama (OMR 300 DPI)",
    }


def _extraer_notas_de_pdf(ruta_pdf):
    """
    Tubería Universal Offline en 5 Niveles (Especificación v2.3):
    - Nivel 1: Metadatos Embebidos Bazilio (/BazilioScoreJSON) (< 10 ms)
    - Nivel 2: Fuentes Locales Asociadas (.ly / .bzl) con acordes y cajas pdf_rect
    - Nivel 3: Anotaciones Vectoriales LilyPond (/Rect + textedit://)
    - Nivel 4: Extracción Vectorial de Objetos PDF y Glifos SMuFL (Beethoven Virus y PDFs editoriales)
    - Nivel 5: Motor OMR Polifónico de Doble Pentagrama (300 DPI Offline con pdftoppm + numpy)
    """
    # Nivel 1 · Metadatos Embebidos Bazilio (/BazilioScoreJSON)
    meta_v23 = extraer_metadatos_bazilio_pdf(ruta_pdf)
    if meta_v23 and meta_v23.get("eventos"):
        return {
            "version": "2.3",
            "origen": "metadatos_bazilio_v23",
            "compas": meta_v23.get("compas", "4/4"),
            "tempos": meta_v23.get("tempos", [{"compas": 1, "bpm": meta_v23.get("tempo", 120)}]),
            "notas_sol": meta_v23.get("notas_sol", []),
            "notas_fa": meta_v23.get("notas_fa", []),
            "tempo": meta_v23.get("tempo", 120),
            "instrumento": meta_v23.get("instrumento", "piano"),
            "eventos": meta_v23["eventos"],
            "metodo": "Metadatos Embebidos Bazilio v2.3 (/BazilioScoreJSON)",
        }

    nombre_base = os.path.splitext(os.path.basename(ruta_pdf))[0]
    tempo = 120
    instrumento = "piano"

    anots_pdf = _extraer_anotaciones_lilypond_pdf(ruta_pdf)

    # Nivel 2 · Fuentes Locales Asociadas (.ly / .bzl)
    rutas_ly_candidatas = [
        os.path.join(os.path.dirname(ruta_pdf), nombre_base + ".ly"),
        os.path.join(PROGRAMAS_DIR, nombre_base + ".ly"),
        os.path.join(PRUEBAS_AUDIO_DIR, nombre_base + ".ly"),
    ]
    if anots_pdf:
        ly_ref = anots_pdf[0]["ly_file"]
        rutas_ly_candidatas.append(os.path.join(PROGRAMAS_DIR, ly_ref))
        rutas_ly_candidatas.append(os.path.join(PRUEBAS_AUDIO_DIR, ly_ref))

    for ruta_ly in rutas_ly_candidatas:
        if os.path.exists(ruta_ly):
            with open(ruta_ly, encoding="utf-8", errors="ignore") as f:
                ly_info = _tokenizar_posiciones_ly(f.read())
            notas_pos = ly_info["notas_pos"]
            if notas_pos:
                tempo = ly_info["tempo"]
                instrumento = ly_info["instrumento"]
                notas_sol, notas_fa = [], []
                rects_sol, rects_fa = [], []
                pulsos_sol, pulsos_fa = [], []

                usadas = set()
                for idx_n, np_item in enumerate(notas_pos):
                    mejor_rect = None
                    mejor_dist = 999999
                    mejor_k = None
                    for k, an in enumerate(anots_pdf):
                        if k in usadas:
                            continue
                        if an["linea"] == np_item["linea"]:
                            dist = abs(an["col"] - np_item["col"])
                            if dist < mejor_dist and dist <= 8:
                                mejor_dist = dist
                                mejor_rect = an["pdf_rect"]
                                mejor_k = k
                    if mejor_k is not None:
                        usadas.add(mejor_k)
                    elif idx_n < len(anots_pdf) and idx_n not in usadas:
                        mejor_rect = anots_pdf[idx_n]["pdf_rect"]
                        usadas.add(idx_n)
                    elif anots_pdf:
                        mejor_rect = anots_pdf[min(idx_n, len(anots_pdf) - 1)]["pdf_rect"]

                    if np_item["voz"] == "fa":
                        notas_fa.append(np_item["nota"])
                        rects_fa.append(mejor_rect)
                        pulsos_fa.append(np_item.get("pulso", len(notas_fa) - 1))
                    else:
                        notas_sol.append(np_item["nota"])
                        rects_sol.append(mejor_rect)
                        pulsos_sol.append(np_item.get("pulso", len(notas_sol) - 1))

                eventos = _construir_eventos_sincronizados(
                    notas_sol, notas_fa, tempo, rects_sol, rects_fa, pulsos_sol, pulsos_fa
                )
                return {
                    "version": "2.3",
                    "origen": "fuente_lilypond_local",
                    "compas": "4/4",
                    "tempos": [{"compas": 1, "bpm": tempo}],
                    "notas_sol": notas_sol,
                    "notas_fa": notas_fa,
                    "tempo": tempo,
                    "instrumento": instrumento,
                    "eventos": eventos,
                    "metodo": "LilyPond PianoStaff + Coordenadas exactas pdf_rect",
                }

    # Nivel 3 · Anotaciones Vectoriales LilyPond (/Rect + textedit://)
    if anots_pdf:
        ys = [a["y1_pt"] for a in anots_pdf]
        y_med = sorted(ys)[len(ys) // 2]
        letras = "CDEFGAB"
        paso_c4 = 4 * 7
        notas_rect = []
        rects_list = []
        for a in anots_pdf:
            pasos = int(round((a["y1_pt"] - y_med) / 2.491))
            if -14 <= pasos <= 14:
                idx_abs = paso_c4 + pasos
                octava = max(1, min(7, idx_abs // 7))
                letra = letras[idx_abs % 7]
                cand = f"{letra}{octava}"
                try:
                    valor_nota(cand)
                    notas_rect.append(cand)
                    rects_list.append(a["pdf_rect"])
                except ErrorBazilio:
                    pass
        if notas_rect:
            eventos = _construir_eventos_sincronizados(notas_rect, [], tempo, rects_list, [])
            return {
                "version": "2.3",
                "origen": "anotaciones_lilypond_rect",
                "compas": "4/4",
                "tempos": [{"compas": 1, "bpm": tempo}],
                "notas_sol": notas_rect,
                "notas_fa": [],
                "tempo": tempo,
                "instrumento": instrumento,
                "eventos": eventos,
                "metodo": "Coordenadas vectoriales /Rect en PDF",
            }

    # Nivel 4 · Extracción Vectorial de Objetos PDF y Glifos SMuFL (Beethoven Virus y PDFs Editoriales)
    res_smufl = _extraer_partitura_vectorial_smufl_pdf(ruta_pdf)
    if res_smufl and res_smufl.get("eventos"):
        return res_smufl

    # Respaldo texto musical explícito (C4 B3...) incrustado en PDF
    try:
        r = subprocess.run(["pdftotext", ruta_pdf, "-"], capture_output=True, text=True)
        texto_pdf = r.stdout or ""
        m_tempo = re.search(r"=\s*(\d{2,3})", texto_pdf)
        if m_tempo:
            t_val = int(m_tempo.group(1))
            if 20 <= t_val <= 300:
                tempo = t_val

        notas_txt = []
        for tok in re.findall(r"\b([A-G][#b]?[0-8])\b", texto_pdf):
            try:
                valor_nota(tok)
                notas_txt.append(tok)
            except ErrorBazilio:
                pass
        if len(notas_txt) >= 2:
            rects_aprox = [
                {
                    "pagina": 1,
                    "x": round(0.14 + 0.76 * ((i % 12) / 12.0), 4),
                    "y": round(0.18 + 0.12 * (i // 12), 4),
                    "w": 0.02,
                    "h": 0.025,
                }
                for i in range(len(notas_txt))
            ]
            eventos = _construir_eventos_sincronizados(notas_txt, [], tempo, rects_aprox, [])
            return {
                "version": "2.3",
                "origen": "texto_pdf",
                "compas": "4/4",
                "tempos": [{"compas": 1, "bpm": tempo}],
                "notas_sol": notas_txt,
                "notas_fa": [],
                "tempo": tempo,
                "instrumento": instrumento,
                "eventos": eventos,
                "metodo": "Texto musical incrustado en PDF",
            }
    except Exception:
        pass

    # Nivel 5 · Motor OMR Polifónico de Doble Pentagrama (300 DPI Offline con pdftoppm + numpy)
    res_omr = _omr_desde_pdf_imagen(ruta_pdf)
    if res_omr and res_omr.get("eventos"):
        return res_omr

    raise ErrorBazilio(
        "No se pudieron detectar notas válidas en este PDF. Asegúrate de subir una partitura en PDF legible."
    )


# ---------- Soporte para el Motor Local PDF.js (Renderizado en #pdfCanvasRender) ----------
_REGISTRO_PDF_TOKENS = {}
_REGISTRO_PDF_DIMS = {}


def _registrar_ruta_pdf(ruta_abs):
    st = os.stat(ruta_abs)
    semilla = f"{ruta_abs}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8")
    token = hashlib.sha1(semilla).hexdigest()[:16]
    _REGISTRO_PDF_TOKENS[token] = ruta_abs

    num_pages, w_pt_real, h_pt_real = _dimensiones_pdf_info(ruta_abs)
    _REGISTRO_PDF_DIMS[token] = (w_pt_real, h_pt_real)

    # Normalizar dimensiones de visualización a base A4 (595.28 pt de ancho) manteniendo proporción exacta
    if w_pt_real > 850.0:
        factor = 595.28 / w_pt_real
        w_disp = 595.28
        h_disp = round(h_pt_real * factor, 2)
    else:
        w_disp, h_disp = w_pt_real, h_pt_real

    return {
        "exito": True,
        "token": token,
        "numPages": num_pages,
        "widthPt": w_disp,
        "heightPt": h_disp,
    }


def _resolver_url_local_a_ruta(url_rel):
    limpia = (url_rel or "").split("#")[0].split("?")[0].strip()
    if limpia.startswith("/programas/pdfs_subidos/"):
        cand = os.path.join(PDF_UPLOAD_DIR, os.path.basename(limpia))
    elif limpia.startswith("/programas/"):
        cand = os.path.join(PROGRAMAS_DIR, os.path.basename(limpia))
    elif limpia.startswith("/pruevasaudi/"):
        cand = os.path.join(PRUEBAS_AUDIO_DIR, os.path.basename(limpia))
    else:
        cand = os.path.join(PROGRAMAS_DIR, os.path.basename(limpia))
    return cand if os.path.exists(cand) else None


@app.route('/api/pdf-meta', methods=['GET'])
def api_pdf_meta():
    url_rel = request.args.get('url', '')
    ruta = _resolver_url_local_a_ruta(url_rel)
    if not ruta:
        return jsonify({"exito": False, "error": f"PDF no encontrado: {url_rel}"}), 404
    return jsonify(_registrar_ruta_pdf(ruta))


@app.route('/api/pdf-registrar-local', methods=['POST'])
def api_pdf_registrar_local():
    data = request.json or {}
    data_url = data.get("dataUrl", "")
    if not data_url:
        return jsonify({"exito": False, "error": "Sin datos PDF"}), 400
    partes = data_url.split(",", 1)
    b64 = partes[1] if len(partes) > 1 else partes[0]
    raw = base64.b64decode(b64)
    digest = hashlib.sha1(raw).hexdigest()[:16]
    ruta_pdf = os.path.join(PDF_RENDER_CACHE_DIR, f"idb_{digest}.pdf")
    if not os.path.exists(ruta_pdf):
        with open(ruta_pdf, "wb") as f:
            f.write(raw)
    return jsonify(_registrar_ruta_pdf(ruta_pdf))


@app.route('/api/pdf-pagina', methods=['GET'])
def api_pdf_pagina():
    token = re.sub(r"[^a-f0-9]", "", request.args.get("token", ""))
    pagina = max(1, int(request.args.get("pagina", "1")))
    dpi_solicitado = max(72, min(240, int(request.args.get("dpi", "150"))))

    ruta_pdf = _REGISTRO_PDF_TOKENS.get(token)
    if not ruta_pdf or not os.path.exists(ruta_pdf):
        cand = os.path.join(PDF_RENDER_CACHE_DIR, f"idb_{token}.pdf")
        if os.path.exists(cand):
            ruta_pdf = cand
        else:
            return jsonify({"error": "Token PDF expirado o inválido"}), 404

    w_pt_real = _REGISTRO_PDF_DIMS.get(token, (None, None))[0]
    if not w_pt_real:
        _, w_pt_real, h_pt_real = _dimensiones_pdf_info(ruta_pdf)
        _REGISTRO_PDF_DIMS[token] = (w_pt_real, h_pt_real)

    # Ajustar DPI real pasado a pdftoppm cuando el PDF tiene páginas gigantes en puntos (ej. 2976x4209 pt)
    escala_pt = 595.28 / max(100.0, w_pt_real)
    dpi_efectivo = max(24, min(240, int(round(dpi_solicitado * escala_pt))))

    nombre_png = f"pg_{token}_p{pagina}_d{dpi_efectivo}.png"
    ruta_png = os.path.join(PDF_RENDER_CACHE_DIR, nombre_png)
    if not os.path.exists(ruta_png):
        prefijo = os.path.join(PDF_RENDER_CACHE_DIR, f"pg_{token}_p{pagina}_d{dpi_efectivo}")
        r = subprocess.run(
            ["pdftoppm", "-png", "-r", str(dpi_efectivo), "-f", str(pagina), "-l", str(pagina), "-singlefile", ruta_pdf, prefijo],
            capture_output=True,
        )
        if r.returncode != 0 or not os.path.exists(ruta_png):
            return jsonify({"error": "No se pudo rasterizar la página PDF"}), 500

    resp = send_from_directory(PDF_RENDER_CACHE_DIR, nombre_png, mimetype="image/png")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


def _nombre_token(lexer, tipo, texto):
    if tipo == -1:
        return "EOF"
    nombre = lexer.ruleNames[tipo - 1]
    return texto if nombre.startswith("T__") else nombre


def _arbol_a_json(nodo, rule_names):
    if nodo.getChildCount() == 0:
        return {"tipo": "token", "texto": nodo.getText()}
    regla = rule_names[nodo.getRuleIndex()] if hasattr(nodo, "getRuleIndex") else "nodo"
    hijos = [_arbol_a_json(nodo.getChild(i), rule_names) for i in range(nodo.getChildCount())]
    return {"tipo": "regla", "nombre": regla, "hijos": hijos}


@app.route('/')
def index():
    return send_from_directory('Fronted', 'index.html')


@app.route('/partitura.html')
def route_partitura():
    return send_from_directory('Fronted', 'documentacion.html')


@app.route('/pdf.html')
def route_pdf():
    return send_from_directory('Fronted', 'analizador.html')


@app.route('/api/nota-sf2/<instrumento>/<int:midi>', methods=['GET'])
def api_nota_sf2(instrumento, midi):
    if not 21 <= midi <= 108:
        return jsonify({"error": "MIDI fuera de rango"}), 400
    try:
        inst_num, _ = resolver_instrumento(int(instrumento) if instrumento.isdigit() else instrumento)
    except ErrorBazilio:
        inst_num = 0

    prog_sf2 = obtener_programa_sf2_audible(inst_num)
    cache_dir = os.path.join(PROGRAMAS_DIR, 'cache_notas')
    os.makedirs(cache_dir, exist_ok=True)
    nombre_mp3 = f"inst_{prog_sf2}_m_{midi}.mp3"
    ruta_mp3 = os.path.join(cache_dir, nombre_mp3)

    if not os.path.exists(ruta_mp3):
        val_encontrado = None
        for k in range(0, 52):
            for cand in (k, k + 0.5):
                try:
                    if info_nota(cand)["midi"] == midi:
                        val_encontrado = cand
                        break
                except ErrorBazilio:
                    pass
            if val_encontrado is not None:
                break
        if val_encontrado is None:
            return jsonify({"error": "Nota no encontrada"}), 404

        with tempfile.TemporaryDirectory() as tmp:
            mid_tmp = os.path.join(tmp, "n.mid")
            wav_tmp = os.path.join(tmp, "n.wav")
            escribir_midi([val_encontrado], mid_tmp, tempo=80, instrumento=prog_sf2)
            r1 = subprocess.run(["timidity", "-Ow", "-o", wav_tmp, mid_tmp], capture_output=True)
            if r1.returncode == 0 and os.path.exists(wav_tmp):
                subprocess.run(
                    ["ffmpeg", "-y", "-loglevel", "error", "-i", wav_tmp,
                     "-codec:a", "libmp3lame", "-qscale:a", "3", ruta_mp3],
                    capture_output=True,
                )

    if os.path.exists(ruta_mp3):
        return send_from_directory(cache_dir, nombre_mp3, mimetype="audio/mpeg")
    return jsonify({"error": "No se pudo sintetizar la muestra"}), 500


# 45 anclas de alta densidad (cada 2 semitonos desde A0=21 hasta C8=108 -> máx ±1 semitono de transposición)
ANCLAS_BANCO_MIDI = list(range(21, 109, 2)) + [108]
SLOT_BANCO_SEC = 2.4

# Parches reales grabados en estudio presentes en /usr/share/soundfonts/freepats-general-midi.sf2 (322 MB)
PROGRAMS_PRESENTES_SF2 = {
    0, 1, 3, 4, 5, 13, 14, 16, 17, 18, 19, 24, 25, 26, 27, 28, 30, 33, 38, 39,
    46, 47, 50, 51, 62, 63, 66, 71, 74, 79, 80, 82, 86, 87, 88, 91, 92, 95,
    97, 98, 101, 103, 108, 109, 126,
}

# Instrumentos acústicos/orquestales faltantes en freepats que ahora reciben su propio modelo físico dedicado
# en acustica_instrumentos.py para que suenen fieles al instrumento real (y no como sintetizadores).
INSTRUMENTOS_MODELO_ACUSTICO_DEDICADO = {
    6, 7, 8, 9, 10, 11, 12, 15,
    20, 21, 22, 23,
    32, 34, 35, 36, 37,
    40, 41, 42, 43, 44, 45, 48, 49,
    52, 53, 54, 55,
    56, 57, 58, 59, 60, 61,
    64, 65, 67, 68, 69, 70,
    72, 73, 75, 76, 77, 78,
    104, 105, 106, 107, 110, 111,
    112, 113, 114, 115, 116, 117, 118,
}

MAPA_GM_A_SF2_AUDIBLE = {
    # Pianos (0-7)
    0: 0, 1: 1, 2: 1, 3: 3, 4: 4, 5: 5, 6: 25, 7: 4,
    # Percusión cromática (8-15)
    8: 98, 9: 14, 10: 98, 11: 14, 12: 13, 13: 13, 14: 14, 15: 46,
    # Órganos y acordeones (16-23)
    16: 16, 17: 17, 18: 18, 19: 19, 20: 19, 21: 16, 22: 16, 23: 19,
    # Guitarras (24-31)
    24: 24, 25: 25, 26: 26, 27: 27, 28: 28, 29: 30, 30: 30, 31: 27,
    # Bajos (32-39)
    32: 33, 33: 33, 34: 33, 35: 33, 36: 38, 37: 39, 38: 38, 39: 39,
    # Cuerdas y orquesta (40-47)
    40: 92, 41: 92, 42: 50, 43: 33, 44: 50, 45: 46, 46: 46, 47: 47,
    # Ensamble y coros (48-55)
    48: 50, 49: 51, 50: 50, 51: 51, 52: 91, 53: 91, 54: 91, 55: 47,
    # Metales (56-63)
    56: 62, 57: 63, 58: 63, 59: 62, 60: 63, 61: 62, 62: 62, 63: 63,
    # Lengüeta y maderas (64-71)
    64: 66, 65: 66, 66: 66, 67: 66, 68: 71, 69: 71, 70: 66, 71: 71,
    # Flautas y viento (72-79)
    72: 74, 73: 74, 74: 74, 75: 79, 76: 79, 77: 74, 78: 79, 79: 79,
    # Synth Lead (80-87)
    80: 80, 81: 87, 82: 82, 83: 82, 84: 87, 85: 91, 86: 86, 87: 87,
    # Synth Pad (88-95)
    88: 88, 89: 92, 90: 88, 91: 91, 92: 92, 93: 95, 94: 95, 95: 95,
    # Synth FX (96-103)
    96: 97, 97: 97, 98: 98, 99: 97, 100: 98, 101: 101, 102: 103, 103: 103,
    # Étnicos (104-111)
    104: 25, 105: 25, 106: 24, 107: 46, 108: 108, 109: 109, 110: 92, 111: 109,
    # Percusión melódica y efectos (112-127)
    112: 14, 113: 13, 114: 108, 115: 13, 116: 47, 117: 47, 118: 47, 119: 95,
    120: 28, 121: 79, 122: 95, 123: 79, 124: 14, 125: 103, 126: 126, 127: 47,
}


def obtener_programa_sf2_audible(inst_num):
    """Devuelve el número de programa SF2 real y audible (0..127) para cualquier instrumento General MIDI."""
    n = max(0, min(127, int(inst_num)))
    if n in PROGRAMS_PRESENTES_SF2:
        return n
    return MAPA_GM_A_SF2_AUDIBLE.get(n, 0)


def _generar_banco_sf2_mp3(inst_num):
    """
    Genera y guarda en caché un banco MP3 estéreo de estudio a 192 kbps con 45 anclas (SLOT_BANCO_SEC = 2.4s):
    - Si el instrumento tiene muestras reales en el SoundFont SF2 de 322 MB (ej. Piano de Cola 0, Guitarra 24,
      Saxofón 66, Clarinete 71, Arpa 46, Órganos 16..19), lo captura en alta fidelidad sin chorus artificial.
    - Si el instrumento acústico falta en freepats (ej. Violín 40, Violonchelo 42, Trompeta 56, Flauta 73,
      Marimba 12, Clavecín 6, Coro 52, Acordeón 21), sintetiza su modelo acústico físico real con formantes
      mediante acustica_instrumentos.py para que suene fiel al instrumento original.
    """
    import struct
    from bazilio import _vlq

    n_inst = max(0, min(127, int(inst_num)))
    cache_dir = os.path.join(PROGRAMAS_DIR, 'cache_notas')
    os.makedirs(cache_dir, exist_ok=True)

    usa_modelo_dedicado = (n_inst not in PROGRAMS_PRESENTES_SF2) and (n_inst in INSTRUMENTOS_MODELO_ACUSTICO_DEDICADO)
    if usa_modelo_dedicado:
        nombre_mp3 = f"banco_hq_ac_{n_inst}.mp3"
    else:
        prog_sf2 = obtener_programa_sf2_audible(n_inst)
        nombre_mp3 = f"banco_hq_sf2_{prog_sf2}.mp3"

    ruta_mp3 = os.path.join(cache_dir, nombre_mp3)
    if os.path.exists(ruta_mp3) and os.path.getsize(ruta_mp3) > 25000:
        return cache_dir, nombre_mp3

    with tempfile.TemporaryDirectory() as tmp:
        wav_tmp = os.path.join(tmp, "banco_hq.wav")
        if usa_modelo_dedicado:
            script_acustica = os.path.join(BASE_DIR, "acustica_instrumentos.py")
            py_sys = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3"
            subprocess.run([py_sys, script_acustica, str(n_inst), wav_tmp], capture_output=True)

        if not os.path.exists(wav_tmp):
            prog_sf2 = obtener_programa_sf2_audible(n_inst)
            # 100 BPM -> 1 negra = 0.600s exactos; 3 negras nota (1.80s) + 1 negra cola (0.60s) = 2.400s exactos por slot
            ticks_por_negra = 480
            dur_nota = ticks_por_negra * 3
            dur_pausa = ticks_por_negra * 1

            pista = bytearray()
            pista.extend(_vlq(0))
            pista.extend(b"\xFF\x51\x03")
            pista.extend((600_000).to_bytes(3, "big"))
            pista.extend(_vlq(0))
            pista.extend(bytes([0xC0, prog_sf2 & 0x7F]))

            for idx, midi_num in enumerate(ANCLAS_BANCO_MIDI):
                pista.extend(_vlq(0 if idx == 0 else dur_pausa))
                pista.extend(bytes([0x90, midi_num, 106]))
                pista.extend(_vlq(dur_nota))
                pista.extend(bytes([0x80, midi_num, 0]))

            pista.extend(_vlq(dur_pausa))
            pista.extend(b"\xFF\x2F\x00")

            cabecera = b"MThd" + struct.pack(">IHhh", 6, 0, 1, ticks_por_negra)
            bloque_pista = b"MTrk" + struct.pack(">I", len(pista)) + bytes(pista)
            mid_tmp = os.path.join(tmp, "banco.mid")
            with open(mid_tmp, "wb") as f:
                f.write(cabecera + bloque_pista)

            subprocess.run(
                ["timidity", "-Ow", "-A", "105", "-EFreverb=G,20", "-EFchorus=d", "-o", wav_tmp, mid_tmp],
                capture_output=True,
            )

        if os.path.exists(wav_tmp):
            subprocess.run(
                [
                    "ffmpeg", "-y", "-loglevel", "error", "-i", wav_tmp,
                    "-codec:a", "libmp3lame", "-b:a", "192k", "-write_xing", "0", ruta_mp3,
                ],
                capture_output=True,
            )

    return cache_dir, nombre_mp3


@app.route('/api/banco-sf2/<instrumento>', methods=['GET'])
def api_banco_sf2(instrumento):
    try:
        inst_num, _ = resolver_instrumento(int(instrumento) if instrumento.isdigit() else instrumento)
    except ErrorBazilio:
        inst_num = 0

    cache_dir, nombre_mp3 = _generar_banco_sf2_mp3(inst_num)
    ruta_mp3 = os.path.join(cache_dir, nombre_mp3)
    if not os.path.exists(ruta_mp3):
        return jsonify({"error": "No se pudo generar el banco acústico local."}), 500

    resp = send_from_directory(cache_dir, nombre_mp3, mimetype="audio/mpeg")
    resp.headers["X-Anclas-Midi"] = ",".join(str(m) for m in ANCLAS_BANCO_MIDI)
    resp.headers["X-Slot-Sec"] = str(SLOT_BANCO_SEC)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@app.route('/<path:filename>')
def serve_static(filename):
    return send_from_directory('Fronted', filename)


@app.route('/programas/<path:filename>')
def serve_programa_file(filename):
    return send_from_directory(PROGRAMAS_DIR, filename)


@app.route('/pruevasaudi/<path:filename>')
def serve_pruevasaudi_file(filename):
    return send_from_directory(PRUEBAS_AUDIO_DIR, filename)


@app.route('/api/instrumentos', methods=['GET'])
def api_instrumentos():
    populares = [
        {"numero": 0, "nombre": "piano", "gm": INSTRUMENTOS_GM[0], "etiqueta": "Piano de cola (0)"},
        {"numero": 4, "nombre": "piano electrico", "gm": INSTRUMENTOS_GM[4], "etiqueta": "Piano eléctrico (4)"},
        {"numero": 6, "nombre": "harpsichord", "gm": INSTRUMENTOS_GM[6], "etiqueta": "Clavecín / Harpsichord (6)"},
        {"numero": 10, "nombre": "music box", "gm": INSTRUMENTOS_GM[10], "etiqueta": "Caja musical (10)"},
        {"numero": 12, "nombre": "marimba", "gm": INSTRUMENTOS_GM[12], "etiqueta": "Marimba (12)"},
        {"numero": 19, "nombre": "organo", "gm": INSTRUMENTOS_GM[19], "etiqueta": "Órgano de iglesia (19)"},
        {"numero": 24, "nombre": "guitarra", "gm": INSTRUMENTOS_GM[24], "etiqueta": "Guitarra clásica (24)"},
        {"numero": 27, "nombre": "guitarra electrica", "gm": INSTRUMENTOS_GM[27], "etiqueta": "Guitarra eléctrica (27)"},
        {"numero": 32, "nombre": "bajo", "gm": INSTRUMENTOS_GM[32], "etiqueta": "Bajo acústico (32)"},
        {"numero": 40, "nombre": "violin", "gm": INSTRUMENTOS_GM[40], "etiqueta": "Violín (40)"},
        {"numero": 41, "nombre": "viola", "gm": INSTRUMENTOS_GM[41], "etiqueta": "Viola (41)"},
        {"numero": 42, "nombre": "cello", "gm": INSTRUMENTOS_GM[42], "etiqueta": "Violonchelo / Cello (42)"},
        {"numero": 46, "nombre": "arpa", "gm": INSTRUMENTOS_GM[46], "etiqueta": "Arpa orquestal (46)"},
        {"numero": 48, "nombre": "cuerdas", "gm": INSTRUMENTOS_GM[48], "etiqueta": "Ensamble de cuerdas (48)"},
        {"numero": 52, "nombre": "coro", "gm": INSTRUMENTOS_GM[52], "etiqueta": "Coro (52)"},
        {"numero": 56, "nombre": "trompeta", "gm": INSTRUMENTOS_GM[56], "etiqueta": "Trompeta (56)"},
        {"numero": 57, "nombre": "trombon", "gm": INSTRUMENTOS_GM[57], "etiqueta": "Trombón (57)"},
        {"numero": 65, "nombre": "saxofon", "gm": INSTRUMENTOS_GM[65], "etiqueta": "Saxofón alto (65)"},
        {"numero": 71, "nombre": "clarinete", "gm": INSTRUMENTOS_GM[71], "etiqueta": "Clarinete (71)"},
        {"numero": 73, "nombre": "flauta", "gm": INSTRUMENTOS_GM[73], "etiqueta": "Flauta (73)"},
        {"numero": 79, "nombre": "ocarina", "gm": INSTRUMENTOS_GM[79], "etiqueta": "Ocarina (79)"},
        {"numero": 80, "nombre": "sintetizador", "gm": INSTRUMENTOS_GM[80], "etiqueta": "Sintetizador Lead (80)"},
    ]
    todos = [{"numero": i, "gm": nombre} for i, nombre in enumerate(INSTRUMENTOS_GM)]
    return jsonify({"populares": populares, "todos": todos, "alias": ALIAS_INSTRUMENTOS})


@app.route('/api/verificar-nota', methods=['GET', 'POST'])
def api_verificar_nota():
    if request.method == 'POST':
        nota = (request.json or {}).get('nota', '').strip()
    else:
        nota = request.args.get('nota', '').strip()
    if not nota:
        return jsonify({"valida": False, "error": "Ingresa una nota (ej. C#4, Db4, Bb3, E#4)."}), 400
    try:
        val = valor_nota(nota)
        return jsonify({"valida": True, "entrada": nota, "info": info_nota(val)})
    except ErrorBazilio as e:
        return jsonify({"valida": False, "entrada": nota, "error": str(e)}), 200


@app.route('/salud', methods=['GET'])
def api_salud():
    """Verificación de salud del servidor Flask (Actividad 3 y despliegue en la nube)."""
    return jsonify({"estado": "ok", "version": "1.0"})


@app.route('/api/ejemplos', methods=['GET'])
def api_ejemplos():
    """Devuelve la lista [{nombre, codigo}] de los archivos en ejemplos/*.bzl (Actividad 3)."""
    lista = []
    carpeta_ejemplos = os.path.join(BASE_DIR, "ejemplos")
    for ruta in sorted(glob.glob(os.path.join(carpeta_ejemplos, "*.bzl"))):
        with open(ruta, encoding="utf-8") as f:
            lista.append({
                "nombre": os.path.splitext(os.path.basename(ruta))[0],
                "codigo": f.read(),
            })
    return jsonify(lista)


@app.route('/api/ejecutar', methods=['POST'])
def api_ejecutar():
    """Ejecuta un programa Bazilio y devuelve canales, salida, tempo, lilypond y midi_b64 (Actividad 3)."""
    datos = request.get_json(silent=True)
    if not isinstance(datos, dict) or not isinstance(datos.get("codigo"), str):
        return jsonify({"ok": False, "error": "Envía un JSON con el campo «codigo»."}), 400
    if len(datos["codigo"]) > MAX_CODIGO_CHARS:
        return jsonify({"ok": False, "error": f"El código excede el límite permitido ({MAX_CODIGO_CHARS} caracteres)."}), 400

    entrada_raw = datos.get("entrada", "")
    flujo_entrada = io.StringIO(entrada_raw if isinstance(entrada_raw, str) else "")
    consola = []
    try:
        interp = ejecutar(datos["codigo"], entrada=flujo_entrada, salida=consola.append)
    except ErrorBazilio as e:
        return jsonify({
            "ok": False,
            "error": str(e),
            "salida": consola,
            "tempo": 120,
            "canales": [],
            "lilypond": "",
            "midi_b64": "",
        }), 200

    canales_lista = []
    for num_canal in sorted(interp.canales):
        c = interp.canales[num_canal]
        if not c["eventos"]:
            continue
        inst_num = int(c["instrumento"])
        eventos_out = []
        for ev in sorted(c["eventos"], key=lambda x: x["inicio"]):
            meta = info_nota(ev["nota"])
            eventos_out.append({
                "inicio": ev["inicio"],
                "dur": ev["dur"],
                "nota": ev["nota"],
                "midi": meta["midi"],
                "nombre": meta["nombre"],
            })
        canales_lista.append({
            "canal": num_canal,
            "clave": c["clave"],
            "instrumento": inst_num,
            "instrumento_nombre": INSTRUMENTOS_GM[inst_num] if 0 <= inst_num < len(INSTRUMENTOS_GM) else "acoustic grand",
            "eventos": eventos_out,
        })

    ly_texto = a_lilypond(interp) if canales_lista else ""
    midi_b64 = base64.b64encode(a_midi(interp)).decode("ascii") if canales_lista else ""

    return jsonify({
        "ok": True,
        "salida": consola,
        "tempo": interp.tempo,
        "canales": canales_lista,
        "lilypond": ly_texto,
        "midi_b64": midi_b64,
    })


@app.route('/api/ejemplos-actividad2', methods=['GET'])
def api_ejemplos_actividad2():
    """Devuelve los programas Bazilio multicanal de la Actividad 2 listos para compilar y probar en la web."""
    catalogo_a2 = [
        ("duo_re_menor", "Dúo en Re menor (Violín + Cello)", "ejemplos/duo_re_menor.bzl",
         "2 canales (Sol/Fa), violín (40) + cello (42), silencios y teclas negras"),
        ("dos_manos", "Dos Manos · Himno a la Alegría", "ejemplos/dos_manos.bzl",
         "Referencia oficial: 15 notas en Sol (piano 0) + 8 notas en Fa (bajo 32), 110 BPM"),
        ("violin_y_piano", "Violín y Piano", "ejemplos/violin_y_piano.bzl",
         "Dos instrumentos simultáneos en canales independientes (40 y 0)"),
        ("preludio_dos_manos", "Preludio a Dos Manos (32 tiempos)", "programas/preludio_dos_manos_actividad2.bzl",
         "Composición propia Actividad 2: 32 tiempos por mano en Sol y Fa"),
    ]
    salida = []
    for ej_id, titulo, ruta_rel, desc in catalogo_a2:
        ruta_abs = os.path.join(BASE_DIR, ruta_rel)
        if os.path.exists(ruta_abs):
            with open(ruta_abs, encoding="utf-8") as f:
                salida.append({
                    "id": ej_id,
                    "titulo": titulo,
                    "archivo": ruta_rel,
                    "descripcion": desc,
                    "codigo": f.read(),
                })
    return jsonify({"ejemplos": salida})


@app.route('/api/pdfs-disponibles', methods=['GET'])
def api_pdfs_disponibles():
    catalogo = [
        ("Beethoven_Virus__Piano_1792872176284.pdf", "Beethoven Virus (Rafał Bienias)", "/programas/pdfs_subidos/Beethoven_Virus__Piano_1792872176284.pdf"),
    ]
    disponibles = []
    for archivo, titulo, url in catalogo:
        if url.startswith("/pruevasaudi/"):
            carpeta = PRUEBAS_AUDIO_DIR
        elif url.startswith("/programas/pdfs_subidos/"):
            carpeta = PDF_UPLOAD_DIR
        else:
            carpeta = PROGRAMAS_DIR
        if os.path.exists(os.path.join(carpeta, archivo)):
            disponibles.append({"archivo": archivo, "titulo": titulo, "url": url})
    return jsonify({"pdfs": disponibles})


@app.route('/api/leer-pdf', methods=['POST'])
def api_leer_pdf():
    """Lee una partitura en PDF y devuelve el contrato polifónico v2.3 a doble mano con pdf_rect."""
    ruta_pdf = None
    url_pdf = None
    nombre_mostrar = "partitura.pdf"

    if 'archivo' in request.files:
        f = request.files['archivo']
        if not f or not f.filename:
            return jsonify({"exito": False, "error": "No se seleccionó ningún archivo PDF."}), 400
        nombre_seguro = re.sub(r"[^a-zA-Z0-9_.-]", "_", os.path.basename(f.filename))
        if not nombre_seguro.lower().endswith(".pdf"):
            return jsonify({"exito": False, "error": "El archivo debe tener extensión .pdf"}), 400
        ruta_pdf = os.path.join(PDF_UPLOAD_DIR, nombre_seguro)
        f.save(ruta_pdf)
        url_pdf = f"/programas/pdfs_subidos/{nombre_seguro}"
        nombre_mostrar = f.filename
    else:
        data = request.json or {}
        archivo_solicitado = os.path.basename(data.get("archivo", "").strip())
        if not archivo_solicitado:
            return jsonify({"exito": False, "error": "Indica un archivo PDF o sube uno desde tu equipo."}), 400
        cand1 = os.path.join(PROGRAMAS_DIR, archivo_solicitado)
        cand2 = os.path.join(PRUEBAS_AUDIO_DIR, archivo_solicitado)
        cand3 = os.path.join(PDF_UPLOAD_DIR, archivo_solicitado)
        if os.path.exists(cand1):
            ruta_pdf, url_pdf = cand1, f"/programas/{archivo_solicitado}"
        elif os.path.exists(cand2):
            ruta_pdf, url_pdf = cand2, f"/pruevasaudi/{archivo_solicitado}"
        elif os.path.exists(cand3):
            ruta_pdf, url_pdf = cand3, f"/programas/pdfs_subidos/{archivo_solicitado}"
        else:
            return jsonify({"exito": False, "error": f"No se encontró el PDF «{archivo_solicitado}»."}), 404
        nombre_mostrar = archivo_solicitado

    try:
        extraido = _extraer_notas_de_pdf(ruta_pdf)
        notas_sol = extraido["notas_sol"]
        notas_fa = extraido.get("notas_fa") or []
        info_sol = [info_nota(valor_nota(n)) for n in notas_sol]
        info_fa = [info_nota(valor_nota(n)) for n in notas_fa]

        if notas_fa:
            secuencia_texto = " ".join(notas_sol) + " == " + " ".join(notas_fa)
        else:
            secuencia_texto = " ".join(notas_sol)

        return jsonify({
            "exito": True,
            "version": extraido.get("version", "2.3"),
            "origen": extraido.get("origen", "omr_doble_pentagrama"),
            "compas": extraido.get("compas", "4/4"),
            "tempos": extraido.get("tempos", [{"compas": 1, "bpm": extraido.get("tempo", 120)}]),
            "archivo": nombre_mostrar,
            "pdf_url": url_pdf,
            "metodo": extraido.get("metodo", "Lector PDF v2.3"),
            "tempo": extraido.get("tempo", 120),
            "instrumento": extraido.get("instrumento", "piano"),
            "notas_texto": secuencia_texto,
            "notas_sol_texto": " ".join(notas_sol),
            "notas_fa_texto": " ".join(notas_fa),
            "doble_pentagrama": bool(notas_fa),
            "notas": info_sol,
            "notas_secundarias": info_fa,
            "eventos": extraido.get("eventos", []),
        })
    except ErrorBazilio as e:
        return jsonify({"exito": False, "error": str(e), "pdf_url": url_pdf}), 400
    except Exception as e:
        return jsonify({"exito": False, "error": f"No se pudo procesar el PDF: {e}"}), 500


@app.route('/api/analizar', methods=['POST'])
def api_analizar():
    data = request.json or {}
    codigo = data.get('codigo', '')
    voz_sol, _ = _separar_doble_igual(codigo)
    codigo_procesado = _envolver_codigo(voz_sol or codigo)
    if not codigo_procesado:
        return jsonify({"exito": False, "error": "No hay notas para analizar."}), 400

    tokens_salida = []
    notas_detectadas = []
    error_lexico = None
    try:
        lexer = BazilioLexer(InputStream(codigo_procesado))
        flujo_tokens = CommonTokenStream(lexer)
        flujo_tokens.fill()
        for t in flujo_tokens.tokens:
            if t.type == -1:
                continue
            tipo = _nombre_token(lexer, t.type, t.text)
            item = {
                "tipo": tipo,
                "lexema": t.text,
                "linea": t.line,
                "columna": t.column,
            }
            if tipo == "NOTA":
                try:
                    val = valor_nota(t.text)
                    info = info_nota(val)
                    item["nota_info"] = info
                    notas_detectadas.append({"lexema": t.text, "linea": t.line, **info})
                except ErrorBazilio as err_nota:
                    item["nota_error"] = str(err_nota)
            tokens_salida.append(item)
    except Exception as e:
        error_lexico = str(e)

    try:
        arbol = parsear_texto(codigo_procesado)
        ast_texto = arbol.toStringTree(ruleNames=BazilioParser.ruleNames)
        ast_json = _arbol_a_json(arbol, BazilioParser.ruleNames)
        return jsonify({
            "exito": True,
            "codigo_procesado": codigo_procesado,
            "tokens": tokens_salida,
            "notas_detectadas": notas_detectadas,
            "ast_texto": ast_texto,
            "ast_json": ast_json,
        })
    except ErrorBazilio as e:
        return jsonify({
            "exito": False,
            "error": str(e),
            "codigo_procesado": codigo_procesado,
            "tokens": tokens_salida,
            "notas_detectadas": notas_detectadas,
            "ast_texto": "",
            "ast_json": None,
        }), 200
    except Exception as e:
        return jsonify({
            "exito": False,
            "error": error_lexico or str(e),
            "tokens": tokens_salida,
            "notas_detectadas": notas_detectadas,
        }), 500


@app.route('/api/compilar-generar', methods=['POST'])
def compilar_y_generar():
    data = request.json or {}
    codigo = data.get('codigo', '') or data.get('notas', '')
    nombre_archivo = os.path.basename(data.get('nombre', 'programa.bzl').strip() or 'programa.bzl')
    titulo_obra = (data.get('titulo') or '').strip()
    instrumento_ui = data.get('instrumento')
    tempo_ui = data.get('tempo')

    if not nombre_archivo.endswith('.bzl'):
        nombre_archivo += '.bzl'

    voz_sol_txt, voz_fa_txt = _separar_doble_igual(codigo)
    codigo_procesado = _envolver_codigo(voz_sol_txt, instrumento=instrumento_ui, tempo=tempo_ui)
    if not codigo_procesado:
        return jsonify({'exito': False, 'error': 'Por favor ingresa una secuencia de notas (ej. C4 B3 F#4 o acordes (E4 A4 C5)).'}), 400

    ruta_bzl = os.path.join(PROGRAMAS_DIR, nombre_archivo)
    with open(ruta_bzl, 'w', encoding='utf-8') as f:
        f.write(codigo_procesado)

    base_nombre = os.path.splitext(ruta_bzl)[0]
    base_rel = nombre_archivo[:-4]
    if not titulo_obra:
        titulo_obra = base_rel.replace("_", " ").title()

    try:
        arbol = parsear(FileStream(ruta_bzl, encoding="utf-8"))
        consola = []
        interprete = Interprete(salida=consola.append)
        interprete.cargar(arbol)
        interprete.ejecutar("Main")

        pasos_sol_poli, _ = _parsear_secuencia_polifonica(voz_sol_txt)
        tiene_acordes_sol = any(isinstance(p, list) or p is None for p in pasos_sol_poli)
        partitura_principal = pasos_sol_poli if (pasos_sol_poli and tiene_acordes_sol) else interprete.partitura

        partitura_secundaria = None
        notas_secundarias_info = []
        if voz_fa_txt:
            pasos_fa_poli, _ = _parsear_secuencia_polifonica(voz_fa_txt)
            codigo_fa = _envolver_codigo(voz_fa_txt)
            if codigo_fa:
                arbol_fa = parsear_texto(codigo_fa)
                interp_fa = Interprete(salida=lambda *_: None)
                interp_fa.cargar(arbol_fa)
                interp_fa.ejecutar("Main")
                if interp_fa.partitura:
                    tiene_acordes_fa = any(isinstance(p, list) or p is None for p in pasos_fa_poli)
                    partitura_secundaria = pasos_fa_poli if (pasos_fa_poli and tiene_acordes_fa) else interp_fa.partitura
                    notas_secundarias_info = [info_nota(v) for v in interp_fa.partitura]

        # Si hay acordes en MD pero no se especificó MI, activar partitura_secundaria con silencios para usar PianoStaff polifónico
        partitura_sec_efectiva = partitura_secundaria
        if tiene_acordes_sol and not partitura_sec_efectiva:
            partitura_sec_efectiva = [None] * len(partitura_principal)

        archivos_generados = []
        ly_texto = ""
        if interprete.partitura:
            if interprete.usa_multicanal:
                ly_texto = a_lilypond(interprete)
                generados = generar_salida(
                    interprete.partitura,
                    base_nombre,
                    solo_ly=False,
                    tempo=interprete.tempo,
                    instrumento=interprete.instrumento,
                    titulo=titulo_obra,
                    interprete=interprete,
                )
                notas_c1 = [info_nota(e["nota"]) for e in interprete.canales[1]["eventos"]]
                notas_otros = [
                    info_nota(e["nota"])
                    for ch_idx in range(2, MAX_CANALES + 1)
                    for e in interprete.canales[ch_idx]["eventos"]
                ]
                notas_info = notas_c1 if notas_c1 else [info_nota(v) for v in interprete.partitura]
                if notas_otros:
                    notas_secundarias_info = notas_otros
            else:
                eventos_ly = None if (tiene_acordes_sol or partitura_sec_efectiva) else interprete.eventos
                ly_texto = texto_lilypond(
                    partitura_principal,
                    tempo=interprete.tempo,
                    instrumento=interprete.instrumento,
                    eventos=eventos_ly,
                    partitura_secundaria=partitura_sec_efectiva,
                    titulo=titulo_obra,
                )
                generados = generar_salida(
                    partitura_principal,
                    base_nombre,
                    solo_ly=False,
                    tempo=interprete.tempo,
                    instrumento=interprete.instrumento,
                    eventos=eventos_ly,
                    partitura_secundaria=partitura_sec_efectiva,
                    titulo=titulo_obra,
                )
                notas_info = [info_nota(v) for v in interprete.partitura]
            archivos_generados = [os.path.basename(a) for a in generados]
        else:
            notas_info = []
        ruta_pdf_generado = base_nombre + ".pdf"
        eventos_pdf_extraidos = []
        if os.path.exists(ruta_pdf_generado):
            try:
                eventos_pdf_extraidos = _extraer_notas_de_pdf(ruta_pdf_generado).get("eventos", [])
            except Exception:
                eventos_pdf_extraidos = []

        if interprete.usa_multicanal and interprete.partitura:
            eventos_sincronizados = _construir_eventos_multicanal(interprete, eventos_pdf_extraidos)
        else:
            eventos_sincronizados = eventos_pdf_extraidos
            if not eventos_sincronizados and interprete.partitura:
                eventos_sincronizados = _construir_eventos_sincronizados(
                    [n["nombre"] for n in notas_info],
                    [n["nombre"] for n in notas_secundarias_info],
                    interprete.tempo,
                )

        canales_resumen = []
        for ch_idx in sorted(interprete.canales):
            c_obj = interprete.canales[ch_idx]
            if c_obj["eventos"]:
                inst_n = int(c_obj["instrumento"])
                canales_resumen.append({
                    "canal": ch_idx,
                    "clave": c_obj["clave"],
                    "instrumento": inst_n,
                    "instrumento_nombre": INSTRUMENTOS_GM[inst_n] if 0 <= inst_n < len(INSTRUMENTOS_GM) else "acoustic grand",
                    "notas": len(c_obj["eventos"]),
                    "tiempo": c_obj["tiempo"],
                })
        midi_info = {
            "formato": 1 if interprete.usa_multicanal else 0,
            "pistas": (1 + len(canales_resumen)) if interprete.usa_multicanal else 1,
            "ticks_por_negra": 480,
        }

        # Incrustar bloque /BazilioScoreJSON con pdf_rect dentro del PDF generado (Estándar v2.3)
        if os.path.exists(ruta_pdf_generado) and eventos_sincronizados:
            incrustar_metadatos_bazilio_pdf(
                ruta_pdf_generado,
                {
                    "version": "2.3",
                    "origen": "metadatos_bazilio_v23",
                    "titulo": titulo_obra,
                    "compas": "4/4",
                    "tempos": [{"compas": 1, "bpm": interprete.tempo}],
                    "tempo": interprete.tempo,
                    "instrumento": interprete.instrumento_nombre,
                    "multicanal": bool(interprete.usa_multicanal),
                    "canales_resumen": canales_resumen,
                    "midi_info": midi_info,
                    "notas_sol": [n["nombre"] for n in notas_info],
                    "notas_fa": [n["nombre"] for n in notas_secundarias_info],
                    "eventos": eventos_sincronizados,
                },
            )

        ruta_midi_rel = (
            f"/programas/{base_rel}.midi"
            if f"{base_rel}.midi" in archivos_generados
            else f"/programas/{base_rel}.mid"
        )

        return jsonify({
            'exito': True,
            'version': '2.3',
            'compas': '4/4',
            'tempos': [{'compas': 1, 'bpm': interprete.tempo}],
            'archivos': archivos_generados,
            'pdf': f"/programas/{base_rel}.pdf" if f"{base_rel}.pdf" in archivos_generados else None,
            'mp3': f"/programas/{base_rel}.mp3" if f"{base_rel}.mp3" in archivos_generados else None,
            'midi': ruta_midi_rel,
            'mid': f"/programas/{base_rel}.mid" if f"{base_rel}.mid" in archivos_generados else None,
            'ly': f"/programas/{base_rel}.ly" if f"{base_rel}.ly" in archivos_generados else None,
            'tempo': interprete.tempo,
            'instrumento': interprete.instrumento,
            'instrumento_nombre': interprete.instrumento_nombre,
            'multicanal': bool(interprete.usa_multicanal),
            'canales_resumen': canales_resumen,
            'midi_info': midi_info,
            'notas': notas_info,
            'notas_secundarias': notas_secundarias_info,
            'eventos': eventos_sincronizados,
            'doble_pentagrama': True,
            'consola': consola,
            'codigo_procesado': codigo_procesado,
            'lilypond_texto': ly_texto,
        })
    except ErrorBazilio as e:
        return jsonify({'exito': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'exito': False, 'error': f"Error interno al compilar: {e}"}), 500


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
