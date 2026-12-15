/* ==========================================================================
   Motor Musical Bazilio en Cliente (Versión 2.2 Integral 100 % Offline)
   - 88 teclas reales del piano (52 blancas + 36 negras: A0..C8)
   - Los 128 instrumentos General MIDI agrupados por familia con alias Bazilio
   - Visor PDF de doble capa (#pdfCanvasRender + #pdfCursorOverlay) con
     seguimiento nota por nota sincronizado mediante coordenadas pdf_rect
   - Motor acústico SF2 local (/api/banco-sf2/<inst>) y soporte WebMIDI
   ========================================================================== */

(function (global) {
    const POSICION = { C: 0, D: 1, E: 2, F: 3, G: 4, A: 5, B: 6 };
    const MIDI_BLANCA = [0, 2, 4, 5, 7, 9, 11];
    const SOLFEO = { C: "Do", D: "Re", E: "Mi", F: "Fa", G: "Sol", A: "La", B: "Si" };
    const ENARMONICO_BEMOL = { C: "D", D: "E", F: "G", G: "A", A: "B" };

    // Los 128 instrumentos General MIDI (0..127) con nombre descriptivo y alias Bazilio
    const NOMBRES_GM_128 = [
        // 0-15: Pianos y Percusión Cromática
        ["Piano de Cola Acústico", "piano"], ["Piano Acústico Brillante", "piano brillante"],
        ["Piano de Cola Eléctrico", "electric grand"], ["Piano Honky-Tonk", "honky-tonk"],
        ["Piano Eléctrico Rhodes", "piano electrico"], ["Piano Eléctrico FM", "electric piano 2"],
        ["Clavecín", "clavecin"], ["Clavinet", "clav"],
        ["Celesta", "celesta"], ["Glockenspiel", "glockenspiel"],
        ["Caja de Música", "caja musical"], ["Vibráfono", "vibrafono"],
        ["Marimba", "marimba"], ["Xilófono", "xilofono"],
        ["Campanas Tubulares", "campanas"], ["Dulcémele", "dulcimer"],
        // 16-23: Órganos y Acordeones
        ["Órgano Hammond", "drawbar organ"], ["Órgano Percusivo", "percussive organ"],
        ["Órgano de Rock", "organo rock"], ["Órgano de Iglesia", "organo"],
        ["Órgano de Lengüeta", "reed organ"], ["Acordeón", "acordeon"],
        ["Armónica", "armonica"], ["Bandoneón / Concertina", "concertina"],
        // 24-39: Guitarras y Bajos
        ["Guitarra Clásica (Nylon)", "guitarra"], ["Guitarra Acústica (Acero)", "guitarra de acero"],
        ["Guitarra Eléctrica Jazz", "electric guitar (jazz)"], ["Guitarra Eléctrica Limpia", "guitarra electrica"],
        ["Guitarra Eléctrica Muteada", "electric guitar (muted)"], ["Guitarra Overdrive", "guitarra rock"],
        ["Guitarra Distorsionada", "guitarra distorsionada"], ["Armónicos de Guitarra", "guitar harmonics"],
        ["Bajo Acústico", "bajo"], ["Bajo Eléctrico (Dedos)", "bajo electrico"],
        ["Bajo Eléctrico (Púa)", "electric bass (pick)"], ["Bajo sin Trastes", "fretless bass"],
        ["Bajo Slap 1", "slap bass 1"], ["Bajo Slap 2", "slap bass 2"],
        ["Bajo Sintetizado 1", "synth bass 1"], ["Bajo Sintetizado 2", "synth bass 2"],
        // 40-55: Cuerdas, Orquesta y Coros
        ["Violín", "violin"], ["Viola", "viola"],
        ["Violonchelo", "cello"], ["Contrabajo", "contrabajo"],
        ["Cuerdas en Trémolo", "tremolo strings"], ["Cuerdas Pizzicato", "pizzicato"],
        ["Arpa de Concierto", "arpa"], ["Timbales Orquestales", "timbales"],
        ["Ensamble de Cuerdas 1", "cuerdas"], ["Ensamble de Cuerdas 2", "string ensemble 2"],
        ["Cuerdas Sintetizadas 1", "synthstrings 1"], ["Cuerdas Sintetizadas 2", "synthstrings 2"],
        ["Coro Vocal (Aahs)", "coro"], ["Voces (Oohs)", "voice oohs"],
        ["Voz Sintetizada", "synth voice"], ["Golpe Orquestal", "orchestra hit"],
        // 56-79: Vientos (Metales y Maderas)
        ["Trompeta", "trompeta"], ["Trombón", "trombon"],
        ["Tuba", "tuba"], ["Trompeta con Sordina", "muted trumpet"],
        ["Corno Francés / Trompa", "trompa"], ["Sección de Metales", "metales"],
        ["Metales Sintetizados 1", "synthbrass 1"], ["Metales Sintetizados 2", "synthbrass 2"],
        ["Saxofón Soprano", "saxofon soprano"], ["Saxofón Alto", "saxofon"],
        ["Saxofón Tenor", "saxofon tenor"], ["Saxofón Barítono", "saxofon baritono"],
        ["Oboe", "oboe"], ["Corno Inglés", "corno ingles"],
        ["Fagot", "fagot"], ["Clarinete", "clarinete"],
        ["Flautín / Piccolo", "flautin"], ["Flauta Travesera", "flauta"],
        ["Flauta Dulce", "flauta dulce"], ["Flauta de Pan", "flauta de pan"],
        ["Botella Soplada", "blown bottle"], ["Shakuhachi", "shakuhachi"],
        ["Silbido", "silbido"], ["Ocarina", "ocarina"],
        // 80-127: Sintetizadores, Étnicos y Efectos
        ["Lead 1 (Onda Cuadrada)", "sintetizador"], ["Lead 2 (Diente de Sierra)", "lead 2 (sawtooth)"],
        ["Lead 3 (Calíope)", "lead 3 (calliope)"], ["Lead 4 (Chiff)", "lead 4 (chiff)"],
        ["Lead 5 (Charang)", "lead 5 (charang)"], ["Lead 6 (Voz)", "lead 6 (voice)"],
        ["Lead 7 (Quintas)", "lead 7 (fifths)"], ["Lead 8 (Bajo + Lead)", "lead 8 (bass+lead)"],
        ["Pad 1 (New Age)", "pad"], ["Pad 2 (Cálido)", "pad 2 (warm)"],
        ["Pad 3 (Polisintetizador)", "pad 3 (polysynth)"], ["Pad 4 (Coro Espacial)", "pad 4 (choir)"],
        ["Pad 5 (Arco)", "pad 5 (bowed)"], ["Pad 6 (Metálico)", "pad 6 (metallic)"],
        ["Pad 7 (Halo)", "pad 7 (halo)"], ["Pad 8 (Barrido)", "pad 8 (sweep)"],
        ["FX 1 (Lluvia)", "fx 1 (rain)"], ["FX 2 (Banda Sonora)", "fx 2 (soundtrack)"],
        ["FX 3 (Cristal)", "fx 3 (crystal)"], ["FX 4 (Atmósfera)", "fx 4 (atmosphere)"],
        ["FX 5 (Brillo)", "fx 5 (brightness)"], ["FX 6 (Duendes)", "fx 6 (goblins)"],
        ["FX 7 (Ecos)", "fx 7 (echoes)"], ["FX 8 (Ciencia Ficción)", "fx 8 (sci-fi)"],
        ["Sitar", "sitar"], ["Banjo", "banjo"],
        ["Shamisen", "shamisen"], ["Koto", "koto"],
        ["Kalimba", "kalimba"], ["Gaita", "gaita"],
        ["Violín Folclórico", "fiddle"], ["Shanai", "shanai"],
        ["Campanilla", "tinkle bell"], ["Agogó", "agogo"],
        ["Tambores Metálicos", "tambores de acero"], ["Caja China (Woodblock)", "woodblock"],
        ["Tambor Taiko", "taiko"], ["Tom Melódico", "melodic tom"],
        ["Tambor Sintetizado", "synth drum"], ["Platillo Invertido", "reverse cymbal"],
        ["Trasteo de Guitarra", "guitar fret noise"], ["Respiración", "breath noise"],
        ["Olas del Mar", "seashore"], ["Canto de Pájaro", "bird tweet"],
        ["Timbre de Teléfono", "telephone ring"], ["Helicóptero", "helicopter"],
        ["Aplausos", "applause"], ["Disparo", "gunshot"],
    ];

    const GRUPOS_FAMILIAS_GM = [
        { titulo: "Pianos y Percusión Cromática (0–15)", desde: 0, hasta: 15 },
        { titulo: "Órganos y Acordeones (16–23)", desde: 16, hasta: 23 },
        { titulo: "Guitarras y Bajos (24–39)", desde: 24, hasta: 39 },
        { titulo: "Cuerdas, Orquesta y Coros (40–55)", desde: 40, hasta: 55 },
        { titulo: "Vientos: Metales y Maderas (56–79)", desde: 56, hasta: 79 },
        { titulo: "Sintetizadores, Étnicos y Efectos (80–127)", desde: 80, hasta: 127 },
    ];

    const INSTRUMENTOS_128 = NOMBRES_GM_128.map(([desc, alias], num) => ({
        num,
        nombre: alias,
        descripcion: desc,
        etiqueta: `${num} · ${desc} ("${alias}")`,
    }));

    function letraBlanca(k) {
        if (k < 2) return k === 0 ? "A" : "B";
        return "CDEFGAB"[(k - 2) % 7];
    }

    function teclaValida(valor) {
        if (typeof valor !== "number" || Number.isNaN(valor)) return false;
        if (Number.isInteger(valor)) return valor >= 0 && valor <= 51;
        if (Math.abs((valor % 1) - 0.5) > 1e-9) return false;
        const k = Math.floor(valor - 0.5 + 1e-9);
        if (k === 0) return true;
        return k >= 2 && k <= 50 && "CDFGA".includes(letraBlanca(k));
    }

    function aMidiNum(valor) {
        const esNegra = !Number.isInteger(valor);
        const k = esNegra ? Math.floor(valor - 0.5 + 1e-9) : valor;
        let midiBlanca;
        if (k === 0) midiBlanca = 21;
        else if (k === 1) midiBlanca = 23;
        else {
            const oct = 1 + Math.floor((k - 2) / 7);
            const pos = (k - 2) % 7;
            midiBlanca = 12 * (oct + 1) + MIDI_BLANCA[pos];
        }
        return midiBlanca + (esNegra ? 1 : 0);
    }

    function infoNota(valor) {
        const esNegra = !Number.isInteger(valor);
        const k = esNegra ? Math.floor(valor - 0.5 + 1e-9) : valor;
        let letra, octava;
        if (k < 2) {
            letra = k === 0 ? "A" : "B";
            octava = 0;
        } else {
            const rel = k - 2;
            octava = 1 + Math.floor(rel / 7);
            letra = "CDEFGAB"[rel % 7];
        }
        const marcas = octava > 3 ? "'".repeat(octava - 3) : ",".repeat(3 - octava);
        const lilypond = `${letra.toLowerCase()}${esNegra ? "is" : ""}${marcas}4`;
        const solfeoBase = SOLFEO[letra];
        const letraB = esNegra ? ENARMONICO_BEMOL[letra] : null;
        return {
            valor,
            indiceBlancaBase: k,
            es_negra: esNegra,
            letra_base: letra,
            nombre: esNegra ? `${letra}#${octava}` : `${letra}${octava}`,
            enarmonico: esNegra ? `${letraB}b${octava}` : null,
            solfeo: esNegra ? `${solfeoBase}#${octava}` : `${solfeoBase}${octava}`,
            solfeo_bemol: esNegra ? `${SOLFEO[letraB]}b${octava}` : null,
            solfeo_corto: esNegra ? `${solfeoBase}#` : solfeoBase,
            lilypond,
            midi: aMidiNum(valor),
            octava,
        };
    }

    function valorNota(texto) {
        const limp = (texto || "").trim();
        const m = /^([A-G])([#b]?)([0-8]?)$/.exec(limp);
        if (!m) {
            return { valid: false, original: limp, nombre: limp, error: `Error: la nota «${limp}» no tiene formato válido.` };
        }
        const [, letra, alt, octStr] = m;
        const octava = octStr ? parseInt(octStr, 10) : 4;
        let base;
        if (octava === 0) {
            if (letra !== "A" && letra !== "B") {
                return { valid: false, original: limp, nombre: limp, error: `Error: la nota ${limp} no existe en el piano (octava 0 solo admite A0, A#0/Bb0 y B0).` };
            }
            base = letra === "A" ? 0 : 1;
        } else {
            base = 2 + 7 * (octava - 1) + POSICION[letra];
        }
        const valor = alt === "#" ? base + 0.5 : alt === "b" ? base - 0.5 : base;
        if (!teclaValida(valor)) {
            return { valid: false, original: limp, nombre: limp, error: `Error: la nota ${limp} no existe en el piano.` };
        }
        return { valid: true, valor, ...infoNota(valor), original: limp };
    }

    // Construir las 88 teclas reales exactas (MIDI 21..108)
    const TECLAS_88 = [];
    const MAPA_MIDI_TECLA = new Map();
    let idxBlanca = 0;
    for (let k = 0; k <= 51; k++) {
        const blanca = { ...infoNota(k), whiteIndex: idxBlanca };
        TECLAS_88.push(blanca);
        MAPA_MIDI_TECLA.set(blanca.midi, blanca);
        if (teclaValida(k + 0.5)) {
            const negra = { ...infoNota(k + 0.5), whiteIndexBelow: idxBlanca };
            TECLAS_88.push(negra);
            MAPA_MIDI_TECLA.set(negra.midi, negra);
        }
        idxBlanca++;
    }

    function validarTempo(valor) {
        const n = Number(valor);
        if (!Number.isInteger(n) || n < 20 || n > 300) {
            return { valido: false, error: `Error: el tempo (${valor}) debe estar entre 20 y 300 negras por minuto.` };
        }
        return { valido: true, valor: n };
    }

    function extraerEventosMusicales(textoNotas, eventosServidor = null) {
        // Si el backend/IndexedDB ya proveyó el arreglo de eventos (contrato polifónico v2.3 o v2.2 con pdf_rect)
        if (Array.isArray(eventosServidor) && eventosServidor.length > 0) {
            const eventos = [];
            const errores = [];
            let maxBeat = 0;

            eventosServidor.forEach((ev, idx) => {
                const beatIni = typeof ev.beat_inicio === "number"
                    ? ev.beat_inicio
                    : (typeof ev.beatInicio === "number" ? ev.beatInicio : idx);
                const durB = typeof ev.duracion_beats === "number"
                    ? ev.duracion_beats
                    : (typeof ev.duracionBeats === "number" ? ev.duracionBeats : 0.92);
                const esIzq = ev.mano === "izquierda" || ev.voz === "fa" || ev.canal === "fa" || ev.clave === "fa";
                const canal = esIzq ? "fa" : "sol";
                const mano = ev.mano || (esIzq ? "izquierda" : "derecha");
                const compas = ev.compas || Math.floor(beatIni / 4) + 1;
                maxBeat = Math.max(maxBeat, beatIni + durB);

                // Contrato v2.3: ev.notas contiene todas las notas simultáneas del acorde en esa mano
                if (Array.isArray(ev.notas) && ev.notas.length > 0) {
                    const tamAcorde = ev.notas.length;
                    ev.notas.forEach((subNota) => {
                        const nombreSub = subNota.nombre || subNota.nota || "";
                        const res = valorNota(nombreSub);
                        if (!res.valid) {
                            errores.push(res.error);
                            return;
                        }
                        eventos.push({
                            ...res,
                            compas,
                            beatInicio: beatIni,
                            duracionBeats: durB,
                            inicio: ev.inicio ?? beatIni * 0.5,
                            duracion: ev.duracion ?? 0.5,
                            mano,
                            clave: ev.clave || canal,
                            canal,
                            canalNum: typeof ev.canal_num === "number" ? ev.canal_num : (typeof ev.canalNum === "number" ? ev.canalNum : null),
                            instrumento: typeof ev.instrumento === "number" ? ev.instrumento : null,
                            voz: canal,
                            velocidad: typeof ev.velocidad === "number" ? ev.velocidad : 1.0,
                            tamanoAcorde: tamAcorde,
                            pdf_rect: subNota.pdf_rect || ev.pdf_rect || null,
                        });
                    });
                    return;
                }

                const res = valorNota(ev.nota || ev.nombre || "");
                if (!res.valid) {
                    errores.push(res.error);
                    return;
                }
                eventos.push({
                    ...res,
                    compas,
                    beatInicio: beatIni,
                    duracionBeats: durB,
                    inicio: ev.inicio ?? beatIni * 0.5,
                    duracion: ev.duracion ?? 0.5,
                    mano,
                    clave: ev.clave || canal,
                    canal,
                    canalNum: typeof ev.canal_num === "number" ? ev.canal_num : (typeof ev.canalNum === "number" ? ev.canalNum : null),
                    instrumento: typeof ev.instrumento === "number" ? ev.instrumento : null,
                    voz: canal,
                    tamanoAcorde: 1,
                    pdf_rect: ev.pdf_rect || null,
                });
            });

            eventos.sort((a, b) => a.beatInicio - b.beatInicio || a.midi - b.midi);
            return {
                eventos,
                errores,
                totalBeats: Math.ceil(maxBeat),
            };
        }

        const limpio = (textoNotas || "")
            .replace(/###[\s\S]*?###/g, " ")
            .replace(/~~~[\s\S]*?~~~/g, " ");

        const partes = limpio.split("==");
        const parseListaPolifonica = (frag, canal) => {
            const eventos = [];
            const errores = [];
            const mano = canal === "fa" ? "izquierda" : "derecha";
            let pulso = 0;

            // Soporta acordes entre paréntesis/corchetes: (E4 A4 C5) B4 [A1 A2] E2
            const regex = /\(([^()]+)\)|\[([^\[\]]+)\]|([^\s()\[\],|{}]+)/g;
            let m;
            while ((m = regex.exec(frag || "")) !== null) {
                const grupoAcorde = m[1] || m[2];
                const tokSimple = m[3];

                if (grupoAcorde) {
                    const subToks = grupoAcorde.replace(/,/g, " ").trim().split(/\s+/).filter(Boolean);
                    const validasAcorde = [];
                    subToks.forEach((st) => {
                        if (/^[A-G][#b]?[0-8]?$/.test(st)) {
                            const res = valorNota(st);
                            if (res.valid) validasAcorde.push(res);
                            else errores.push(res.error);
                        }
                    });
                    if (validasAcorde.length > 0) {
                        validasAcorde.forEach((res) => {
                            eventos.push({
                                ...res,
                                compas: Math.floor(pulso / 4) + 1,
                                beatInicio: pulso,
                                duracionBeats: 0.92,
                                inicio: pulso * 0.5,
                                duracion: 0.5,
                                mano,
                                clave: canal,
                                canal,
                                voz: canal,
                                tamanoAcorde: validasAcorde.length,
                                pdf_rect: null,
                            });
                        });
                        pulso += 1;
                    }
                } else if (tokSimple) {
                    if (["Main", "|:", ":|", "(:)", "<:>", "instrumento", "tempo", "<-", "<w>"].includes(tokSimple)) continue;
                    if (/^".*"$/.test(tokSimple) || /^\d+$/.test(tokSimple)) continue;
                    if (["r", "r4", "R", "-"].includes(tokSimple)) {
                        pulso += 1;
                        continue;
                    }
                    if (/^[A-G][#b]?[0-8]?$/.test(tokSimple)) {
                        const res = valorNota(tokSimple);
                        if (res.valid) {
                            eventos.push({
                                ...res,
                                compas: Math.floor(pulso / 4) + 1,
                                beatInicio: pulso,
                                duracionBeats: 0.92,
                                inicio: pulso * 0.5,
                                duracion: 0.5,
                                mano,
                                clave: canal,
                                canal,
                                voz: canal,
                                tamanoAcorde: 1,
                                pdf_rect: null,
                            });
                            pulso += 1;
                        } else {
                            errores.push(res.error);
                        }
                    }
                }
            }
            return { eventos, errores, totalPulsos: pulso };
        };

        const rSol = parseListaPolifonica(partes[0] || "", "sol");
        const rFa = partes.length > 1 ? parseListaPolifonica(partes.slice(1).join(" "), "fa") : { eventos: [], errores: [], totalPulsos: 0 };

        return {
            eventos: [...rSol.eventos, ...rFa.eventos].sort((a, b) => a.beatInicio - b.beatInicio || a.midi - b.midi),
            errores: [...rSol.errores, ...rFa.errores],
            totalBeats: Math.max(rSol.totalPulsos, rFa.totalPulsos, 0),
        };
    }

    /* ---------- Visor PDF Local de Doble Capa (#pdfCanvasRender + #pdfCursorOverlay) ---------- */
    class VisorPdfSincronizado {
        constructor(canvasBase, canvasOverlay, scrollContainer, onClickNota = null) {
            this.canvasBase = canvasBase;
            this.ctxBase = canvasBase.getContext("2d");
            this.canvasOverlay = canvasOverlay;
            this.ctxOverlay = canvasOverlay.getContext("2d");
            this.scrollContainer = scrollContainer;
            this.onClickNota = onClickNota;

            this.pdfDoc = null;
            this.numPaginas = 1;
            this.paginaActual = 1;
            this.zoomPorcentaje = 100;
            this.eventosConRect = [];
            this._ultimasActivas = [];
            this._ultimasEnEspera = [];
            this._renderizando = false;

            this.canvasOverlay.addEventListener("click", (ev) => this._manejarClickOverlay(ev));
        }

        async cargarDocumento(fuentePdf, eventos = []) {
            this.eventosConRect = (eventos || []).filter((e) => e && e.pdf_rect);
            this.paginaActual = 1;
            if (!fuentePdf || !global.pdfjsLib) return 1;

            try {
                this.pdfDoc = await global.pdfjsLib.getDocument(fuentePdf).promise;
                this.numPaginas = this.pdfDoc.numPages || 1;
                await this.renderizarPagina();
                return this.numPaginas;
            } catch {
                this.pdfDoc = null;
                this.numPaginas = 1;
                return 1;
            }
        }

        setEventos(eventos = []) {
            this.eventosConRect = (eventos || []).filter((e) => e && e.pdf_rect);
            this.dibujarCapaSeguimiento(this._ultimasActivas, this._ultimasEnEspera);
        }

        async irAPagina(numPag) {
            if (!this.pdfDoc) return;
            const n = Math.max(1, Math.min(this.numPaginas, numPag));
            if (n === this.paginaActual && this.canvasBase.width > 0) return;
            this.paginaActual = n;
            await this.renderizarPagina();
        }

        async cambiarZoom(zoomPct) {
            this.zoomPorcentaje = Math.max(60, Math.min(180, zoomPct));
            await this.renderizarPagina();
        }

        async renderizarPagina() {
            if (!this.pdfDoc || this._renderizando) return;
            this._renderizando = true;
            try {
                const page = await this.pdfDoc.getPage(this.paginaActual);
                const containerW = Math.max(360, (this.scrollContainer?.clientWidth || 760) - 36);
                const baseVp = page.getViewport({ scale: 1.0 });
                const fitScale = Math.min(1.45, containerW / baseVp.width);
                const scaleFinal = fitScale * (this.zoomPorcentaje / 100);
                const viewport = page.getViewport({ scale: scaleFinal });

                this.canvasBase.width = viewport.width;
                this.canvasBase.height = viewport.height;
                this.canvasOverlay.width = viewport.width;
                this.canvasOverlay.height = viewport.height;

                await page.render({ canvasContext: this.ctxBase, viewport }).promise;
                this.dibujarCapaSeguimiento(this._ultimasActivas, this._ultimasEnEspera);
            } finally {
                this._renderizando = false;
            }
        }

        _colorCursor(ev) {
            // Apartado 2.2 v2.3: Codificación cromática a doble mano idéntica al Piano Roll
            // - Mano Izquierda (MI · Inferior): Azul cobalto (#3b82f6) en naturales; cian brillante (#06b6d4) en alteraciones # / b
            // - Mano Derecha (MD · Superior): Verde esmeralda (#10b981) en naturales; ámbar (#f59e0b) en alteraciones # / b
            if (ev.mano === "izquierda" || ev.canal === "fa" || ev.voz === "fa") {
                if (ev.es_negra) {
                    return { stroke: "#06b6d4", fill: "rgba(6, 182, 212, 0.30)", glow: "rgba(6, 182, 212, 0.80)" };
                }
                return { stroke: "#3b82f6", fill: "rgba(59, 130, 246, 0.28)", glow: "rgba(59, 130, 246, 0.75)" };
            }
            if (ev.es_negra) {
                return { stroke: "#f59e0b", fill: "rgba(245, 158, 11, 0.30)", glow: "rgba(245, 158, 11, 0.80)" };
            }
            return { stroke: "#10b981", fill: "rgba(16, 185, 129, 0.28)", glow: "rgba(16, 185, 129, 0.75)" };
        }

        dibujarCapaSeguimiento(notasActivas = [], notasEnEspera = [], onCambioPagina = null) {
            this._ultimasActivas = notasActivas;
            this._ultimasEnEspera = notasEnEspera;

            const ctx = this.ctxOverlay;
            const W = this.canvasOverlay.width;
            const H = this.canvasOverlay.height;
            if (!W || !H) return;
            ctx.clearRect(0, 0, W, H);

            const relevantes = [...notasEnEspera, ...notasActivas].filter((n) => n && n.pdf_rect);
            if (!relevantes.length) return;

            // Cambio de página automático si la nota/acorde activo está en otra página del PDF
            const pagObjetivo = relevantes[0].pdf_rect.pagina || 1;
            if (this.pdfDoc && pagObjetivo !== this.paginaActual && !this._renderizando) {
                this.irAPagina(pagObjetivo).then(() => {
                    if (onCambioPagina) onCambioPagina(this.paginaActual, this.numPaginas);
                });
                return;
            }

            const enPag = relevantes.filter((ev) => (ev.pdf_rect.pagina || 1) === this.paginaActual);
            if (!enPag.length) return;

            // Línea vertical guía sutil que une simultáneamente los pentagramas de Mano Derecha (MD) y Mano Izquierda (MI)
            const primero = enPag[0].pdf_rect;
            const cxPrimero = (primero.x + primero.w / 2) * W;
            const minY = Math.min(...enPag.map((ev) => ev.pdf_rect.y * H));
            const maxY = Math.max(...enPag.map((ev) => (ev.pdf_rect.y + ev.pdf_rect.h) * H));
            const cyMedio = (minY + maxY) / 2;

            ctx.save();
            ctx.strokeStyle = notasEnEspera.length ? "rgba(244, 63, 94, 0.50)" : "rgba(16, 185, 129, 0.42)";
            ctx.lineWidth = 2.2;
            ctx.beginPath();
            ctx.moveTo(cxPrimero, Math.max(0, minY - 28));
            ctx.lineTo(cxPrimero, Math.min(H, maxY + 28));
            ctx.stroke();
            ctx.restore();

            // Resaltar simultáneamente todas las cabezas de nota del acorde en ambos pentagramas (MD + MI)
            const etiquetasDibujadasY = [];
            enPag.forEach((ev) => {
                const r = ev.pdf_rect;
                const esEspera = notasEnEspera.includes(ev);
                const col = esEspera
                    ? { stroke: "#f43f5e", fill: "rgba(244, 63, 94, 0.32)", glow: "rgba(244, 63, 94, 0.85)" }
                    : this._colorCursor(ev);

                const padX = Math.max(4, r.w * W * 0.40);
                const padY = Math.max(4, r.h * H * 0.45);
                const rx = r.x * W - padX;
                const ry = r.y * H - padY;
                const rw = r.w * W + padX * 2;
                const rh = r.h * H + padY * 2;

                ctx.save();
                ctx.shadowColor = col.glow;
                ctx.shadowBlur = 13;
                ctx.fillStyle = col.fill;
                ctx.strokeStyle = col.stroke;
                ctx.lineWidth = 2.2;
                ctx.beginPath();
                ctx.roundRect(rx, ry, rw, rh, Math.min(8, rw / 2));
                ctx.fill();
                ctx.stroke();

                // Etiqueta flotante del acorde sin solapamientos
                const etiqueta = ev.original || ev.nombre;
                ctx.shadowBlur = 0;
                ctx.font = "bold 10.5px monospace";
                const tw = ctx.measureText(etiqueta).width + 8;
                let bx = rx + rw / 2 - tw / 2;
                let by = Math.max(4, ry - 18);
                while (etiquetasDibujadasY.some((prev) => Math.abs(prev.x - bx) < tw && Math.abs(prev.y - by) < 15)) {
                    bx += tw + 3;
                }
                etiquetasDibujadasY.push({ x: bx, y: by });

                ctx.fillStyle = col.stroke;
                ctx.beginPath();
                ctx.roundRect(bx, by, tw, 15, 4);
                ctx.fill();
                ctx.fillStyle = ev.es_negra && !esEspera ? "#0f172a" : "#ffffff";
                ctx.fillText(etiqueta, bx + 4, by + 11);
                ctx.restore();
            });

            // Auto-desplazamiento vertical suave del visor PDF para mantener el sistema activo a la vista
            if (this.scrollContainer) {
                const viewTop = this.scrollContainer.scrollTop;
                const viewH = this.scrollContainer.clientHeight;
                if (cyMedio < viewTop + 45 || cyMedio > viewTop + viewH - 55) {
                    this.scrollContainer.scrollTo({
                        top: Math.max(0, cyMedio - viewH * 0.40),
                        behavior: "smooth",
                    });
                }
            }
        }

        _manejarClickOverlay(ev) {
            if (!this.onClickNota || !this.eventosConRect.length) return;
            const rect = this.canvasOverlay.getBoundingClientRect();
            const nx = (ev.clientX - rect.left) / Math.max(1, rect.width);
            const ny = (ev.clientY - rect.top) / Math.max(1, rect.height);

            let mejor = null;
            let menorDist = 0.06;
            this.eventosConRect.forEach((item) => {
                const r = item.pdf_rect;
                if ((r.pagina || 1) !== this.paginaActual) return;
                const cx = r.x + r.w / 2;
                const cy = r.y + r.h / 2;
                const d = Math.hypot(nx - cx, ny - cy);
                if (d < menorDist) {
                    menorDist = d;
                    mejor = item;
                }
            });
            if (mejor) {
                this.onClickNota(mejor);
            }
        }
    }

    /* ---------- Motor Acústico Real de Estudio Offline (45 Anclas HQ 192 kbps + Reloj Preciso) ---------- */
    const ANCLAS_DEFECTO = [];
    for (let m = 21; m <= 107; m += 2) ANCLAS_DEFECTO.push(m);
    ANCLAS_DEFECTO.push(108);

    class MotorAudioOffline {
        constructor() {
            this.ctx = null;
            this.masterOut = null;
            this.banks = new Map();
            this.bankLoading = new Map();
            this.activeSources = new Set();
        }

        _ensureCtx() {
            if (!this.ctx) {
                const AudioCtx = window.AudioContext || window.webkitAudioContext;
                this.ctx = new AudioCtx({ latencyHint: "interactive" });

                // Limitador transparente de estudio (cero reverberación de ruido blanco artificial,
                // preservando al 100% el ataque real de martillo del Piano de Cola y formantes acústicos)
                const compressor = this.ctx.createDynamicsCompressor();
                compressor.threshold.value = -10;
                compressor.knee.value = 12;
                compressor.ratio.value = 3.2;
                compressor.attack.value = 0.003;
                compressor.release.value = 0.18;
                compressor.connect(this.ctx.destination);

                const bus = this.ctx.createGain();
                bus.gain.value = 0.92;
                bus.connect(compressor);
                this.masterOut = bus;
            }
            if (this.ctx.state === "suspended") {
                this.ctx.resume();
            }
            return this.ctx;
        }

        tiempoActualAudio() {
            return this._ensureCtx().currentTime;
        }

        _recortarAnclas(ctx, fullBuffer, anclas, slotSec) {
            const sr = fullBuffer.sampleRate;
            const chCount = fullBuffer.numberOfChannels;
            const slotSamples = Math.round(slotSec * sr);
            const map = new Map();
            const ch0 = fullBuffer.getChannelData(0);

            // Detectar el retardo inicial del codificador MP3 en la primera muestra audible
            let mp3DelayOffset = 0;
            const maxDelayCheck = Math.min(fullBuffer.length, Math.floor(0.08 * sr));
            for (let s = 0; s < maxDelayCheck; s++) {
                if (Math.abs(ch0[s]) > 0.006) {
                    mp3DelayOffset = Math.max(0, s - 16);
                    break;
                }
            }

            // Medir amplitud global del banco completo para conservar la dinámica natural entre registros
            let bankPeak = 0;
            for (let s = 0; s < fullBuffer.length; s += 16) {
                const a = Math.abs(ch0[s]);
                if (a > bankPeak) bankPeak = a;
            }
            const bankGain = bankPeak > 0.02 ? Math.min(1.45, 0.84 / bankPeak) : 1.0;

            anclas.forEach((midiAnchor, idx) => {
                const startSlot = mp3DelayOffset + idx * slotSamples;
                const endSlot = Math.min(fullBuffer.length, startSlot + slotSamples);
                if (startSlot >= fullBuffer.length) return;

                let maxAmp = 0;
                for (let s = startSlot; s < endSlot; s += 8) {
                    const a = Math.abs(ch0[s]);
                    if (a > maxAmp) maxAmp = a;
                }
                if (maxAmp < 0.006) return;

                // Localizar el ataque exacto sin recortar el golpe inicial del martillo/arco/soplo
                let onset = startSlot;
                const maxLook = Math.min(endSlot, startSlot + Math.floor(0.12 * sr));
                const umbral = Math.max(0.0025, maxAmp * 0.035);
                for (let s = startSlot; s < maxLook; s++) {
                    if (Math.abs(ch0[s]) > umbral) {
                        onset = Math.max(startSlot, s - 8);
                        break;
                    }
                }

                const len = Math.max(1, endSlot - onset);
                const slice = ctx.createBuffer(chCount, len, sr);
                // Ganancia limpia sin recorte duro (cero distorsión armónica)
                const localBoost = maxAmp * bankGain < 0.25 ? Math.min(1.8, 0.55 / Math.max(0.03, maxAmp)) : bankGain;

                for (let ch = 0; ch < chCount; ch++) {
                    const rawSub = fullBuffer.getChannelData(ch).subarray(onset, onset + len);
                    const dst = slice.getChannelData(ch);
                    for (let i = 0; i < len; i++) {
                        dst[i] = rawSub[i] * localBoost;
                    }
                }
                map.set(midiAnchor, slice);
            });
            return map;
        }

        async precargarInstrumento(instrumento) {
            const ctx = this._ensureCtx();
            const key = String(instrumento ?? "0").trim().toLowerCase();
            if (this.banks.has(key)) return this.banks.get(key);
            if (this.bankLoading.has(key)) return this.bankLoading.get(key);

            const prom = fetch(`/api/banco-sf2/${encodeURIComponent(key)}`)
                .then(async (resp) => {
                    if (!resp.ok) throw new Error("SF2 error");
                    const anclasHdr = resp.headers.get("X-Anclas-Midi");
                    const slotSec = parseFloat(resp.headers.get("X-Slot-Sec") || "2.4");
                    const anclas = anclasHdr
                        ? anclasHdr.split(",").map((x) => parseInt(x, 10)).filter((n) => !Number.isNaN(n))
                        : ANCLAS_DEFECTO;
                    const arr = await resp.arrayBuffer();
                    const decoded = await ctx.decodeAudioData(arr);
                    const bankMap = this._recortarAnclas(ctx, decoded, anclas, slotSec);
                    this.banks.set(key, bankMap);
                    this.bankLoading.delete(key);
                    return bankMap;
                })
                .catch(() => {
                    this.bankLoading.delete(key);
                    return null;
                });

            this.bankLoading.set(key, prom);
            return prom;
        }

        tocarMidi(midi, duracionSeg = 0.65, instrumento = "0", ganancia = 1.0, densidadPolifonica = 1, whenAudio = null) {
            if (typeof midi !== "number" || midi < 21 || midi > 108) return;
            const ctx = this._ensureCtx();
            const key = String(instrumento ?? "0").trim().toLowerCase();
            const bankMap = this.banks.get(key);
            const tStart = typeof whenAudio === "number" && whenAudio > ctx.currentTime
                ? whenAudio
                : ctx.currentTime;

            // Balance dinámico polifónico suave (sin aplastar pasajes virtuosos)
            const vocesActivas = Math.max(1, densidadPolifonica);
            const factorPoli = 1.0 / Math.pow(vocesActivas, 0.24);
            const gananciaBalanceada = Math.max(0.20, Math.min(1.20, ganancia * factorPoli));

            if (bankMap && bankMap.size > 0) {
                let bestAnchor = null;
                let minDiff = Infinity;
                bankMap.forEach((_b, anchor) => {
                    const d = Math.abs(midi - anchor);
                    if (d < minDiff) {
                        minDiff = d;
                        bestAnchor = anchor;
                    }
                });
                if (bestAnchor !== null) {
                    const buf = bankMap.get(bestAnchor);
                    const src = ctx.createBufferSource();
                    src.buffer = buf;
                    src.playbackRate.value = Math.pow(2, (midi - bestAnchor) / 12);

                    const g = ctx.createGain();
                    // Ataque instantáneo en 0 ms para preservar el golpe real de martillo/cuerda de la grabación
                    const esPianoOPulsada = key === "0" || key === "1" || key === "piano" || parseInt(key, 10) <= 39;
                    const releaseDamper = esPianoOPulsada ? 0.36 : 0.22;
                    const hold = Math.max(0.14, Math.min(duracionSeg, buf.duration - releaseDamper - 0.04));

                    g.gain.setValueAtTime(gananciaBalanceada, tStart);
                    g.gain.setValueAtTime(gananciaBalanceada, tStart + hold);
                    g.gain.exponentialRampToValueAtTime(0.0008, tStart + hold + releaseDamper);

                    src.connect(g);
                    g.connect(this.masterOut);
                    this.activeSources.add(src);
                    src.onended = () => this.activeSources.delete(src);
                    src.start(tStart);
                    src.stop(tStart + hold + releaseDamper + 0.03);
                    return;
                }
            }

            this.precargarInstrumento(key);
            this._respaldoAcusticoPorFamilia(midi, duracionSeg, key, gananciaBalanceada, tStart);
        }

        tocarAcorde(listaMidis, duracionSeg = 0.65, instrumento = "0", gananciaBase = 1.0, whenAudio = null) {
            if (!Array.isArray(listaMidis) || !listaMidis.length) return;
            const n = listaMidis.length;
            listaMidis.forEach((m) => this.tocarMidi(m, duracionSeg, instrumento, gananciaBase, n, whenAudio));
        }

        _respaldoAcusticoPorFamilia(midi, durSec, keyInst, gainScale = 1.0, whenAudio = null) {
            const ctx = this._ensureCtx();
            const now = typeof whenAudio === "number" && whenAudio > ctx.currentTime ? whenAudio : ctx.currentTime;
            const f0 = 440 * Math.pow(2, (midi - 69) / 12);

            let num = parseInt(keyInst, 10);
            if (Number.isNaN(num)) {
                const found = INSTRUMENTOS_128.find((i) => i.nombre.toLowerCase() === keyInst);
                num = found ? found.num : 0;
            }

            // Ajustar envolvente y armónicos según la familia del instrumento para respuesta inmediata sin silencios
            let attack = 0.008;
            let release = 0.65;
            let waveMain = "sine";
            let harmonics = [
                { m: 1, a: 1.0, d: 1.5 },
                { m: 2, a: 0.42, d: 1.1 },
                { m: 3, a: 0.18, d: 0.8 },
                { m: 4, a: 0.08, d: 0.55 },
            ];

            if (num >= 40 && num <= 55) {
                // Cuerdas frotadas / Orquesta / Coros: ataque de arco progresivo y sostén cálido
                attack = 0.045;
                release = 0.85;
                waveMain = "triangle";
                harmonics = [
                    { m: 1, a: 1.0, d: 2.2 },
                    { m: 2, a: 0.55, d: 1.9 },
                    { m: 3, a: 0.32, d: 1.6 },
                    { m: 4, a: 0.16, d: 1.3 },
                ];
            } else if (num >= 56 && num <= 79) {
                // Vientos (Metales y Flautas/Maderas)
                attack = 0.028;
                release = 0.55;
                waveMain = num <= 67 ? "triangle" : "sine";
                harmonics = [
                    { m: 1, a: 1.0, d: 1.8 },
                    { m: 2, a: num <= 67 ? 0.52 : 0.25, d: 1.5 },
                    { m: 3, a: num <= 67 ? 0.28 : 0.10, d: 1.2 },
                ];
            } else if (num >= 16 && num <= 23) {
                // Órganos y Acordeones
                attack = 0.015;
                release = 0.5;
                waveMain = "triangle";
                harmonics = [
                    { m: 0.5, a: 0.35, d: 2.0 },
                    { m: 1, a: 1.0, d: 2.0 },
                    { m: 2, a: 0.6, d: 2.0 },
                    { m: 4, a: 0.3, d: 1.8 },
                ];
            } else if (num >= 24 && num <= 39) {
                // Guitarras y Bajos (cuerda pulsada)
                attack = 0.005;
                release = 0.75;
                waveMain = "triangle";
            }

            const master = ctx.createGain();
            master.gain.setValueAtTime(0.0001, now);
            master.gain.linearRampToValueAtTime(0.26 * gainScale, now + attack);
            master.gain.exponentialRampToValueAtTime(0.0008, now + Math.max(0.85, durSec + release));
            master.connect(this.masterOut);

            harmonics.forEach((h, idx) => {
                if (f0 * h.m > 12000) return;
                const osc = ctx.createOscillator();
                const hg = ctx.createGain();
                osc.type = idx === 0 ? waveMain : "sine";
                osc.frequency.setValueAtTime(f0 * h.m, now);
                hg.gain.setValueAtTime(h.a, now);
                hg.gain.exponentialRampToValueAtTime(0.001, now + h.d);
                osc.connect(hg);
                hg.connect(master);
                osc.start(now);
                osc.stop(now + Math.max(0.95, durSec + release + 0.05));
            });
        }

        silenciarTodo() {
            this.activeSources.forEach((s) => { try { s.stop(); } catch {} });
            this.activeSources.clear();
        }
    }

    function iniciarWebMIDI(onNotaMidiFisica) {
        if (!navigator.requestMIDIAccess) return;
        navigator.requestMIDIAccess()
            .then((midiAccess) => {
                const vincular = () => {
                    for (const input of midiAccess.inputs.values()) {
                        input.onmidimessage = (msg) => {
                            const [cmd, note, velocity] = msg.data;
                            const tipo = cmd & 0xf0;
                            if (tipo === 0x90 && velocity > 0) {
                                onNotaMidiFisica(note, true);
                            } else if (tipo === 0x80 || (tipo === 0x90 && velocity === 0)) {
                                onNotaMidiFisica(note, false);
                            }
                        };
                    }
                };
                vincular();
                midiAccess.onstatechange = vincular;
            })
            .catch(() => {});
    }

    global.BazilioMotor = {
        TECLAS_88,
        MAPA_MIDI_TECLA,
        INSTRUMENTOS_128,
        INSTRUMENTOS_SELECT: INSTRUMENTOS_128,
        GRUPOS_FAMILIAS_GM,
        letraBlanca,
        teclaValida,
        valorNota,
        aMidiNum,
        infoNota,
        validarTempo,
        extraerEventosMusicales,
        VisorPdfSincronizado,
        audio: new MotorAudioOffline(),
        iniciarWebMIDI,
    };
})(window);
