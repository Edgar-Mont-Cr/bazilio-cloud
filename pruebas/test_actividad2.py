"""Pruebas automáticas para la Actividad 2: Varios canales, clave de Fa y silencios.

Se pueden ejecutar con:
    python -m pytest pruebas/test_actividad2.py -q
o con:
    python -m unittest discover -s pruebas -v
"""

import os
import struct
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from bazilio import (
    ErrorBazilio,
    MAX_CANALES,
    a_lilypond,
    a_midi,
    a_midi_num,
    ejecutar,
)


def _leer_vlq(datos, pos):
    valor = 0
    while True:
        b = datos[pos]
        pos += 1
        valor = (valor << 7) | (b & 0x7F)
        if not (b & 0x80):
            return valor, pos


def _parsear_midi_formato1(datos):
    """Extrae formato, número de pistas, ticks y eventos básicos por pista de un archivo MIDI."""
    assert datos[:4] == b"MThd", "Falta cabecera MThd"
    largo_hdr, formato, num_pistas, division = struct.unpack(">IHhh", datos[4:14])
    assert largo_hdr == 6
    pos = 14
    pistas = []
    for _ in range(num_pistas):
        assert datos[pos:pos + 4] == b"MTrk", "Falta cabecera MTrk"
        largo_trk = struct.unpack(">I", datos[pos + 4:pos + 8])[0]
        pos_trk = pos + 8
        fin_trk = pos_trk + largo_trk
        pistas.append(datos[pos_trk:fin_trk])
        pos = fin_trk
    return formato, num_pistas, division, pistas


