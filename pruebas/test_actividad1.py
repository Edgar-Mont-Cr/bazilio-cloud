"""Pruebas automáticas para la Actividad 1: El piano completo (teclas negras, instrumento y tempo).

Se pueden ejecutar con:
    python -m pytest pruebas
o con:
    python -m unittest discover -s pruebas -v
"""

import os
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bazilio import (
    ErrorBazilio,
    Interprete,
    a_midi_num,
    construir_midi,
    generar_salida,
    nota_a_lilypond,
    parsear_texto,
    resolver_instrumento,
    tecla_valida,
    texto_lilypond,
    valor_nota,
)


def ejecutar_programa(codigo):
    arbol = parsear_texto(codigo)
    salidas = []
    interp = Interprete(salida=salidas.append)
    interp.cargar(arbol)
    interp.ejecutar("Main")
    return interp, salidas


class TestActividad1PianoCompleto(unittest.TestCase):
    # --- 1. Gramática y notas con sostenido (#) y bemol (b) ---

    def test_teclas_negras_midi_referencia(self):
        interp, _ = ejecutar_programa("""
        Main |:
            (:) {C#4 Db4 F#4 Bb3 A#0}
        :|
        """)
        midi_nums = [a_midi_num(n) for n in interp.partitura]
        self.assertEqual(midi_nums, [61, 61, 66, 58, 22])

    def test_teclas_blancas_extremos_midi(self):
        interp, _ = ejecutar_programa("""
        Main |:
            (:) {A0 C4 C8}
        :|
        """)
        midi_nums = [a_midi_num(n) for n in interp.partitura]
        self.assertEqual(midi_nums, [21, 60, 108])

    def test_enarmonicos_son_la_misma_tecla(self):
        pares = [
            ("C#4", "Db4"),
            ("D#4", "Eb4"),
            ("F#4", "Gb4"),
            ("G#4", "Ab4"),
            ("A#4", "Bb4"),
            ("A#0", "Bb0"),
            ("A#7", "Bb7"),
            ("Bb", "A#4"),
            ("C#", "Db"),
        ]
        for sostenido, bemol in pares:
            self.assertEqual(valor_nota(sostenido), valor_nota(bemol))
            self.assertEqual(a_midi_num(valor_nota(sostenido)), a_midi_num(valor_nota(bemol)))

    def test_total_88_teclas_piano(self):
        blancas = [k for k in range(-5, 60) if tecla_valida(k)]
        negras = [k + 0.5 for k in range(-5, 60) if tecla_valida(k + 0.5)]
        self.assertEqual(len(blancas), 52)
        self.assertEqual(len(negras), 36)
        self.assertEqual(len(blancas) + len(negras), 88)

    def test_bb_es_nota_y_no_procedimiento(self):
        interp, _ = ejecutar_programa("""
        Main |:
            (:) Bb
        :|
        """)
        self.assertEqual(interp.partitura, [28.5])
        self.assertEqual(a_midi_num(interp.partitura[0]), 70)

    def test_teclas_inexistentes_rechazadas(self):
        inexistentes = ["E#4", "B#4", "Cb4", "Fb4", "C#8", "Ab0", "E#", "B#", "Cb", "Fb", "Db8", "Cb1", "C0", "D8"]
        for nota in inexistentes:
            with self.subTest(nota=nota):
                with self.assertRaises(ErrorBazilio) as ctx:
                    ejecutar_programa(f"Main |:\n    (:) {nota}\n:|")
                self.assertIn("no existe", str(ctx.exception).lower())

    def test_no_operar_con_nota_alterada(self):
        with self.assertRaises(ErrorBazilio) as ctx:
            ejecutar_programa("""
            Main |:
                x <- C#4 + 1
            :|
            """)
        self.assertIn("nota alterada", str(ctx.exception).lower())

    def test_operar_con_nota_blanca_sigue_funcionando(self):
        interp, salidas = ejecutar_programa("""
        Main |:
            x <- C4 + 1
            <w> x
            (:) x
        :|
        """)
        self.assertEqual(salidas, ["24"])
        self.assertEqual(a_midi_num(interp.partitura[0]), 62)  # D4

    def test_comparar_igualdad_notas_alteradas(self):
        _, salidas = ejecutar_programa("""
        Main |:
            <w> (C#4 = Db4)
            <w> (C#4 /= D#4)
        :|
        """)
        self.assertEqual(salidas, ["1", "1"])

    # --- 2. Instrumento y tempo ---

    def test_valores_por_defecto_instrumento_y_tempo(self):
        interp, _ = ejecutar_programa("""
        Main |:
            (:) C4
        :|
        """)
        self.assertEqual(interp.tempo, 120)
        self.assertEqual(interp.instrumento, 0)
        self.assertEqual(interp.instrumento_nombre, "acoustic grand")

    def test_tempo_valido_y_limites(self):
        for bpm in (20, 96, 120, 300):
            interp, _ = ejecutar_programa(f"Main |:\n    tempo {bpm}\n    (:) C4\n:|")
            self.assertEqual(interp.tempo, bpm)

    def test_tempo_fuera_de_rango(self):
        for bpm in (0, 10, 19, 301, 500):
            with self.subTest(bpm=bpm):
                with self.assertRaises(ErrorBazilio) as ctx:
                    ejecutar_programa(f"Main |:\n    tempo {bpm}\n:|")
                self.assertIn("20", str(ctx.exception))
                self.assertIn("300", str(ctx.exception))

    def test_instrumento_por_nombre_y_numero(self):
        interp1, _ = ejecutar_programa('Main |:\n    instrumento "violin"\n    (:) C#4\n:|')
        self.assertEqual(interp1.instrumento, 40)
        self.assertEqual(interp1.instrumento_nombre, "violin")

        interp2, _ = ejecutar_programa('Main |:\n    instrumento "flauta"\n    (:) F#4\n:|')
        self.assertEqual(interp2.instrumento, 73)
        self.assertEqual(interp2.instrumento_nombre, "flute")

        interp3, _ = ejecutar_programa('Main |:\n    instrumento 56\n    (:) Bb4\n:|')
        self.assertEqual(interp3.instrumento, 56)
        self.assertEqual(interp3.instrumento_nombre, "trumpet")

    def test_instrumento_desconocido_y_fuera_de_rango(self):
        with self.assertRaises(ErrorBazilio) as ctx:
            ejecutar_programa('Main |:\n    instrumento "kazoo"\n:|')
        self.assertIn("desconocido", str(ctx.exception).lower())

        with self.assertRaises(ErrorBazilio):
            ejecutar_programa("Main |:\n    instrumento 128\n:|")

        with self.assertRaises(ErrorBazilio):
            ejecutar_programa("Main |:\n    instrumento (0 - 1)\n:|")

    # --- 3. MIDI y partitura LilyPond ---

    def test_lilypond_con_teclas_negras_tempo_e_instrumento(self):
        interp, _ = ejecutar_programa("""
        Main |:
            instrumento "violin"
            tempo 96
            (:) {C#4 Db4 F#4 Bb3 A#0}
        :|
        """)
        ly = texto_lilypond(
            interp.partitura,
            tempo=interp.tempo,
            instrumento=interp.instrumento,
            eventos=interp.eventos,
        )
        self.assertIn('midiInstrument = #"violin"', ly)
        self.assertIn("\\tempo 4 = 96", ly)
        self.assertIn("cis'4", ly)
        self.assertIn("fis'4", ly)
        self.assertIn("ais4", ly)
        self.assertIn("ais,,,4", ly)

    def test_archivo_midi_contiene_notas_instrumento_y_tempo(self):
        interp, _ = ejecutar_programa("""
        Main |:
            instrumento "violin"
            tempo 90
            (:) {C#4 F#4 Bb3}
        :|
        """)
        datos = construir_midi(
            interp.partitura,
            tempo=interp.tempo,
            instrumento=interp.instrumento,
            eventos=interp.eventos,
        )
        self.assertTrue(datos.startswith(b"MThd"))
        # Program Change canal 0 -> violín (40 = 0x28)
        self.assertIn(bytes([0xC0, 40]), datos)
        # Note On para C#4 (61), F#4 (66), Bb3 (58)
        self.assertIn(bytes([0x90, 61, 96]), datos)
        self.assertIn(bytes([0x90, 66, 96]), datos)
        self.assertIn(bytes([0x90, 58, 96]), datos)

    def test_generar_salida_crea_ly_y_mid(self):
        interp, _ = ejecutar_programa("""
        Main |:
            instrumento "cello"
            tempo 100
            (:) {C#4 E4 G#4 C#5}
        :|
        """)
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.join(tmp, "prueba")
            archivos = generar_salida(
                interp.partitura,
                base,
                solo_ly=False,
                tempo=interp.tempo,
                instrumento=interp.instrumento,
                eventos=interp.eventos,
            )
            self.assertTrue(os.path.exists(base + ".ly"))
            self.assertTrue(os.path.exists(base + ".mid"))
            self.assertIn(base + ".ly", archivos)
            self.assertIn(base + ".mid", archivos)

    def test_composicion_propia_valida(self):
        ruta = os.path.join(ROOT, "programas", "nocturno_actividad1.bzl")
        self.assertTrue(os.path.exists(ruta), "Debe existir la composición propia nocturno_actividad1.bzl")
        with open(ruta, encoding="utf-8") as f:
            codigo = f.read()
        self.assertIn("###", codigo)
        interp, _ = ejecutar_programa(codigo)
        self.assertNotEqual(interp.instrumento, 0, "La composición debe usar un instrumento distinto del piano")
        self.assertNotEqual(interp.tempo, 120, "La composición debe usar un tempo propio")
        self.assertTrue(any(not float(n).is_integer() for n in interp.partitura),
                        "La composición debe incluir teclas negras")

    # --- 4. Control de calidad v2.2: Coordenadas pdf_rect, Modo Oscuro y Autonomía Offline ---

    def test_v22_coordenadas_pdf_rect_normalizadas(self):
        from app import app
        cliente = app.test_client()
        resp = cliente.post("/api/leer-pdf", json={"archivo": "nocturno_actividad1.pdf"})
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["exito"])
        eventos = datos.get("eventos", [])
        self.assertGreaterEqual(len(eventos), 30)

        con_rect = [e for e in eventos if e.get("pdf_rect")]
        self.assertEqual(len(con_rect), len(eventos), "Cada nota debe contar con su caja pdf_rect")
        for ev in con_rect:
            r = ev["pdf_rect"]
            self.assertGreaterEqual(r["pagina"], 1)
            self.assertTrue(0.0 <= r["x"] <= 1.0)
            self.assertTrue(0.0 <= r["y"] <= 1.0)
            self.assertTrue(0.0 < r["w"] <= 1.0)
            self.assertTrue(0.0 < r["h"] <= 1.0)
            self.assertIn(ev["voz"], ("sol", "fa"))

    def test_v22_arranque_local_offline_y_selector_oscuro(self):
        import glob
        import re as _re
        from app import app

        # Verificar cero URLs http/https externas en Fronted/
        for patron in ("Fronted/*.html", "Fronted/*.js", "Fronted/*.css", "Fronted/vendor/pdfjs/*.js"):
            for archivo in glob.glob(os.path.join(ROOT, patron)):
                with open(archivo, encoding="utf-8") as f:
                    contenido = f.read()
                urls_ext = _re.findall(r"https?://[^\s\"'>]+", contenido)
                self.assertEqual(urls_ext, [], f"URL externa detectada en {archivo}: {urls_ext}")

        # Verificar reglas de contraste en modo oscuro para #selectInstrumento y doble capa PDF
        with open(os.path.join(ROOT, "Fronted", "estilos.css"), encoding="utf-8") as f:
            css = f.read()
        for regla in ("color-scheme: dark", "--select-bg", "--select-option-hover", "#selectInstrumento"):
            self.assertIn(regla, css)

        with open(os.path.join(ROOT, "Fronted", "index.html"), encoding="utf-8") as f:
            html_idx = f.read()
        self.assertIn('id="pdfCanvasRender"', html_idx)
        self.assertIn('id="pdfCursorOverlay"', html_idx)

        with open(os.path.join(ROOT, "Fronted", "almacenamiento.js"), encoding="utf-8") as f:
            alm_js = f.read()
        self.assertIn("BazilioPianoDB_v22", alm_js)

        # Verificar HTTP 200 en todas las rutas estáticas y motor PDF local
        cliente = app.test_client()
        for ruta in (
            "/", "/estilos.css", "/pianoroll88.js", "/bazilio-ui.js",
            "/almacenamiento.js", "/vendor/pdfjs/pdf.min.js", "/vendor/pdfjs/pdf.worker.min.js",
            "/vendor/tailwind/tailwindcss.js", "/vendor/fontawesome/css/all.min.css",
        ):
            with cliente.get(ruta) as r:
                self.assertEqual(r.status_code, 200, f"Fallo en ruta local {ruta}")

        # Verificar renderizado local de página PDF para #pdfCanvasRender
        with cliente.get("/api/pdf-meta?url=/programas/nocturno_actividad1.pdf") as r_meta:
            self.assertEqual(r_meta.status_code, 200)
            token = r_meta.get_json()["token"]
        with cliente.get(f"/api/pdf-pagina?token={token}&pagina=1&dpi=120") as r_png:
            self.assertEqual(r_png.status_code, 200)
            self.assertTrue(r_png.data.startswith(b"\x89PNG"))

    def test_v22_todos_128_instrumentos_audibles_y_creacion_por_notas(self):
        from app import app, obtener_programa_sf2_audible, PROGRAMS_PRESENTES_SF2

        # Verificar que los 128 instrumentos GM (0..127) mapean a un parche real presente en freepats SF2
        for inst_gm in range(128):
            parche_sf2 = obtener_programa_sf2_audible(inst_gm)
            self.assertIn(
                parche_sf2,
                PROGRAMS_PRESENTES_SF2,
                f"Instrumento GM {inst_gm} mapeó a {parche_sf2}, que no está en PROGRAMS_PRESENTES_SF2",
            )

        # Verificar creación directa por notas tipo "C4 B5 F#4 == C3 G3" sin escribir código Bazilio
        cliente = app.test_client()
        for inst_prueba in (0, 12, 24, 32, 40, 41, 42, 46, 52, 56, 65, 71, 73, 79):
            with cliente.get(f"/api/banco-sf2/{inst_prueba}") as r_sf2:
                self.assertEqual(r_sf2.status_code, 200, f"Fallo en /api/banco-sf2/{inst_prueba}")
                self.assertGreater(len(r_sf2.data), 20000, f"Banco SF2 vacío para inst={inst_prueba}")

        import glob
        try:
            resp = cliente.post(
                "/api/compilar-generar",
                json={
                    "notas": "C4 B5 F#4 A4 == C3 G3 D3 A2",
                    "instrumento": "violin",
                    "tempo": 108,
                    "nombre": "prueba_notas_directas_tmp.bzl",
                },
            )
            self.assertEqual(resp.status_code, 200)
            datos = resp.get_json()
            self.assertTrue(datos["exito"])
            self.assertEqual(datos["instrumento"], 40)
            self.assertGreaterEqual(len(datos["eventos"]), 8)
            self.assertTrue(all(e.get("pdf_rect") for e in datos["eventos"]))
        finally:
            for f_tmp in glob.glob(os.path.join(ROOT, "programas", "prueba_notas_directas_tmp.*")):
                try:
                    os.remove(f_tmp)
                except OSError:
                    pass

    # --- 5. Control de calidad v2.3: Lectura Universal Beethoven Virus, Doble Mano y PianoStaff ---

    def test_v23_lectura_beethoven_virus_7_paginas_polifonia_doble_mano(self):
        from app import app

        cliente = app.test_client()
        resp = cliente.post(
            "/api/leer-pdf",
            json={"archivo": "Beethoven_Virus__Piano_1792872176284.pdf"},
        )
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["exito"], f"Error leyendo Beethoven Virus: {datos}")
        self.assertEqual(datos.get("version"), "2.3")
        self.assertEqual(datos.get("compas"), "4/4")
        self.assertTrue(datos.get("doble_pentagrama"))

        # Verificar cambios de tempo detectados (160 -> 60 -> 160)
        bpms = [t["bpm"] for t in datos.get("tempos", [])]
        self.assertIn(160, bpms)
        self.assertIn(60, bpms)

        eventos = datos.get("eventos", [])
        self.assertGreater(len(eventos), 1000, "Debe extraer los eventos polifónicos de las 7 páginas")

        paginas_cubiertas = set()
        manos_detectadas = set()
        tiene_acorde_md = False
        tiene_octava_mi = False

        for ev in eventos:
            manos_detectadas.add(ev.get("mano"))
            self.assertIn(ev.get("mano"), ("derecha", "izquierda"))
            self.assertIn(ev.get("clave"), ("sol", "fa"))
            notas_ev = ev.get("notas", [])
            self.assertGreaterEqual(len(notas_ev), 1)
            if ev.get("mano") == "derecha" and len(notas_ev) >= 3:
                tiene_acorde_md = True
            if ev.get("mano") == "izquierda" and len(notas_ev) >= 2:
                tiene_octava_mi = True
            for n_it in notas_ev:
                r = n_it.get("pdf_rect")
                self.assertIsNotNone(r)
                paginas_cubiertas.add(r["pagina"])
                self.assertTrue(0.0 <= r["x"] <= 1.0)
                self.assertTrue(0.0 <= r["y"] <= 1.0)
                self.assertTrue(0.0 < r["w"] <= 1.0)
                self.assertTrue(0.0 < r["h"] <= 1.0)

        self.assertEqual(paginas_cubiertas, {1, 2, 3, 4, 5, 6, 7}, "Debe cubrir las 7 páginas de Beethoven Virus")
        self.assertEqual(manos_detectadas, {"derecha", "izquierda"})
        self.assertTrue(tiene_acorde_md, "Debe detectar acordes de >=3 notas en Mano Derecha")
        self.assertTrue(tiene_octava_mi, "Debe detectar octavas simultáneas en Mano Izquierda")

    def test_v23_estandar_pianostaff_acordes_y_metadatos_embebidos(self):
        import glob
        from app import app
        from bazilio import extraer_metadatos_bazilio_pdf

        with open(os.path.join(ROOT, "Fronted", "almacenamiento.js"), encoding="utf-8") as f:
            alm_js = f.read()
        self.assertIn("BazilioPianoDB_v23", alm_js)

        cliente = app.test_client()
        try:
            resp = cliente.post(
                "/api/compilar-generar",
                json={
                    "notas": "(E4 A4 C5) B4 (D4 G#4 B4) A4 == (A1 A2) E2 (G#1 G#2) E2",
                    "titulo": "Estudio Polifónico v2.3",
                    "instrumento": "piano",
                    "tempo": 160,
                    "nombre": "prueba_v23_acordes_tmp.bzl",
                },
            )
            self.assertEqual(resp.status_code, 200)
            datos = resp.get_json()
            self.assertTrue(datos["exito"])
            self.assertEqual(datos.get("version"), "2.3")

            ly_txt = datos.get("lilypond_texto", "")
            self.assertIn("\\new PianoStaff", ly_txt)
            self.assertIn('\\new Staff = "md"', ly_txt)
            self.assertIn('\\new Staff = "mi"', ly_txt)
            self.assertIn("<e' a' c''>4", ly_txt)
            self.assertIn("<a,, a,>4", ly_txt)
            self.assertIn('\\bar "|."', ly_txt)

            # Verificar metadatos /BazilioScoreJSON incrustados en el PDF generado y re-lectura Nivel 1
            ruta_pdf = os.path.join(ROOT, "programas", "prueba_v23_acordes_tmp.pdf")
            self.assertTrue(os.path.exists(ruta_pdf))
            meta = extraer_metadatos_bazilio_pdf(ruta_pdf)
            self.assertIsNotNone(meta, "El PDF generado debe incluir /BazilioScoreJSON")
            self.assertEqual(meta.get("version"), "2.3")

            resp_re = cliente.post("/api/leer-pdf", json={"archivo": "prueba_v23_acordes_tmp.pdf"})
            self.assertEqual(resp_re.status_code, 200)
            datos_re = resp_re.get_json()
            self.assertTrue(datos_re["exito"])
            self.assertEqual(datos_re.get("origen"), "metadatos_bazilio_v23")
            acordes_re = [e for e in datos_re["eventos"] if len(e.get("notas", [])) >= 2]
            self.assertGreaterEqual(len(acordes_re), 4)
        finally:
            for f_tmp in glob.glob(os.path.join(ROOT, "programas", "prueba_v23_acordes_tmp.*")):
                try:
                    os.remove(f_tmp)
                except OSError:
                    pass

    def test_v24_virus_ritmo_exacto_afinacion_y_bancos_acusticos_reales(self):
        from app import app

        cliente = app.test_client()
        resp = cliente.post(
            "/api/leer-pdf",
            json={"archivo": "Beethoven_Virus__Piano_1792872176284.pdf"},
        )
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["exito"])
        evs = datos["eventos"]

        # 1. Verificar los 3 cambios de tempo reales de Beethoven Virus: 160 -> 60 -> 160
        bpms = [t["bpm"] for t in datos.get("tempos", [])]
        self.assertEqual(bpms, [160, 60, 160])

        # 2. Verificar ritmo 4/4 exacto (sin deformaciones por semicorcheas) en Compás 10 y Compás 33
        c10_mi = [round(e["beat_inicio"] % 4, 2) for e in evs if e["compas"] == 10 and e["mano"] == "izquierda"]
        c10_md = [round(e["beat_inicio"] % 4, 2) for e in evs if e["compas"] == 10 and e["mano"] == "derecha"]
        self.assertEqual(c10_mi, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5])
        self.assertEqual(c10_md, [0.0, 2.5, 2.75, 3.0, 3.25, 3.5, 3.75])

        c33_md = [round(e["beat_inicio"] % 4, 2) for e in evs if e["compas"] == 33 and e["mano"] == "derecha"]
        self.assertEqual(c33_md, [0.0, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5])

        # 3. Verificar propagación de alteraciones accidentales (G# sostenido durante todo el compás 9 y 43) y octavación 8va/8vb
        c1_mi = [n["nombre"] for e in evs if e["compas"] == 1 and e["mano"] == "izquierda" for n in e["notas"]]
        self.assertIn("A1", c1_mi)
        self.assertIn("A2", c1_mi)
        self.assertNotIn("A3", c1_mi)

        c9_mi = [e["notas"][0]["nombre"] for e in evs if e["compas"] == 9 and e["mano"] == "izquierda"]
        self.assertEqual(c9_mi, ["A1", "A2", "A1", "A2", "G#1", "G#2", "G#1", "G#2"])

        c43_md = [e["notas"][0]["nombre"] for e in evs if e["compas"] == 43 and e["mano"] == "derecha"]
        self.assertEqual(c43_md, ["G#4", "A4", "G#4", "A4", "G#4", "A4", "G#4", "A4"])

        c85_md_octs = [int(e["notas"][0]["nombre"][-1]) for e in evs if e["compas"] == 85 and e["mano"] == "derecha"]
        self.assertTrue(all(o >= 5 for o in c85_md_octs), f"Compás 85 debe mantener 8va activa: {c85_md_octs}")

        c140_mi = [n["nombre"] for e in evs if e["compas"] == 140 and e["mano"] == "izquierda" for n in e["notas"]]
        self.assertIn("C1", c140_mi)
        self.assertIn("C2", c140_mi)

        # 4. Verificar que instrumentos acústicos distintos (Violín 40, Cello 42, Trompeta 56, Flauta 73, Marimba 12, Piano 0)
        #    poseen bancos HQ de 45 anclas distintos y reales (y NO redirigidos a sintetizadores repetidos)
        hashes_bancos = {}
        import hashlib
        for inst_id in (0, 6, 12, 21, 24, 32, 40, 42, 48, 52, 56, 60, 68, 73):
            with cliente.get(f"/api/banco-sf2/{inst_id}") as r_b:
                self.assertEqual(r_b.status_code, 200)
                self.assertEqual(r_b.headers.get("X-Slot-Sec"), "2.4")
                self.assertEqual(len(r_b.headers.get("X-Anclas-Midi", "").split(",")), 45)
                self.assertGreater(len(r_b.data), 80000)
                hashes_bancos[inst_id] = hashlib.sha1(r_b.data).hexdigest()

        self.assertEqual(
            len(set(hashes_bancos.values())),
            len(hashes_bancos),
            "Cada instrumento acústico principal debe tener su propio banco sonoro auténtico e independiente",
        )


if __name__ == "__main__":
    unittest.main()
