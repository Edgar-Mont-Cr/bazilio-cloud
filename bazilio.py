import os
import re
import shutil
import struct
import subprocess
import sys
import threading
import unicodedata

from antlr4 import CommonTokenStream, FileStream, InputStream
from antlr4.error.ErrorListener import ErrorListener

from BazilioLexer import BazilioLexer
from BazilioParser import BazilioParser
from BazilioVisitor import BazilioVisitor


class ErrorBazilio(Exception):
    """Error de sintaxis o de ejecución de un programa Bazilio."""


class _ListenerErrores(ErrorListener):
    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e):
        raise ErrorBazilio(
            f"Error de sintaxis en la línea {line}, columna {column}: {msg}")


def parsear(flujo):
    lexer = BazilioLexer(flujo)
    lexer.removeErrorListeners()
    lexer.addErrorListener(_ListenerErrores())
    parser = BazilioParser(CommonTokenStream(lexer))
    parser.removeErrorListeners()
    parser.addErrorListener(_ListenerErrores())
    return parser.programa()


def parsear_texto(codigo):
    return parsear(InputStream(codigo))


def _div_c(a, b):
    """División entera con truncamiento hacia cero, como en C."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


# ---------- Piano completo de 88 teclas (52 blancas + 36 negras) ----------
NOTA_MIN, NOTA_MAX = 0, 51
_POSICION = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}
_MIDI_BLANCA = (0, 2, 4, 5, 7, 9, 11)
_SOLFEO_BLANCA = {"C": "Do", "D": "Re", "E": "Mi", "F": "Fa", "G": "Sol", "A": "La", "B": "Si"}
_ENARMONICO_BEMOL = {"C": "D", "D": "E", "F": "G", "G": "A", "A": "B"}

TEMPO_MIN, TEMPO_MAX, TEMPO_DEFECTO = 20, 300, 120
INSTRUMENTO_MIN, INSTRUMENTO_MAX, INSTRUMENTO_DEFECTO = 0, 127, 0
MAX_CANALES = 8
MAX_PASOS = 100_000
MAX_NOTAS = 5_000
MAX_PROFUNDIDAD = 200

# Los 128 instrumentos General MIDI (nombres exactos reconocidos por LilyPond)
INSTRUMENTOS_GM = (
    # 0-7 Piano
    "acoustic grand", "bright acoustic", "electric grand", "honky-tonk",
    "electric piano 1", "electric piano 2", "harpsichord", "clav",
    # 8-15 Percusión cromática
    "celesta", "glockenspiel", "music box", "vibraphone",
    "marimba", "xylophone", "tubular bells", "dulcimer",
    # 16-23 Órgano
    "drawbar organ", "percussive organ", "rock organ", "church organ",
    "reed organ", "accordion", "harmonica", "concertina",
    # 24-31 Guitarra
    "acoustic guitar (nylon)", "acoustic guitar (steel)", "electric guitar (jazz)",
    "electric guitar (clean)", "electric guitar (muted)", "overdriven guitar",
    "distorted guitar", "guitar harmonics",
    # 32-39 Bajo
    "acoustic bass", "electric bass (finger)", "electric bass (pick)", "fretless bass",
    "slap bass 1", "slap bass 2", "synth bass 1", "synth bass 2",
    # 40-47 Cuerdas
    "violin", "viola", "cello", "contrabass",
    "tremolo strings", "pizzicato strings", "orchestral harp", "timpani",
    # 48-55 Ensamble
    "string ensemble 1", "string ensemble 2", "synthstrings 1", "synthstrings 2",
    "choir aahs", "voice oohs", "synth voice", "orchestra hit",
    # 56-63 Metales
    "trumpet", "trombone", "tuba", "muted trumpet",
    "french horn", "brass section", "synthbrass 1", "synthbrass 2",
    # 64-71 Lengüeta
    "soprano sax", "alto sax", "tenor sax", "baritone sax",
    "oboe", "english horn", "bassoon", "clarinet",
    # 72-79 Viento madera
    "piccolo", "flute", "recorder", "pan flute",
    "blown bottle", "shakuhachi", "whistle", "ocarina",
    # 80-87 Sintetizador lead
    "lead 1 (square)", "lead 2 (sawtooth)", "lead 3 (calliope)", "lead 4 (chiff)",
    "lead 5 (charang)", "lead 6 (voice)", "lead 7 (fifths)", "lead 8 (bass+lead)",
    # 88-95 Sintetizador pad
    "pad 1 (new age)", "pad 2 (warm)", "pad 3 (polysynth)", "pad 4 (choir)",
    "pad 5 (bowed)", "pad 6 (metallic)", "pad 7 (halo)", "pad 8 (sweep)",
    # 96-103 Efectos
    "fx 1 (rain)", "fx 2 (soundtrack)", "fx 3 (crystal)", "fx 4 (atmosphere)",
    "fx 5 (brightness)", "fx 6 (goblins)", "fx 7 (echoes)", "fx 8 (sci-fi)",
    # 104-111 Étnicos
    "sitar", "banjo", "shamisen", "koto",
    "kalimba", "bagpipe", "fiddle", "shanai",
    # 112-119 Percusión
    "tinkle bell", "agogo", "steel drums", "woodblock",
    "taiko drum", "melodic tom", "synth drum", "reverse cymbal",
    # 120-127 Efectos de sonido
    "guitar fret noise", "breath noise", "seashore", "bird tweet",
    "telephone ring", "helicopter", "applause", "gunshot",
)


def _normalizar_nombre(texto):
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto.strip().lower())
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", sin_acentos)


NOMBRE_LILYPOND = {i: nombre for i, nombre in enumerate(INSTRUMENTOS_GM)}
ALIAS_INSTRUMENTOS = {nombre: i for i, nombre in enumerate(INSTRUMENTOS_GM)}
ALIAS_INSTRUMENTOS.update({
    "piano": 0,
    "piano acustico": 0,
    "grand piano": 0,
    "piano brillante": 1,
    "piano electrico": 4,
    "electric piano": 4,
    "clavecin": 6,
    "clavicordio": 6,
    "clave": 7,
    "caja musical": 10,
    "caja de musica": 10,
    "vibrafono": 11,
    "xilofono": 13,
    "campanas": 14,
    "campanas tubulares": 14,
    "organo": 19,
    "organ": 19,
    "organo de iglesia": 19,
    "organo rock": 18,
    "acordeon": 21,
    "armonica": 22,
    "guitarra": 24,
    "guitar": 24,
    "guitarra clasica": 24,
    "guitarra acustica": 24,
    "guitarra de nylon": 24,
    "guitarra de acero": 25,
    "guitarra electrica": 27,
    "electric guitar": 27,
    "guitarra rock": 29,
    "guitarra distorsionada": 30,
    "bajo": 32,
    "bass": 32,
    "bajo acustico": 32,
    "bajo electrico": 33,
    "electric bass": 33,
    "violin": 40,
    "viola": 41,
    "chelo": 42,
    "violonchelo": 42,
    "contrabajo": 43,
    "pizzicato": 45,
    "arpa": 46,
    "harp": 46,
    "timbal": 47,
    "timbales": 47,
    "cuerdas": 48,
    "strings": 48,
    "ensamble de cuerdas": 48,
    "coro": 52,
    "choir": 52,
    "voces": 52,
    "trompeta": 56,
    "trombon": 57,
    "corno frances": 60,
    "trompa": 60,
    "metales": 61,
    "brass": 61,
    "sax": 65,
    "saxo": 65,
    "saxofon": 65,
    "saxofon soprano": 64,
    "saxofon alto": 65,
    "saxofon tenor": 66,
    "saxofon baritono": 67,
    "corno ingles": 69,
    "fagot": 70,
    "clarinete": 71,
    "flautin": 72,
    "flauta": 73,
    "flauta dulce": 74,
    "flauta de pan": 75,
    "silbido": 78,
    "sintetizador": 80,
    "synth": 80,
    "pad": 88,
    "gaita": 109,
    "tambores de acero": 114,
    "taiko": 116,
})


def resolver_instrumento(valor):
    """Acepta nombre (str) o número General MIDI (0..127). Devuelve (numero, nombre_lilypond)."""
    if isinstance(valor, str):
        clave = _normalizar_nombre(valor)
        if clave not in ALIAS_INSTRUMENTOS:
            raise ErrorBazilio(f"Instrumento desconocido: «{valor}».")
        num = ALIAS_INSTRUMENTOS[clave]
        return num, INSTRUMENTOS_GM[num]
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErrorBazilio("El instrumento debe ser un nombre o un número entero entre 0 y 127.")
    if not INSTRUMENTO_MIN <= valor <= INSTRUMENTO_MAX:
        raise ErrorBazilio(
            f"El número de instrumento ({valor}) debe estar entre {INSTRUMENTO_MIN} y {INSTRUMENTO_MAX}.")
    return valor, INSTRUMENTOS_GM[valor]


def letra_blanca(k):
    """Devuelve la letra (A..G) de la tecla blanca k (0..51)."""
    if k < 2:
        return ("A", "B")[k]
    return "CDEFGAB"[(k - 2) % 7]


def tecla_valida(valor):
    """Indica si valor representa una de las 88 teclas reales del piano (52 blancas + 36 negras)."""
    if isinstance(valor, (bool, list)):
        return False
    if float(valor).is_integer():
        return NOTA_MIN <= valor <= NOTA_MAX
    if abs((valor % 1) - 0.5) > 1e-9:
        return False
    k = int(valor - 0.5)                     # la blanca de abajo
    if k == 0:
        return True                          # A#0 / Bb0
    return 2 <= k <= NOTA_MAX - 1 and letra_blanca(k) in "CDFGA"


def valor_nota(texto):
    """'C4' -> 23, 'C#4'/'Db4' -> 23.5, 'C' -> 23, 'A0' -> 0, 'A#0' -> 0.5, 'C8' -> 51."""
    m = re.fullmatch(r"([A-G])([#b]?)([0-8]?)", texto)
    if not m:
        raise ErrorBazilio(f"La nota {texto} no existe en el piano.")
    letra, alteracion, oct_str = m.groups()
    octava = int(oct_str) if oct_str else 4
    if octava == 0:
        if letra not in "AB":
            raise ErrorBazilio(
                f"La nota {texto} no existe en el piano "
                "(la octava 0 solo tiene A0, A#0/Bb0 y B0).")
        base = 0 if letra == "A" else 1
    else:
        base = 2 + 7 * (octava - 1) + _POSICION[letra]

    if alteracion == "#":
        valor = base + 0.5
    elif alteracion == "b":
        valor = base - 0.5
    else:
        valor = base

    if not tecla_valida(valor):
        raise ErrorBazilio(f"La nota {texto} no existe en el piano.")
    return valor


def a_midi_num(valor):
    """Convierte un valor de tecla Bazilio (0..51, o k+0.5 para negras) a número MIDI (21..108)."""
    if not tecla_valida(valor):
        raise ErrorBazilio(f"El valor {valor} no corresponde a una tecla válida del piano.")
    es_negra = not float(valor).is_integer()
    k = int(valor - 0.5) if es_negra else int(valor)
    if k == 0:
        midi_blanca = 21                     # A0
    elif k == 1:
        midi_blanca = 23                     # B0
    else:
        octava = 1 + (k - 2) // 7
        pos = (k - 2) % 7
        midi_blanca = 12 * (octava + 1) + _MIDI_BLANCA[pos]
    return midi_blanca + (1 if es_negra else 0)


def nota_a_lilypond(valor):
    """Valor de tecla (0..51 o k+0.5) -> LilyPond absoluto, duración de negra (p. ej. c'4, cis'4)."""
    if not tecla_valida(valor):
        raise ErrorBazilio(
            f"Se intentó tocar el valor {valor}, que no corresponde a una tecla válida del piano.")
    es_negra = not float(valor).is_integer()
    k = int(valor - 0.5) if es_negra else int(valor)
    if k < 2:
        letra, octava = ("a", "b")[k], 0
    else:
        rel = k - 2
        octava, letra = 1 + rel // 7, "cdefgab"[rel % 7]
    alter = "is" if es_negra else ""
    marcas = "'" * (octava - 3) if octava > 3 else "," * (3 - octava)
    return f"{letra}{alter}{marcas}4"


a_lilypond_nota = nota_a_lilypond


def info_nota(valor):
    """Devuelve metadatos completos (anglosajón, enarmónico, solfeo, LilyPond, MIDI) de una tecla."""
    if not tecla_valida(valor):
        raise ErrorBazilio(f"El valor {valor} no corresponde a una tecla válida del piano.")
    es_negra = not float(valor).is_integer()
    k = int(valor - 0.5) if es_negra else int(valor)
    if k < 2:
        letra, octava = ("A", "B")[k], 0
    else:
        rel = k - 2
        octava, letra = 1 + rel // 7, "CDEFGAB"[rel % 7]
    solfeo_base = _SOLFEO_BLANCA[letra]
    if es_negra:
        letra_bemol = _ENARMONICO_BEMOL[letra]
        solfeo_bemol = _SOLFEO_BLANCA[letra_bemol]
        nombre = f"{letra}#{octava}"
        enarmonico = f"{letra_bemol}b{octava}"
        solfeo = f"{solfeo_base}#{octava}"
        solfeo_bemol_txt = f"{solfeo_bemol}b{octava}"
    else:
        nombre = f"{letra}{octava}"
        enarmonico = None
        solfeo = f"{solfeo_base}{octava}"
        solfeo_bemol_txt = None
    return {
        "valor": valor,
        "es_negra": es_negra,
        "nombre": nombre,
        "enarmonico": enarmonico,
        "solfeo": solfeo,
        "solfeo_bemol": solfeo_bemol_txt,
        "lilypond": nota_a_lilypond(valor),
        "midi": a_midi_num(valor),
        "octava": octava,
    }


class Interprete(BazilioVisitor):
    def __init__(self, entrada=None, salida=None):
        self.procedimientos = {}      # nombre -> (parámetros, bloque)
        self.marcos = []              # pila de variables: un diccionario por llamada
        self.partitura = []           # lista plana de valores de teclas tocadas
        self.eventos = []             # secuencia de eventos: tempo, instrumento, nota
        self.tempo = TEMPO_DEFECTO
        self.instrumento = INSTRUMENTO_DEFECTO
        self.instrumento_nombre = INSTRUMENTOS_GM[INSTRUMENTO_DEFECTO]
        self.canal_actual = 1
        self.canales = {
            n: {
                "clave": "sol",
                "instrumento": INSTRUMENTO_DEFECTO,
                "tiempo": 0,
                "eventos": [],
            }
            for n in range(1, MAX_CANALES + 1)
        }
        self.usa_multicanal = False
        self._pasos = 0
        self._total_notas = 0
        self._entrada = entrada if entrada is not None else sys.stdin
        self._tokens_entrada = []
        self._salida = salida if salida is not None else print

    def _canal(self):
        return self.canales[self.canal_actual]

    def cargar(self, arbol):
        for proc in arbol.procedimiento():
            nombre = proc.PROC_ID().getText()
            params = [v.getText() for v in proc.VAR()]
            if nombre in self.procedimientos:
                raise ErrorBazilio(
                    f"El procedimiento {nombre} está definido más de una vez.")
            if len(set(params)) != len(params):
                raise ErrorBazilio(f"El procedimiento {nombre} repite nombres "
                                   "de parámetros formales.")
            self.procedimientos[nombre] = (params, proc.bloque())

    @property
    def _vars(self):
        return self.marcos[-1]

    def ejecutar(self, inicio="Main"):
        self._llamar(inicio, [])

    def _llamar(self, nombre, valores):
        if nombre not in self.procedimientos:
            raise ErrorBazilio(
                f"Se llamó al procedimiento {nombre}, que no está definido.")
        params, bloque = self.procedimientos[nombre]
        if len(params) != len(valores):
            raise ErrorBazilio(f"{nombre} espera {len(params)} parámetro(s) "
                               f"y recibió {len(valores)}.")
        if len(self.marcos) >= MAX_PROFUNDIDAD:
            raise ErrorBazilio(
                f"Demasiadas llamadas recursivas (límite máximo: {MAX_PROFUNDIDAD}).")
        self.marcos.append(dict(zip(params, valores)))
        try:
            self.visit(bloque)
        finally:
            self.marcos.pop()

    def visitInvocacion(self, ctx):
        valores = [self.visit(e) for e in ctx.expr()]
        self._llamar(ctx.PROC_ID().getText(), valores)

    # --- Instrucciones ---
    def _contar_paso(self):
        self._pasos += 1
        if self._pasos > MAX_PASOS:
            raise ErrorBazilio(
                f"Límite de ejecución excedido ({MAX_PASOS} pasos; posible ciclo infinito).")

    def visitBloque(self, ctx):
        for instruccion in ctx.instruccion():
            self._contar_paso()
            self.visit(instruccion)

    def visitAsignacion(self, ctx):
        valor = self.visit(ctx.expr())
        if isinstance(valor, list):
            valor = list(valor)           # asignar una lista copia sus valores
        self._vars[ctx.VAR().getText()] = valor

    def visitLectura(self, ctx):
        self._vars[ctx.VAR().getText()] = self._leer_entero()

    def visitEscritura(self, ctx):
        partes = []
        for hijo in list(ctx.getChildren())[1:]:               # se omite <w>
            if hasattr(hijo, "symbol"):                        # es un TEXTO
                partes.append(hijo.getText()[1:-1])
            else:
                partes.append(self._formatear(self.visit(hijo)))
        self._salida(" ".join(partes))

    def visitInstrumento(self, ctx):
        if ctx.TEXTO() is not None:
            nombre = ctx.TEXTO().getText()[1:-1]
            num, nombre_gm = resolver_instrumento(nombre)
        else:
            valor = self._entero(self.visit(ctx.expr()))
            num, nombre_gm = resolver_instrumento(valor)
        self._canal()["instrumento"] = num
        self.instrumento = num
        self.instrumento_nombre = nombre_gm
        self.eventos.append(("instrumento", num, nombre_gm))

    def visitTempo(self, ctx):
        valor = self._entero(self.visit(ctx.expr()))
        if not TEMPO_MIN <= valor <= TEMPO_MAX:
            raise ErrorBazilio(
                f"El tempo ({valor}) debe estar entre {TEMPO_MIN} y {TEMPO_MAX}.")
        self.tempo = valor
        self.eventos.append(("tempo", valor))

    def visitCanal(self, ctx):
        n = self._entero(self.visit(ctx.expr()))
        if isinstance(n, (float, bool)) or not 1 <= n <= MAX_CANALES:
            raise ErrorBazilio(f"El canal debe estar entre 1 y {MAX_CANALES}.")
        self.canal_actual = n
        self.usa_multicanal = True

    def visitClave(self, ctx):
        clave = ctx.TEXTO().getText()[1:-1].strip().lower()
        if clave not in ("sol", "fa"):
            raise ErrorBazilio('La clave debe ser "sol" o "fa".')
        self._canal()["clave"] = clave
        self.usa_multicanal = True

    def visitSilencio(self, ctx):
        self._canal()["tiempo"] += 1
        self.usa_multicanal = True

    # --- Expresiones ---
    def visitEntero(self, ctx):
        return int(ctx.getText())

    def visitVariable(self, ctx):
        return self._vars.get(ctx.getText(), 0)                # variable sin valor = 0

    def visitParentesis(self, ctx):
        return self.visit(ctx.expr())

    def visitMulDiv(self, ctx):
        a, b = self._operandos(ctx)
        op = ctx.op.text
        if op == "*":
            return a * b
        if b == 0:
            raise ErrorBazilio("División por cero.")
        q = _div_c(a, b)
        return q if op == "/" else a - b * q

    def visitSumaResta(self, ctx):
        a, b = self._operandos(ctx)
        return a + b if ctx.op.text == "+" else a - b

    def visitRelacional(self, ctx):
        a, b = self._operandos(ctx)
        return int({"<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[ctx.op.text])

    def visitIgualdad(self, ctx):
        a, b = self.visit(ctx.expr(0)), self.visit(ctx.expr(1))
        return int((a == b) if ctx.op.text == "=" else (a != b))

    # --- Auxiliares ---
    @staticmethod
    def _entero(valor):
        if isinstance(valor, list):
            raise ErrorBazilio("Se esperaba un entero y se encontró una lista.")
        if isinstance(valor, float):
            raise ErrorBazilio("No se puede operar con una nota alterada.")
        return valor

    def _operandos(self, ctx):
        izquierda = self._entero(self.visit(ctx.expr(0)))
        derecha = self._entero(self.visit(ctx.expr(1)))
        return izquierda, derecha

    @staticmethod
    def _formatear(valor):
        if isinstance(valor, list):
            return "[" + " ".join(str(x) for x in valor) + "]"
        return str(valor)

    def _leer_entero(self):
        while not self._tokens_entrada:
            linea = self._entrada.readline()
            if linea == "":
                raise ErrorBazilio(
                    "Se esperaba un entero en la entrada, pero ya no hay más datos.")
            self._tokens_entrada = linea.split()
        token = self._tokens_entrada.pop(0)
        try:
            return int(token)
        except ValueError:
            raise ErrorBazilio(
                f"Se esperaba un entero en la entrada y se leyó «{token}».")

    def visitCondicional(self, ctx):
        bloques = ctx.bloque()
        if self._verdadero(self.visit(ctx.expr())):
            self.visit(bloques[0])
        elif len(bloques) > 1:                                  # el else es optativo
            self.visit(bloques[1])

    def visitIteracion(self, ctx):
        while self._verdadero(self.visit(ctx.expr())):
            self._contar_paso()
            self.visit(ctx.bloque())

    @staticmethod
    def _verdadero(valor):
        if isinstance(valor, list):
            raise ErrorBazilio("Una condición debe ser un entero "
                               "(0 es falso, otro valor es verdadero).")
        return valor != 0

    def visitNota(self, ctx):
        return valor_nota(ctx.getText())

    def visitLista(self, ctx):
        elementos = [self.visit(e) for e in ctx.expr()]
        if any(isinstance(e, list) for e in elementos):
            raise ErrorBazilio("Las listas solo pueden contener enteros o notas.")
        return elementos

    def visitLongitud(self, ctx):
        valor = self.visit(ctx.expr())
        if not isinstance(valor, list):
            raise ErrorBazilio("El operador # solo se puede aplicar a una lista.")
        return len(valor)

    def visitIndice(self, ctx):
        base = self.visit(ctx.expr(0))
        if not isinstance(base, list):
            raise ErrorBazilio("Solo se puede consultar un índice en una lista.")
        i = self._entero(self.visit(ctx.expr(1)))
        self._comprobar_indice(ctx.expr(0).getText(), base, i)
        return base[i - 1]                # los índices empiezan en 1

    def visitAgregado(self, ctx):
        nombre = ctx.VAR().getText()
        lista = self._vars.get(nombre, 0)
        if not isinstance(lista, list):
            raise ErrorBazilio(f"{nombre} no es una lista: "
                               "no se puede usar << con ella.")
        valor = self.visit(ctx.expr())
        if isinstance(valor, list):
            raise ErrorBazilio("Las listas solo pueden contener enteros o notas.")
        lista.append(valor)

    def visitCorte(self, ctx):
        nombre = ctx.VAR().getText()
        lista = self._vars.get(nombre, 0)
        if not isinstance(lista, list):
            raise ErrorBazilio(f"{nombre} no es una lista: "
                               "no se puede usar 8< con ella.")
        i = self._entero(self.visit(ctx.expr()))
        self._comprobar_indice(nombre, lista, i)
        del lista[i - 1]

    @staticmethod
    def _comprobar_indice(nombre, lista, i):
        n = len(lista)
        if not 1 <= i <= n:
            raise ErrorBazilio(
                f"Índice {i} inexistente en {nombre} (la lista tiene {n} "
                f"elemento(s); los índices van de 1 a {n}).")

    def visitReproduccion(self, ctx):
        valor = self.visit(ctx.expr())
        canal = self._canal()
        for nota in (valor if isinstance(valor, list) else [valor]):
            self._total_notas += 1
            if self._total_notas > MAX_NOTAS:
                raise ErrorBazilio(
                    f"Límite máximo de notas excedido ({MAX_NOTAS} notas por ejecución).")
            nota_a_lilypond(nota)         # valida que sea una tecla válida del piano
            canal["eventos"].append({
                "nota": nota,
                "inicio": canal["tiempo"],
                "dur": 1,
            })
            canal["tiempo"] += 1
            self.partitura.append(nota)
            self.eventos.append(("nota", nota))


def ejecutar(codigo, entrada=None, salida=None, inicio="Main"):
    """Parsea y ejecuta código Bazilio desde una cadena y devuelve la instancia de Interprete."""
    arbol = parsear_texto(codigo)
    interp = Interprete(entrada=entrada, salida=salida)
    interp.cargar(arbol)
    interp.ejecutar(inicio)
    return interp


def version_lilypond():
    try:
        salida = subprocess.run(["lilypond", "--version"],
                                capture_output=True, text=True).stdout
        return re.search(r"(\d+\.\d+\.\d+)", salida).group(1)
    except (OSError, AttributeError):
        return "2.20.0"


def _vlq(n):
    """Codifica un entero no negativo en Variable Length Quantity (MIDI)."""
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def _normalizar_paso_musical(item):
    """Convierte un elemento de partitura (nota simple, tupla/lista de acorde o None) en lista de valores de nota."""
    if item is None or item == "r":
        return []
    if isinstance(item, (list, tuple)):
        out = []
        for sub in item:
            if sub is not None and sub != "r":
                out.append(sub)
        return out
    return [item]


def _item_a_lilypond(item):
    """Formatea una nota individual, silencio o acorde simultáneo (<e' a' c''>4) en sintaxis LilyPond."""
    notas = _normalizar_paso_musical(item)
    if not notas:
        return "r4"
    if len(notas) == 1:
        return nota_a_lilypond(notas[0])
    alturas = [re.sub(r"\d+$", "", nota_a_lilypond(v)) for v in notas]
    return "<" + " ".join(alturas) + ">4"


def construir_midi(partitura, tempo=TEMPO_DEFECTO, instrumento=INSTRUMENTO_DEFECTO,
                   eventos=None, partitura_secundaria=None):
    """Genera los bytes de un archivo MIDI estándar con soporte de acordes polifónicos y segunda mano (==)."""
    ticks_por_negra = 480
    pista = bytearray()

    def agregar_tempo(bpm):
        us_por_negra = int(round(60_000_000 / bpm))
        pista.extend(_vlq(0))
        pista.extend(b"\xFF\x51\x03")
        pista.extend(us_por_negra.to_bytes(3, "big"))

    def agregar_instrumento(prog, canal=0):
        pista.extend(_vlq(0))
        pista.extend(bytes([0xC0 | (canal & 0x0F), prog & 0x7F]))

    def agregar_paso_canal0(item):
        notas = _normalizar_paso_musical(item)
        if not notas:
            return
        for v in notas:
            midi = a_midi_num(v)
            pista.extend(_vlq(0))
            pista.extend(bytes([0x90, midi, 96]))
        for idx_n, v in enumerate(notas):
            midi = a_midi_num(v)
            pista.extend(_vlq(ticks_por_negra if idx_n == 0 else 0))
            pista.extend(bytes([0x80, midi, 0]))

    if isinstance(instrumento, str):
        inst_num, _ = resolver_instrumento(instrumento)
    else:
        inst_num, _ = resolver_instrumento(int(instrumento))

    if partitura_secundaria:
        agregar_tempo(tempo)
        agregar_instrumento(inst_num, 0)
        agregar_instrumento(inst_num, 1)
        total_pasos = max(len(partitura), len(partitura_secundaria))
        for i in range(total_pasos):
            n1 = _normalizar_paso_musical(partitura[i]) if i < len(partitura) else []
            n2 = _normalizar_paso_musical(partitura_secundaria[i]) if i < len(partitura_secundaria) else []
            # Note On simultáneos (MD en canal 0, MI en canal 1)
            for v1 in n1:
                pista.extend(_vlq(0))
                pista.extend(bytes([0x90, a_midi_num(v1), 96]))
            for v2 in n2:
                pista.extend(_vlq(0))
                pista.extend(bytes([0x91, a_midi_num(v2), 88]))
            # Note Off al cumplirse un pulso de negra
            primero = True
            for v1 in n1:
                pista.extend(_vlq(ticks_por_negra if primero else 0))
                pista.extend(bytes([0x80, a_midi_num(v1), 0]))
                primero = False
            for v2 in n2:
                pista.extend(_vlq(ticks_por_negra if primero else 0))
                pista.extend(bytes([0x81, a_midi_num(v2), 0]))
                primero = False
    elif eventos:
        # Estado inicial antes de la primera nota si no se definió antes
        tiene_tempo_inicial = False
        tiene_inst_inicial = False
        for ev in eventos:
            if ev[0] == "nota":
                break
            if ev[0] == "tempo":
                tiene_tempo_inicial = True
            elif ev[0] == "instrumento":
                tiene_inst_inicial = True
        if not tiene_tempo_inicial:
            agregar_tempo(TEMPO_DEFECTO)
        if not tiene_inst_inicial:
            agregar_instrumento(INSTRUMENTO_DEFECTO)
        for ev in eventos:
            if ev[0] == "tempo":
                agregar_tempo(ev[1])
            elif ev[0] == "instrumento":
                agregar_instrumento(ev[1])
            elif ev[0] == "nota":
                agregar_paso_canal0(ev[1])
    else:
        agregar_tempo(tempo)
        agregar_instrumento(inst_num)
        for nota in partitura:
            agregar_paso_canal0(nota)

    # Fin de pista
    pista.extend(_vlq(0))
    pista.extend(b"\xFF\x2F\x00")

    cabecera = b"MThd" + struct.pack(">IHhh", 6, 0, 1, ticks_por_negra)
    bloque_pista = b"MTrk" + struct.pack(">I", len(pista)) + bytes(pista)
    return cabecera + bloque_pista


def escribir_midi(partitura, ruta_mid, tempo=TEMPO_DEFECTO, instrumento=INSTRUMENTO_DEFECTO,
                  eventos=None, partitura_secundaria=None):
    datos = construir_midi(
        partitura,
        tempo=tempo,
        instrumento=instrumento,
        eventos=eventos,
        partitura_secundaria=partitura_secundaria,
    )
    with open(ruta_mid, "wb") as f:
        f.write(datos)
    return ruta_mid


def texto_lilypond(partitura, tempo=TEMPO_DEFECTO, instrumento=INSTRUMENTO_DEFECTO,
                   eventos=None, partitura_secundaria=None, titulo="Partitura de Piano Bazilio"):
    """Genera código LilyPond bajo el estándar formal PianoStaff v2.3 (doble pentagrama permanente md/mi)."""
    if isinstance(instrumento, str):
        _, inst_nombre = resolver_instrumento(instrumento)
    else:
        _, inst_nombre = resolver_instrumento(int(instrumento))

    titulo_seguro = str(titulo or "Partitura de Piano Bazilio").replace('"', "'")

    if partitura_secundaria:
        notas_sol = [_item_a_lilypond(v) for v in partitura]
        notas_fa = [_item_a_lilypond(v) for v in partitura_secundaria]
        # Alinear longitud de ambos pentagramas con silencios r4 si una mano tiene menos pulsos
        max_len = max(len(notas_sol), len(notas_fa), 1)
        while len(notas_sol) < max_len:
            notas_sol.append("r4")
        while len(notas_fa) < max_len:
            notas_fa.append("r4")

        renglones_sol = [" ".join(notas_sol[i:i + 8]) for i in range(0, len(notas_sol), 8)]
        renglones_fa = [" ".join(notas_fa[i:i + 8]) for i in range(0, len(notas_fa), 8)]
        cuerpo_sol = "\n".join("        " + r for r in renglones_sol)
        cuerpo_fa = "\n".join("        " + r for r in renglones_fa)
        tempo_cabecera = tempo
        inst_cabecera = inst_nombre
    elif eventos:
        tempo_inicial = TEMPO_DEFECTO
        inst_inicial = INSTRUMENTOS_GM[INSTRUMENTO_DEFECTO]
        cuerpo_items = []
        conteo_pulsos_md = 0
        primera_nota = False
        for ev in eventos:
            if not primera_nota:
                if ev[0] == "tempo":
                    tempo_inicial = ev[1]
                    continue
                if ev[0] == "instrumento":
                    inst_inicial = ev[2]
                    continue
                if ev[0] == "nota":
                    primera_nota = True
                    cuerpo_items.append(_item_a_lilypond(ev[1]))
                    conteo_pulsos_md += 1
            else:
                if ev[0] == "tempo":
                    cuerpo_items.append(f"\\tempo 4 = {ev[1]}")
                elif ev[0] == "instrumento":
                    cuerpo_items.append(f'\\set Staff.midiInstrument = #"{ev[2]}"')
                elif ev[0] == "nota":
                    cuerpo_items.append(_item_a_lilypond(ev[1]))
                    conteo_pulsos_md += 1
        renglones_sol = [" ".join(cuerpo_items[i:i + 8]) for i in range(0, len(cuerpo_items), 8)]
        cuerpo_sol = "\n".join("        " + r for r in renglones_sol)
        silencios_fa = ["r4"] * max(1, conteo_pulsos_md)
        renglones_fa = [" ".join(silencios_fa[i:i + 8]) for i in range(0, len(silencios_fa), 8)]
        cuerpo_fa = "\n".join("        " + r for r in renglones_fa)
        tempo_cabecera = tempo_inicial
        inst_cabecera = inst_inicial
    else:
        notas_sol = [_item_a_lilypond(v) for v in partitura]
        renglones_sol = [" ".join(notas_sol[i:i + 8]) for i in range(0, len(notas_sol), 8)]
        cuerpo_sol = "\n".join("        " + r for r in renglones_sol)
        silencios_fa = ["r4"] * max(1, len(notas_sol))
        renglones_fa = [" ".join(silencios_fa[i:i + 8]) for i in range(0, len(silencios_fa), 8)]
        cuerpo_fa = "\n".join("        " + r for r in renglones_fa)
        tempo_cabecera = tempo
        inst_cabecera = inst_nombre

    return (
        f'\\version "{version_lilypond()}"\n'
        f'\\header {{ title = "{titulo_seguro}" composer = "Bazilio Piano Studio" tagline = ##f }}\n'
        "\\score {\n"
        "  \\new PianoStaff <<\n"
        "    \\new Staff = \"md\" \\with {\n"
        f'      midiInstrument = #"{inst_cabecera}"\n'
        "    } \\absolute {\n"
        f"      \\clef treble \\key c \\major \\time 4/4 \\tempo 4 = {tempo_cabecera}\n"
        f"{cuerpo_sol} \\bar \"|.\"\n"
        "    }\n"
        "    \\new Staff = \"mi\" \\with {\n"
        f'      midiInstrument = #"{inst_cabecera}"\n'
        "    } \\absolute {\n"
        "      \\clef bass \\key c \\major \\time 4/4\n"
        f"{cuerpo_fa} \\bar \"|.\"\n"
        "    }\n"
        "  >>\n"
        "  \\layout { \\context { \\Score \\override BarNumber.break-visibility = #end-of-line-invisible } }\n"
        "  \\midi { }\n"
        "}\n"
    )


def incrustar_metadatos_bazilio_pdf(ruta_pdf, payload_dict):
    """Incrusta o actualiza el bloque comprimido /BazilioScoreJSON dentro del archivo PDF generado."""
    import base64
    import json
    import zlib

    if not ruta_pdf or not os.path.exists(ruta_pdf):
        return False
    try:
        raw_json = json.dumps(payload_dict, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        b64 = base64.b64encode(zlib.compress(raw_json, level=9)).decode("ascii")
        bloque = f"\n% /BazilioScoreJSON ({b64})\n".encode("ascii")

        with open(ruta_pdf, "rb") as f:
            contenido = f.read()

        # Eliminar bloque previo si ya existía para evitar duplicados
        contenido = re.sub(rb"\n?%\s*/BazilioScoreJSON\s*\([A-Za-z0-9+/=]+\)\n?", b"", contenido)
        if contenido.endswith(b"%%EOF\n"):
            contenido = contenido[:-6] + bloque + b"%%EOF\n"
        elif contenido.endswith(b"%%EOF"):
            contenido = contenido[:-5] + bloque + b"%%EOF\n"
        else:
            contenido = contenido + bloque + b"%%EOF\n"

        with open(ruta_pdf, "wb") as f:
            f.write(contenido)
        return True
    except Exception:
        return False


def extraer_metadatos_bazilio_pdf(ruta_pdf):
    """Extrae y descomprime el bloque /BazilioScoreJSON de un PDF generado por Bazilio v2.3 (< 10 ms)."""
    import base64
    import json
    import zlib

    if not ruta_pdf or not os.path.exists(ruta_pdf):
        return None
    try:
        with open(ruta_pdf, "rb") as f:
            contenido = f.read()
        m = re.search(rb"/BazilioScoreJSON\s*\(([A-Za-z0-9+/=]+)\)", contenido)
        if not m:
            return None
        raw_json = zlib.decompress(base64.b64decode(m.group(1)))
        datos = json.loads(raw_json.decode("utf-8"))
        if isinstance(datos, dict) and datos.get("eventos"):
            return datos
    except Exception:
        return None
    return None


def _canales_activos(canales):
    """Devuelve los números de canal (1..8) que contienen al menos una nota."""
    return [n for n in sorted(canales) if canales[n]["eventos"]]


def _voz(n, c):
    """Genera el bloque \\new Staff de LilyPond para el canal n respetando clave, silencios e instrumento."""
    notas = []
    fin = 0
    for e in sorted(c["eventos"], key=lambda ev: ev["inicio"]):
        if e["inicio"] > fin:
            notas += ["r4"] * (e["inicio"] - fin)
        notas.append(a_lilypond_nota(e["nota"]))
        fin = e["inicio"] + e["dur"]
    if not notas:
        notas = ["r4"]
    clave = "treble" if c["clave"] == "sol" else "bass"
    lineas = [
        f'    \\new Staff = "canal{n}" {{',
        f"      \\clef {clave}",
    ]
    if c["instrumento"] in NOMBRE_LILYPOND:
        lineas.append(f'      \\set Staff.midiInstrument = #"{NOMBRE_LILYPOND[c["instrumento"]]}"')
    lineas.append("      \\absolute {")
    for i in range(0, len(notas), 8):
        lineas.append("        " + " ".join(notas[i:i + 8]))
    lineas.append("      }")
    lineas.append("    }")
    return "\n".join(lineas)


def a_lilypond(interp, tempo=None):
    """Genera código LilyPond multicanal (Actividad 2): PianoStaff si hay 2 canales activos, StaffGroup en otro caso."""
    if isinstance(interp, dict):
        canales = interp
        bpm = TEMPO_DEFECTO if tempo is None else tempo
    else:
        canales = interp.canales
        bpm = interp.tempo if tempo is None else tempo

    activos = _canales_activos(canales) or [1]
    contenedor = "PianoStaff" if len(activos) == 2 else "StaffGroup"
    voces = "\n".join(_voz(n, canales[n]) for n in activos)
    return (
        f'\\version "{version_lilypond()}"\n'
        "\\score {\n"
        f"  \\new {contenedor} <<\n"
        f"{voces}\n"
        "  >>\n"
        "  \\layout { }\n"
        f"  \\midi {{ \\tempo 4 = {bpm} }}\n"
        "}\n"
    )


def a_midi(interp, tempo=None):
    """Genera los bytes de un archivo MIDI Formato 1 (Actividad 2): pista 0 de tempo + 1 pista por canal activo."""
    ticks_por_negra = 480
    if isinstance(interp, dict):
        canales = interp
        bpm = TEMPO_DEFECTO if tempo is None else tempo
    else:
        canales = interp.canales
        bpm = interp.tempo if tempo is None else tempo

    activos = _canales_activos(canales)
    pistas = []

    # Pista 0: tempo
    pista_tempo = bytearray()
    us_por_negra = int(round(60_000_000 / bpm))
    pista_tempo.extend(_vlq(0))
    pista_tempo.extend(b"\xFF\x51\x03")
    pista_tempo.extend(us_por_negra.to_bytes(3, "big"))
    pista_tempo.extend(_vlq(0))
    pista_tempo.extend(b"\xFF\x2F\x00")
    pistas.append(bytes(pista_tempo))

    # Una pista por cada canal con notas
    for n in activos:
        c = canales[n]
        ch = (n - 1) & 0x0F
        prog = int(c["instrumento"]) & 0x7F
        pista = bytearray()
        pista.extend(_vlq(0))
        pista.extend(bytes([0xC0 | ch, prog]))

        eventos_midi = []
        for idx_ev, e in enumerate(c["eventos"]):
            midi_num = a_midi_num(e["nota"])
            t_ini = int(round(e["inicio"] * ticks_por_negra))
            t_fin = int(round((e["inicio"] + e["dur"]) * ticks_por_negra))
            eventos_midi.append((t_ini, 1, idx_ev, bytes([0x90 | ch, midi_num, 96])))
            eventos_midi.append((t_fin, 0, idx_ev, bytes([0x80 | ch, midi_num, 0])))

        eventos_midi.sort(key=lambda x: (x[0], x[1], x[2]))
        tick_actual = 0
        for tick, _, _, msg in eventos_midi:
            pista.extend(_vlq(max(0, tick - tick_actual)))
            pista.extend(msg)
            tick_actual = tick

        pista.extend(_vlq(0))
        pista.extend(b"\xFF\x2F\x00")
        pistas.append(bytes(pista))

    cabecera = b"MThd" + struct.pack(">IHhh", 6, 1, len(pistas), ticks_por_negra)
    bloques = b"".join(b"MTrk" + struct.pack(">I", len(p)) + p for p in pistas)
    return cabecera + bloques


def generar_salida(partitura, base, solo_ly=False, aviso=print,
                   tempo=TEMPO_DEFECTO, instrumento=INSTRUMENTO_DEFECTO,
                   eventos=None, partitura_secundaria=None, titulo=None,
                   interprete=None):
    """Escribe base.ly y base.mid, y convierte con LilyPond, TiMidity y FFmpeg si están disponibles."""
    titulo_obra = titulo or os.path.basename(base).replace("_", " ").title()
    usar_multicanal = interprete is not None and getattr(interprete, "usa_multicanal", False)
    ruta_ly = base + ".ly"
    with open(ruta_ly, "w", encoding="utf-8") as f:
        if usar_multicanal:
            f.write(a_lilypond(interprete, tempo=tempo))
        else:
            f.write(texto_lilypond(
                partitura,
                tempo=tempo,
                instrumento=instrumento,
                eventos=eventos,
                partitura_secundaria=partitura_secundaria,
                titulo=titulo_obra,
            ))
    generados = [ruta_ly]
    if solo_ly:
        return generados

    ruta_mid = base + ".mid"
    if usar_multicanal:
        with open(ruta_mid, "wb") as f_mid:
            f_mid.write(a_midi(interprete, tempo=tempo))
    else:
        escribir_midi(
            partitura,
            ruta_mid,
            tempo=tempo,
            instrumento=instrumento,
            eventos=eventos,
            partitura_secundaria=partitura_secundaria,
        )
    generados.append(ruta_mid)

    def correr(cmd, descripcion):
        if shutil.which(cmd[0]) is None:
            aviso(f"Aviso: no se encontró «{cmd[0]}», no se generó {descripcion}.")
            return False
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            detalle = r.stderr.strip()[-400:]
            aviso(f"Aviso: falló {cmd[0]} al generar {descripcion}:\n{detalle}")
            return False
        return True

    lily_ok = correr(["lilypond", "-o", base, ruta_ly], "el PDF y el MIDI")
    if lily_ok:
        for ext in (".pdf", ".midi"):
            if os.path.exists(base + ext):
                generados.append(base + ext)

    fuente_midi = base + ".midi" if os.path.exists(base + ".midi") else ruta_mid
    if correr(["timidity", "-Ow", "-o", base + ".wav", fuente_midi], "el WAV"):
        generados.append(base + ".wav")
        if correr(["ffmpeg", "-y", "-loglevel", "error", "-i", base + ".wav",
                   "-codec:a", "libmp3lame", "-qscale:a", "2", base + ".mp3"], "el MP3"):
            generados.append(base + ".mp3")
    return generados


def principal(argv):
    solo_ly = "--solo-ly" in argv
    args = [a for a in argv[1:] if not a.startswith("--")]
    if not args:
        print("Uso: python3 bazilio.py programa.bzl [Procedimiento] [--solo-ly]")
        return 2
    ruta = args[0]
    inicio = args[1] if len(args) > 1 else "Main"
    try:
        arbol = parsear(FileStream(ruta, encoding="utf-8"))
        interprete = Interprete()
        interprete.cargar(arbol)
        interprete.ejecutar(inicio)
        if interprete.partitura:
            base = os.path.splitext(ruta)[0]
            archivos = generar_salida(
                interprete.partitura,
                base,
                solo_ly=solo_ly,
                tempo=interprete.tempo,
                instrumento=interprete.instrumento,
                eventos=interprete.eventos,
                interprete=interprete,
            )
            nombres = ", ".join(os.path.basename(a) for a in archivos)
            print("Archivos generados: " + nombres, file=sys.stderr)
    except ErrorBazilio as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0
    return 0


if __name__ == "__main__":
    sys.setrecursionlimit(200000)
    threading.stack_size(512 * 1024 * 1024)            # para recursividad profunda
    resultado = []
    hilo = threading.Thread(target=lambda: resultado.append(principal(sys.argv)))
    hilo.start()
    hilo.join()
    sys.exit(resultado[0] if resultado else 1)