class TestActividad2CanalesYClaveDeFa(unittest.TestCase):
    # --- 1. Lenguaje: canal, clave y silencio en gramática e intérprete ---

    def test_canal_por_defecto_es_1_y_clave_sol(self):
        interp = ejecutar("""
        Main |:
            (:) {C4 E4 G4}
        :|
        """)
        self.assertEqual(interp.canal_actual, 1)
        self.assertEqual(interp.canales[1]["clave"], "sol")
        self.assertEqual(interp.canales[1]["instrumento"], 0)
        self.assertEqual(len(interp.canales[1]["eventos"]), 3)
        self.assertEqual([e["inicio"] for e in interp.canales[1]["eventos"]], [0, 1, 2])
        self.assertEqual(interp.canales[1]["tiempo"], 3)

    def test_cambio_de_canal_1_a_8_con_tiempo_independiente(self):
        interp = ejecutar("""
        Main |:
            i <- 1
            while i <= 8 |:
                canal i
                (:) C4
                i <- i + 1
            :|
        :|
        """)
        for ch in range(1, MAX_CANALES + 1):
            self.assertEqual(len(interp.canales[ch]["eventos"]), 1)
            self.assertEqual(interp.canales[ch]["eventos"][0]["inicio"], 0)
            self.assertEqual(interp.canales[ch]["tiempo"], 1)

    def test_canal_fuera_de_rango_o_nota_alterada_lanza_error(self):
        casos_invalidos = [
            "canal 0",
            "canal 9",
            "canal (0 - 1)",
            "canal C#4",
        ]
        for instruccion in casos_invalidos:
            with self.subTest(instruccion=instruccion):
                with self.assertRaises(ErrorBazilio):
                    ejecutar(f"Main |:\n    {instruccion}\n:|")

    def test_clave_sol_y_fa_por_canal_y_rechazo_de_clave_invalida(self):
        interp = ejecutar("""
        Main |:
            canal 1
            clave "SOL"
            (:) E4
            canal 2
            clave "fa"
            (:) C3
        :|
        """)
        self.assertEqual(interp.canales[1]["clave"], "sol")
        self.assertEqual(interp.canales[2]["clave"], "fa")

        for invalida in ('clave "do"', 'clave "tenor"', 'clave ""'):
            with self.subTest(invalida=invalida):
                with self.assertRaises(ErrorBazilio) as ctx:
                    ejecutar(f"Main |:\n    {invalida}\n:|")
                self.assertIn("sol", str(ctx.exception).lower())
                self.assertIn("fa", str(ctx.exception).lower())

    def test_silencio_avanza_reloj_solo_del_canal_activo(self):
        interp = ejecutar("""
        Main |:
            canal 1
            silencio
            silencio
            (:) G4
            canal 2
            (:) C3
            silencio
            (:) G3
        :|
        """)
        self.assertEqual(interp.canales[1]["eventos"], [{"nota": 27, "inicio": 2, "dur": 1}])
        self.assertEqual(interp.canales[1]["tiempo"], 3)
        self.assertEqual(
            interp.canales[2]["eventos"],
            [
                {"nota": 16, "inicio": 0, "dur": 1},
                {"nota": 20, "inicio": 2, "dur": 1},
            ],
        )
        self.assertEqual(interp.canales[2]["tiempo"], 3)

    def test_instrumento_se_asigna_a_todo_el_canal(self):
        interp = ejecutar("""
        Main |:
            canal 1
            (:) E4
            instrumento "violin"
            (:) G4
            canal 2
            instrumento "bajo"
            (:) C3
        :|
        """)
        self.assertEqual(interp.canales[1]["instrumento"], 40)
        self.assertEqual(interp.canales[2]["instrumento"], 32)

    # --- 2. Partitura LilyPond: PianoStaff, StaffGroup, claves y silencios r4 ---

    def test_lilypond_dos_canales_usa_pianostaff_y_dos_claves(self):
        interp = ejecutar("""
        Main |:
            tempo 100
            canal 1
            clave "sol"
            (:) {C4 E4 G4}
            canal 2
            clave "fa"
            (:) {C3 G2 C3}
        :|
        """)
        ly = a_lilypond(interp)
        self.assertIn("\\new PianoStaff <<", ly)
        self.assertNotIn("\\new StaffGroup", ly)
        self.assertIn('\\new Staff = "canal1"', ly)
        self.assertIn('\\new Staff = "canal2"', ly)
        self.assertIn("\\clef treble", ly)
        self.assertIn("\\clef bass", ly)
        self.assertIn("\\midi { \\tempo 4 = 100 }", ly)

    def test_lilypond_uno_y_tres_canales_usan_staffgroup(self):
        interp_uno = ejecutar("Main |:\n    canal 1\n    (:) {C4 D4 E4}\n:|")
        ly_uno = a_lilypond(interp_uno)
        self.assertIn("\\new StaffGroup <<", ly_uno)
        self.assertNotIn("\\new PianoStaff", ly_uno)

        interp_tres = ejecutar("""
        Main |:
            canal 1 (:) C5
            canal 2 (:) E4
            canal 3 clave "fa" (:) C3
        :|
        """)
        ly_tres = a_lilypond(interp_tres)
        self.assertIn("\\new StaffGroup <<", ly_tres)
        self.assertNotIn("\\new PianoStaff", ly_tres)
        self.assertIn('\\new Staff = "canal3"', ly_tres)

    def test_lilypond_silencios_iniciales_e_intermedios_escriben_r4(self):
        interp = ejecutar("""
        Main |:
            canal 1
            silencio
            silencio
            (:) C4
            silencio
            (:) E4
        :|
        """)
        ly = a_lilypond(interp)
        self.assertIn("r4 r4 c'4 r4 e'4", ly)

    # --- 3. MIDI Formato 1: una pista por canal con su canal MIDI e instrumento ---

    def test_midi_formato_1_pistas_por_canal_y_tiempos_con_silencio(self):
        interp = ejecutar("""
        Main |:
            tempo 120
            canal 1
            instrumento "violin"
            (:) E4
            silencio
            (:) G4
            canal 2
            clave "fa"
            instrumento "bajo"
            silencio
            (:) C3
        :|
        """)
        datos = a_midi(interp)
        formato, num_pistas, division, pistas = _parsear_midi_formato1(datos)
        self.assertEqual(formato, 1)
        self.assertEqual(num_pistas, 3)  # tempo + canal 1 + canal 2
        self.assertEqual(division, 480)

        # Pista 0: meta-evento de tempo (120 BPM = 500000 us = 0x07A120)
        self.assertIn(b"\xFF\x51\x03\x07\xA1\x20", pistas[0])

        # Pista 1 (canal 1 -> canal MIDI 0): violín (40) y notas E4 (64), G4 (67)
        self.assertIn(bytes([0xC0, 40]), pistas[1])
        self.assertIn(bytes([0x90, a_midi_num(interp.canales[1]["eventos"][0]["nota"]), 96]), pistas[1])
        self.assertIn(bytes([0x90, a_midi_num(interp.canales[1]["eventos"][1]["nota"]), 96]), pistas[1])

        # Pista 2 (canal 2 -> canal MIDI 1): bajo acústico (32) y silencio inicial de 480 ticks (VLQ 0x83 0x60)
        self.assertIn(bytes([0xC1, 32]), pistas[2])
        self.assertIn(b"\x83\x60" + bytes([0x91, 48, 96]), pistas[2])

    # --- 4. Programas de ejemplo de la Actividad 2 ---

    def test_ejemplo_dos_manos_resultados_referencia(self):
        ruta = os.path.join(ROOT, "ejemplos", "dos_manos.bzl")
        self.assertTrue(os.path.exists(ruta), "Debe existir ejemplos/dos_manos.bzl")
        with open(ruta, encoding="utf-8") as f:
            interp = ejecutar(f.read())

        self.assertEqual(interp.tempo, 110)
        self.assertEqual(interp.canales[1]["clave"], "sol")
        self.assertEqual(interp.canales[1]["instrumento"], 0)
        self.assertEqual(len(interp.canales[1]["eventos"]), 15)

        self.assertEqual(interp.canales[2]["clave"], "fa")
        self.assertEqual(interp.canales[2]["instrumento"], 32)
        self.assertEqual(len(interp.canales[2]["eventos"]), 8)

        ly = a_lilypond(interp)
        self.assertIn("\\new PianoStaff <<", ly)
        self.assertIn('e\'4 e\'4 f\'4 g\'4 g\'4 f\'4 e\'4 d\'4', ly)
        self.assertIn('c\'4 c\'4 d\'4 e\'4 e\'4 d\'4 d\'4', ly)
        self.assertIn("c4 r4 g4 r4 c4 r4 g4 r4", ly)
        self.assertIn("g,4 r4 d4 r4 c4 r4 g4", ly)
        self.assertIn("\\midi { \\tempo 4 = 110 }", ly)

        datos_mid = a_midi(interp)
        formato, num_pistas, _, pistas = _parsear_midi_formato1(datos_mid)
        self.assertEqual(formato, 1)
        self.assertEqual(num_pistas, 3)
        self.assertIn(bytes([0xC0, 0]), pistas[1])
        self.assertIn(bytes([0xC1, 32]), pistas[2])

    def test_ejemplo_violin_y_piano(self):
        ruta = os.path.join(ROOT, "ejemplos", "violin_y_piano.bzl")
        self.assertTrue(os.path.exists(ruta), "Debe existir ejemplos/violin_y_piano.bzl")
        with open(ruta, encoding="utf-8") as f:
            interp = ejecutar(f.read())
        self.assertEqual(interp.canales[1]["instrumento"], 40)
        self.assertEqual(interp.canales[2]["instrumento"], 0)
        self.assertEqual(interp.canales[2]["clave"], "fa")

    # --- 5. Composición propia a dos manos (>= 16 tiempos por mano) y catálogo Virus ---

    def test_composicion_propia_dos_manos_actividad2(self):
        base = os.path.join(ROOT, "programas", "preludio_dos_manos_actividad2")
        self.assertTrue(os.path.exists(base + ".bzl"), "Debe existir preludio_dos_manos_actividad2.bzl")
        self.assertTrue(os.path.exists(base + ".ly"), "Debe existir preludio_dos_manos_actividad2.ly")
        self.assertTrue(os.path.exists(base + ".mid"), "Debe existir preludio_dos_manos_actividad2.mid")
        self.assertTrue(os.path.exists(base + ".pdf"), "Debe existir preludio_dos_manos_actividad2.pdf")

        with open(base + ".bzl", encoding="utf-8") as f:
            interp = ejecutar(f.read())

        self.assertEqual(interp.canales[1]["clave"], "sol")
        self.assertEqual(interp.canales[2]["clave"], "fa")
        self.assertGreaterEqual(interp.canales[1]["tiempo"], 16)
        self.assertGreaterEqual(interp.canales[2]["tiempo"], 16)
        self.assertGreaterEqual(len(interp.canales[1]["eventos"]), 16)
        self.assertGreaterEqual(len(interp.canales[2]["eventos"]), 16)

    def test_catalogo_web_solo_muestra_beethoven_virus(self):
        from app import app

        cliente = app.test_client()
        resp = cliente.get("/api/pdfs-disponibles")
        self.assertEqual(resp.status_code, 200)
        pdfs = resp.get_json().get("pdfs", [])
        self.assertEqual(len(pdfs), 1)
        self.assertEqual(pdfs[0]["archivo"], "Beethoven_Virus__Piano_1792872176284.pdf")

        resp_ej = cliente.get("/api/ejemplos")
        self.assertEqual(resp_ej.status_code, 200)
        ejemplos = resp_ej.get_json()
        self.assertIsInstance(ejemplos, list)
        self.assertTrue(any(e.get("nombre") == "dos_manos" for e in ejemplos))

    def test_api_web_ejemplos_actividad2_y_compilacion_multicanal(self):
        import glob
        from app import app

        cliente = app.test_client()
        r_list = cliente.get("/api/ejemplos-actividad2")
        self.assertEqual(r_list.status_code, 200)
        ejemplos_a2 = r_list.get_json().get("ejemplos", [])
        ids = [e["id"] for e in ejemplos_a2]
        self.assertIn("duo_re_menor", ids)
        self.assertIn("dos_manos", ids)
        self.assertIn("violin_y_piano", ids)
        self.assertIn("preludio_dos_manos", ids)

        duo = next(e for e in ejemplos_a2 if e["id"] == "duo_re_menor")
        try:
            r_comp = cliente.post(
                "/api/compilar-generar",
                json={
                    "codigo": duo["codigo"],
                    "titulo": duo["titulo"],
                    "nombre": "prueba_a2_duo_web_tmp.bzl",
                },
            )
            self.assertEqual(r_comp.status_code, 200)
            datos = r_comp.get_json()
            self.assertTrue(datos["exito"])
            self.assertTrue(datos["multicanal"])
            self.assertEqual(datos["tempo"], 108)
            self.assertEqual(datos["midi_info"], {"formato": 1, "pistas": 3, "ticks_por_negra": 480})

            resumen = datos["canales_resumen"]
            self.assertEqual(len(resumen), 2)
            self.assertEqual(resumen[0]["canal"], 1)
            self.assertEqual(resumen[0]["clave"], "sol")
            self.assertEqual(resumen[0]["instrumento"], 40)
            self.assertEqual(resumen[0]["notas"], 15)
            self.assertEqual(resumen[1]["canal"], 2)
            self.assertEqual(resumen[1]["clave"], "fa")
            self.assertEqual(resumen[1]["instrumento"], 42)
            self.assertEqual(resumen[1]["notas"], 8)

            evs = datos["eventos"]
            evs_c1 = [e for e in evs if e.get("canal_num") == 1]
            evs_c2 = [e for e in evs if e.get("canal_num") == 2]
            self.assertEqual(len(evs_c1), 15)
            self.assertEqual(len(evs_c2), 8)
            self.assertTrue(all(e["instrumento"] == 40 for e in evs_c1))
            self.assertTrue(all(e["instrumento"] == 42 for e in evs_c2))
            self.assertEqual([e["beat_inicio"] for e in evs_c2], [0, 2, 4, 6, 8, 10, 12, 14])
            self.assertNotIn(8, [e["beat_inicio"] for e in evs_c1])
            self.assertIn("\\new PianoStaff <<", datos["lilypond_texto"])
        finally:
            for f_tmp in glob.glob(os.path.join(ROOT, "programas", "prueba_a2_duo_web_tmp.*")):
                try:
                    os.remove(f_tmp)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()
