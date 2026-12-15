"""Pruebas automáticas para la Actividad 3: Una página web para componer (Flask API, rollo, teclado y descargas).

Se pueden ejecutar con:
    python -m pytest pruebas/test_actividad3.py -q
o con:
    python -m unittest pruebas/test_actividad3.py -v
"""

import base64
import os
import struct
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from app import app


class TestActividad3PaginaWeb(unittest.TestCase):
    def setUp(self):
        self.cliente = app.test_client()

    # --- 1. Rutas básicas: GET / y GET /salud ---

    def test_ruta_raiz_sirve_index_html(self):
        resp = self.cliente.get("/")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("canvasPianoRoll88", html)

    def test_ruta_salud_responde_ok(self):
        resp = self.cliente.get("/salud")
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertEqual(datos.get("estado"), "ok")
        self.assertIn("version", datos)

    # --- 2. API de ejemplos: GET /api/ejemplos ---

    def test_api_ejemplos_lista_programas_bzl(self):
        resp = self.cliente.get("/api/ejemplos")
        self.assertEqual(resp.status_code, 200)
        lista = resp.get_json()
        self.assertIsInstance(lista, list)
        self.assertGreaterEqual(len(lista), 2)
        nombres = [item["nombre"] for item in lista]
        self.assertIn("dos_manos", nombres)
        for item in lista:
            self.assertIn("nombre", item)
            self.assertIn("codigo", item)
            self.assertIsInstance(item["codigo"], str)
            self.assertGreater(len(item["codigo"].strip()), 0)

    # --- 3. API de ejecución: POST /api/ejecutar y errores 400 vs 200 ---

    def test_api_ejecutar_peticion_mal_formada_responde_400(self):
        # Cuerpo no JSON
        r1 = self.cliente.post("/api/ejecutar", data="no es json", content_type="text/plain")
        self.assertEqual(r1.status_code, 400)
        self.assertFalse(r1.get_json().get("ok"))

        # JSON sin campo "codigo"
        r2 = self.cliente.post("/api/ejecutar", json={"entrada": "10"})
        self.assertEqual(r2.status_code, 400)
        self.assertFalse(r2.get_json().get("ok"))

        # Campo "codigo" no string
        r3 = self.cliente.post("/api/ejecutar", json={"codigo": 12345})
        self.assertEqual(r3.status_code, 400)
        self.assertFalse(r3.get_json().get("ok"))

    def test_api_ejecutar_programa_un_canal_y_salida(self):
        resp = self.cliente.post(
            "/api/ejecutar",
            json={"codigo": 'Main |: <w> "Hola" (:) {C4 E4 G4} :|'},
        )
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["salida"], ["Hola"])
        self.assertEqual(datos["tempo"], 120)
        self.assertEqual(len(datos["canales"]), 1)

        c1 = datos["canales"][0]
        self.assertEqual(c1["canal"], 1)
        self.assertEqual(c1["clave"], "sol")
        self.assertEqual(c1["instrumento"], 0)
        self.assertEqual([e["midi"] for e in c1["eventos"]], [60, 64, 67])
        self.assertEqual([e["inicio"] for e in c1["eventos"]], [0, 1, 2])

        self.assertIn("\\version", datos["lilypond"])
        self.assertIn("c'4 e'4 g'4", datos["lilypond"])

        midi_bytes = base64.b64decode(datos["midi_b64"])
        self.assertTrue(midi_bytes.startswith(b"MThd"))

    def test_api_ejecutar_dos_manos_23_notas_midi_formato1(self):
        ruta = os.path.join(ROOT, "ejemplos", "dos_manos.bzl")
        with open(ruta, encoding="utf-8") as f:
            codigo = f.read()

        resp = self.cliente.post("/api/ejecutar", json={"codigo": codigo})
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["tempo"], 110)
        self.assertEqual(len(datos["canales"]), 2)

        c1, c2 = datos["canales"]
        self.assertEqual(c1["canal"], 1)
        self.assertEqual(c1["clave"], "sol")
        self.assertEqual(c1["instrumento"], 0)
        self.assertEqual(len(c1["eventos"]), 15)

        self.assertEqual(c2["canal"], 2)
        self.assertEqual(c2["clave"], "fa")
        self.assertEqual(c2["instrumento"], 32)
        self.assertEqual(len(c2["eventos"]), 8)

        total_notas = sum(len(c["eventos"]) for c in datos["canales"])
        self.assertEqual(total_notas, 23)
        self.assertIn("\\new PianoStaff <<", datos["lilypond"])

        midi_bytes = base64.b64decode(datos["midi_b64"])
        _, fmt, num_pistas, ticks = struct.unpack(">IHhh", midi_bytes[4:14])
        self.assertEqual(fmt, 1)
        self.assertEqual(num_pistas, 3)
        self.assertEqual(ticks, 480)

    def test_api_ejecutar_error_de_programa_responde_200_con_ok_false(self):
        casos = [
            "Main |: (:) E#4 :|",
            "Main |: canal 9 (:) C4 :|",
            "Main |: clave \"do\" :|",
            "Main |: esto no es sintaxis valida",
        ]
        for codigo in casos:
            with self.subTest(codigo=codigo):
                resp = self.cliente.post("/api/ejecutar", json={"codigo": codigo})
                self.assertEqual(resp.status_code, 200)
                datos = resp.get_json()
                self.assertFalse(datos["ok"])
                self.assertTrue(datos.get("error"))

    def test_api_ejecutar_con_entrada_estandar(self):
        resp = self.cliente.post(
            "/api/ejecutar",
            json={
                "codigo": "Main |: <?> x <w> (x * 2) :|",
                "entrada": "21\n",
            },
        )
        self.assertEqual(resp.status_code, 200)
        datos = resp.get_json()
        self.assertTrue(datos["ok"])
        self.assertEqual(datos["salida"], ["42"])
        self.assertEqual(datos["canales"], [])
        self.assertEqual(datos["lilypond"], "")
        self.assertEqual(datos["midi_b64"], "")

    def test_frontend_integra_editor_ejemplos_teclado_y_descargas(self):
        resp = self.cliente.get("/")
        html = resp.get_data(as_text=True)
        for id_esperado in (
            "selectEjemploAct3",
            "editorCodigoAct3",
            "btnEjecutarAct3",
            "salidaConsolaAct3",
            "cajaErrorAct3",
            "btnDescargarMidAct3",
            "btnDescargarLyAct3",
            "/api/ejemplos",
            "/api/ejecutar",
        ):
            self.assertIn(id_esperado, html, f"Falta elemento/ruta {id_esperado} en Fronted/index.html")


if __name__ == "__main__":
    unittest.main()
