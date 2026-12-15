/* ==========================================================================
   2.2 Motor Gráfico del Piano Roll (88 Teclas Completas, Cascada Vertical
       Descendente sin Manos y Seguimiento Sincronizado con PDF)
   - 88 teclas reales desde A0 (MIDI 21) hasta C8 (MIDI 108): 52 blancas + 36 negras
   - Alineación geométrica exacta 1:1 entre cada carril y su tecla física
   - Cero modelos o animaciones de manos
   - Codificación cromática por mano/alteración y rejilla horizontal de compás
   ========================================================================== */

(function (global) {
    class PianoRoll88 {
        constructor(canvas, scrollWrapper, opciones = {}) {
            this.canvas = canvas;
            this.ctx = canvas.getContext("2d");
            this.scrollWrapper = scrollWrapper;
            this.onEstadoCambio = opciones.onEstadoCambio || (() => {});

            this.eventos = [];
            this.totalBeats = 0;
            this.compasBeats = 4;
            this.tempo = 120;
            this.instrumento = "0";
            this.forzarInstrumentoGlobal = false;

            this.reproduciendo = false;
            this.modoEspera = false;
            this.silenciarSol = false;
            this.silenciarFa = false;

            // Bucle A-B (en beats)
            this.bucleActivo = false;
            this.bucleBeatA = null;
            this.bucleBeatB = null;

            // Reloj musical
            this.beatActual = -1.5; // Pequeña entrada previa para ver caer las primeras notas
            this._ultimoFrameMs = 0;
            this._disparados = new Set();
            this._teclasManualesActivas = new Map(); // midi -> colorHex
            this._notasEsperadasPendientes = new Set();

            // Modo de encuadre de las 88 teclas: 'ajustar' o 'zoom_c4'
            this.modoEncuadre = opciones.modoEncuadre || "ajustar";
            this._geometriaTeclas = new Map(); // midi -> { x, w, y, h, es_negra, info }
            this._alturaTeclado = 96;
            this._pxPorBeat = 86;

            this._vincularEventos();
            this.redimensionar();
            this._bucleAnimacion = this._bucleAnimacion.bind(this);
            requestAnimationFrame(this._bucleAnimacion);
        }

        cargarEventos(eventos, totalBeats, tempos = null) {
            this.pausar();
            this.eventos = eventos || [];
            this.totalBeats = Math.max(4, totalBeats || 0);
            this.tempos = Array.isArray(tempos) ? tempos : [];
            this.forzarInstrumentoGlobal = false;
            this.beatActual = -1.0;
            this._disparados.clear();
            this._notasEsperadasPendientes.clear();
            this._emitirEstado();
            this.dibujar();
        }

        setModoManos(modo) {
            if (modo === "md") {
                this.silenciarSol = false;
                this.silenciarFa = true;
            } else if (modo === "mi") {
                this.silenciarSol = true;
                this.silenciarFa = false;
            } else {
                this.silenciarSol = false;
                this.silenciarFa = false;
            }
            // Si estábamos en Modo Espera aguardando notas de una mano recién silenciada, liberarlas
            if (this._notasEsperadasPendientes.size > 0) {
                const activasPermitidas = new Set();
                this.eventos.forEach((ev) => {
                    if (Math.abs(ev.beatInicio - this.beatActual) <= 0.08) {
                        const ok = (ev.canal === "sol" && !this.silenciarSol) || (ev.canal === "fa" && !this.silenciarFa);
                        if (ok) activasPermitidas.add(ev.midi);
                    }
                });
                this._notasEsperadasPendientes = activasPermitidas;
            }
            this._emitirEstado();
            this.dibujar();
        }

        setModoEncuadre(modo) {
            this.modoEncuadre = modo === "zoom_c4" ? "zoom_c4" : "ajustar";
            this.redimensionar();
            if (this.modoEncuadre === "zoom_c4") {
                this.centrarEnDoCentral();
            }
        }

        centrarEnDoCentral() {
            if (!this.scrollWrapper) return;
            const c4 = this._geometriaTeclas.get(60); // C4 = MIDI 60
            if (c4) {
                const target = Math.max(0, c4.x - this.scrollWrapper.clientWidth / 2 + c4.w / 2);
                this.scrollWrapper.scrollLeft = target;
            }
        }

        redimensionar() {
            if (!this.scrollWrapper) return;
            const dpr = window.devicePixelRatio || 1;
            const contenedorW = Math.max(320, this.scrollWrapper.clientWidth);
            const contenedorH = Math.max(220, this.scrollWrapper.clientHeight);

            const totalBlancas = 52;
            let anchoBlanca;
            let anchoTotal;

            if (this.modoEncuadre === "zoom_c4") {
                anchoBlanca = 30;
                anchoTotal = totalBlancas * anchoBlanca;
            } else {
                anchoBlanca = contenedorW / totalBlancas;
                anchoTotal = contenedorW;
            }

            this._anchoCss = anchoTotal;
            this._altoCss = contenedorH;
            this._alturaTeclado = Math.min(112, Math.max(82, Math.round(contenedorH * 0.30)));

            this.canvas.style.width = `${anchoTotal}px`;
            this.canvas.style.height = `${contenedorH}px`;
            this.canvas.width = Math.round(anchoTotal * dpr);
            this.canvas.height = Math.round(contenedorH * dpr);
            this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            // Calcular geometría exacta 1:1 para las 88 teclas (52 blancas + 36 negras)
            this._geometriaTeclas.clear();
            const topTeclado = contenedorH - this._alturaTeclado;
            const anchoNegra = anchoBlanca * 0.62;
            const altoNegra = this._alturaTeclado * 0.63;

            global.BazilioMotor.TECLAS_88.forEach((t) => {
                if (!t.es_negra) {
                    this._geometriaTeclas.set(t.midi, {
                        x: t.whiteIndex * anchoBlanca,
                        w: anchoBlanca,
                        y: topTeclado,
                        h: this._alturaTeclado,
                        es_negra: false,
                        info: t,
                    });
                } else {
                    const x = (t.whiteIndexBelow + 1) * anchoBlanca - anchoNegra / 2;
                    this._geometriaTeclas.set(t.midi, {
                        x,
                        w: anchoNegra,
                        y: topTeclado,
                        h: altoNegra,
                        es_negra: true,
                        info: t,
                    });
                }
            });

            this.dibujar();
        }

        async reproducir() {
            if (this.reproduciendo) return;
            if (this.beatActual >= this.totalBeats) {
                this.reiniciar();
            }
            // Asegurar que todos los bancos acústicos (global y por canal) estén decodificados en RAM antes del primer pulso
            const instrumentosNecesarios = new Set([String(this.instrumento)]);
            if (!this.forzarInstrumentoGlobal) {
                for (const ev of this.eventos) {
                    if (typeof ev.instrumento === "number") {
                        instrumentosNecesarios.add(String(ev.instrumento));
                    }
                }
            }
            await Promise.all(
                Array.from(instrumentosNecesarios).map((instId) =>
                    global.BazilioMotor.audio.precargarInstrumento(instId)
                )
            );
            this.reproduciendo = true;
            this._ultimoFrameMs = performance.now();
            this._ultimoAudioSeg = global.BazilioMotor.audio.tiempoActualAudio();
            if (!this._timerAudioLookahead) {
                this._timerAudioLookahead = setInterval(() => this._tickRelojAudioHardware(), 22);
            }
            this._emitirEstado();
        }

        pausar() {
            this.reproduciendo = false;
            if (this._timerAudioLookahead) {
                clearInterval(this._timerAudioLookahead);
                this._timerAudioLookahead = null;
            }
            this._notasEsperadasPendientes.clear();
            this._emitirEstado();
        }

        alternarReproduccion() {
            if (this.reproduciendo) this.pausar();
            else this.reproducir();
        }

        reiniciar() {
            this.pausar();
            global.BazilioMotor.audio.silenciarTodo();
            this.beatActual = this.bucleActivo && this.bucleBeatA !== null ? this.bucleBeatA : -0.8;
            this._disparados.clear();
            this._notasEsperadasPendientes.clear();
            this._emitirEstado();
            this.dibujar();
        }

        irABeat(beat) {
            this.beatActual = Math.max(-0.8, Math.min(this.totalBeats, beat));
            this._disparados.clear();
            this.eventos.forEach((ev, idx) => {
                if (ev.beatInicio < this.beatActual - 0.05) {
                    this._disparados.add(idx);
                }
            });
            this._notasEsperadasPendientes.clear();
            this._emitirEstado();
            this.dibujar();
        }

        marcarBucleA() {
            this.bucleBeatA = Math.max(0, Math.floor(Math.max(0, this.beatActual)));
            if (this.bucleBeatB !== null && this.bucleBeatB <= this.bucleBeatA) {
                this.bucleBeatB = this.bucleBeatA + this.compasBeats;
            }
            this._emitirEstado();
            this.dibujar();
        }

        marcarBucleB() {
            const b = Math.max(1, Math.ceil(Math.max(1, this.beatActual)));
            if (this.bucleBeatA === null) this.bucleBeatA = 0;
            this.bucleBeatB = Math.max(this.bucleBeatA + 1, b);
            this.bucleActivo = true;
            this._emitirEstado();
            this.dibujar();
        }

        alternarBucle() {
            if (this.bucleBeatA === null || this.bucleBeatB === null) {
                this.bucleBeatA = 0;
                this.bucleBeatB = Math.min(this.totalBeats, this.compasBeats * 2);
            }
            this.bucleActivo = !this.bucleActivo;
            this._emitirEstado();
            this.dibujar();
        }

        limpiarBucle() {
            this.bucleActivo = false;
            this.bucleBeatA = null;
            this.bucleBeatB = null;
            this._emitirEstado();
            this.dibujar();
        }

        pulsarTeclaUsuario(midi, activa = true) {
            if (!this._geometriaTeclas.has(midi)) return;
            if (activa) {
                const g = this._geometriaTeclas.get(midi);
                const color = g.es_negra ? "#f59e0b" : "#10b981";
                this._teclasManualesActivas.set(midi, color);
                global.BazilioMotor.audio.tocarMidi(midi, 0.7, this.instrumento, 1.0);

                // Si Modo Espera está detenido aguardando esta tecla, desbloquearla
                if (this._notasEsperadasPendientes.has(midi)) {
                    this._notasEsperadasPendientes.delete(midi);
                    if (this._notasEsperadasPendientes.size === 0) {
                        this._ultimoFrameMs = performance.now();
                        this._ultimoAudioSeg = global.BazilioMotor.audio.tiempoActualAudio();
                    }
                }
            } else {
                this._teclasManualesActivas.delete(midi);
            }
            this._emitirEstado();
            this.dibujar();
        }

        _colorEvento(ev) {
            // Apartado 2.2 v2.3: Codificación Cromática a Doble Mano idéntica entre Partitura PDF y Piano Roll:
            // - Mano Izquierda (MI · Inferior): Azul cobalto (#3b82f6) en naturales; cian brillante (#06b6d4) en alteraciones # / b
            // - Mano Derecha (MD · Superior): Verde esmeralda (#10b981) en naturales; ámbar (#f59e0b) en alteraciones # / b
            if (ev.mano === "izquierda" || ev.canal === "fa" || ev.voz === "fa") {
                return ev.es_negra
                    ? { fill: "#06b6d4", border: "#67e8f9", glow: "rgba(6, 182, 212, 0.75)" }
                    : { fill: "#3b82f6", border: "#93c5fd", glow: "rgba(59, 130, 246, 0.70)" };
            }
            return ev.es_negra
                ? { fill: "#f59e0b", border: "#fde68a", glow: "rgba(245, 158, 11, 0.72)" }
                : { fill: "#10b981", border: "#6ee7b7", glow: "rgba(16, 185, 129, 0.68)" };
        }

        _hallarIndiceDesdeBeat(beatMin) {
            let lo = 0;
            let hi = this.eventos.length;
            while (lo < hi) {
                const mid = (lo + hi) >> 1;
                if (this.eventos[mid].beatInicio + 4.0 < beatMin) lo = mid + 1;
                else hi = mid;
            }
            return lo;
        }

        _tickRelojAudioHardware() {
            if (!this.reproduciendo) return;
            const audioMotor = global.BazilioMotor.audio;
            const ahoraAudio = audioMotor.tiempoActualAudio();
            if (typeof this._ultimoAudioSeg !== "number") {
                this._ultimoAudioSeg = ahoraAudio;
            }
            const dtSeg = Math.max(0, Math.min(0.12, ahoraAudio - this._ultimoAudioSeg));
            this._ultimoAudioSeg = ahoraAudio;

            if (this.modoEspera && this._notasEsperadasPendientes.size > 0) {
                return;
            }

            // Aplicar cambios dinámicos de tempo por compás (ej. Beethoven Virus: 160 -> 60 en c.135 -> 160 en c.138)
            if (Array.isArray(this.tempos) && this.tempos.length > 1) {
                const compasAct = Math.floor(Math.max(0, this.beatActual) / this.compasBeats) + 1;
                let bpmObjetivo = this.tempo;
                for (const t of this.tempos) {
                    if (t.compas <= compasAct && t.bpm >= 20 && t.bpm <= 300) {
                        bpmObjetivo = t.bpm;
                    }
                }
                if (bpmObjetivo !== this.tempo) {
                    this.tempo = bpmObjetivo;
                }
            }

            const beatsPorSeg = this.tempo / 60;
            const durBeatSeg = 60 / this.tempo;
            this.beatActual += dtSeg * beatsPorSeg;

            // Bucle A-B
            if (this.bucleActivo && this.bucleBeatB !== null && this.beatActual >= this.bucleBeatB) {
                this.beatActual = this.bucleBeatA || 0;
                this._disparados.clear();
                const stopIdx = this._hallarIndiceDesdeBeat(this.beatActual + 4.5);
                for (let i = 0; i < stopIdx && i < this.eventos.length; i++) {
                    if (this.eventos[i].beatInicio < this.beatActual - 0.02) this._disparados.add(i);
                }
            }

            if (this.modoEspera) {
                const startIdx = this._hallarIndiceDesdeBeat(this.beatActual - 0.5);
                let primerBeat = null;
                const grupoPulso = [];
                for (let idx = startIdx; idx < this.eventos.length; idx++) {
                    const ev = this.eventos[idx];
                    if (ev.beatInicio > this.beatActual) break;
                    if (!this._disparados.has(idx)) {
                        if (primerBeat === null) primerBeat = ev.beatInicio;
                        if (Math.abs(ev.beatInicio - primerBeat) <= 0.04) {
                            grupoPulso.push({ ev, idx });
                        }
                    }
                }
                if (grupoPulso.length > 0) {
                    let bloqueo = false;
                    grupoPulso.forEach(({ ev, idx }) => {
                        this._disparados.add(idx);
                        const canalActivo = (ev.canal === "sol" && !this.silenciarSol) || (ev.canal === "fa" && !this.silenciarFa);
                        if (canalActivo) {
                            this._notasEsperadasPendientes.add(ev.midi);
                            bloqueo = true;
                        }
                    });
                    if (bloqueo) {
                        this.beatActual = primerBeat;
                    }
                }
            } else {
                // Planificador Lookahead (125 ms por delante en el reloj de hardware de Web Audio):
                // Garantiza precisión de sub-milisegundo en semicorcheas rápidas a 160 BPM aunque la UI dibuje páginas PDF
                const lookaheadBeats = 0.125 * beatsPorSeg;
                const limiteBeat = this.bucleActivo && this.bucleBeatB !== null
                    ? Math.min(this.bucleBeatB - 0.001, this.beatActual + lookaheadBeats)
                    : this.beatActual + lookaheadBeats;

                const startIdx = this._hallarIndiceDesdeBeat(this.beatActual - 0.6);
                const porProgramar = [];
                for (let idx = startIdx; idx < this.eventos.length; idx++) {
                    const ev = this.eventos[idx];
                    if (ev.beatInicio > limiteBeat) break;
                    if (!this._disparados.has(idx)) {
                        porProgramar.push({ ev, idx });
                    }
                }

                // Agrupar notas simultáneas del mismo pulso para calcular su densidad exacta de acorde
                let p = 0;
                while (p < porProgramar.length) {
                    const bRef = porProgramar[p].ev.beatInicio;
                    let q = p + 1;
                    while (q < porProgramar.length && Math.abs(porProgramar[q].ev.beatInicio - bRef) <= 0.02) {
                        q++;
                    }
                    const densidadPulso = q - p;
                    const offsetSeg = Math.max(0, (bRef - this.beatActual) * durBeatSeg);
                    const whenExacto = ahoraAudio + offsetSeg;

                    for (let k = p; k < q; k++) {
                        const { ev, idx } = porProgramar[k];
                        this._disparados.add(idx);
                        const canalActivo = (ev.canal === "sol" && !this.silenciarSol) || (ev.canal === "fa" && !this.silenciarFa);
                        if (canalActivo) {
                            const vel = typeof ev.velocidad === "number" ? ev.velocidad : 1.0;
                            const baseGain = (ev.canal === "fa" ? 0.85 : 1.0) * vel;
                            const instEvento = (!this.forzarInstrumentoGlobal && typeof ev.instrumento === "number")
                                ? String(ev.instrumento)
                                : this.instrumento;
                            audioMotor.tocarMidi(
                                ev.midi,
                                Math.max(0.16, ev.duracionBeats * durBeatSeg),
                                instEvento,
                                baseGain,
                                densidadPulso,
                                whenExacto
                            );
                        }
                    }
                    p = q;
                }
            }

            if (this.beatActual >= this.totalBeats + 0.6) {
                this.pausar();
            }
        }

        _bucleAnimacion() {
            if (this.reproduciendo) {
                this._tickRelojAudioHardware();
                this._emitirEstado();
                this.dibujar();
            }
            requestAnimationFrame(this._bucleAnimacion);
        }

        _emitirEstado() {
            const beatPos = Math.max(0, this.beatActual);
            const compas = Math.floor(beatPos / this.compasBeats) + 1;
            const pulso = (Math.floor(beatPos) % this.compasBeats) + 1;
            const segTranscurridos = Math.max(0, beatPos * (60 / this.tempo));

            const activas = [];
            const eventosEnEspera = [];
            const startIdx = this._hallarIndiceDesdeBeat(this.beatActual - 4.2);
            for (let i = startIdx; i < this.eventos.length; i++) {
                const ev = this.eventos[i];
                if (ev.beatInicio > this.beatActual + 0.25) break;
                const canalOk = (ev.canal === "sol" && !this.silenciarSol) || (ev.canal === "fa" && !this.silenciarFa);
                if (!canalOk) continue;
                if (this._notasEsperadasPendientes.has(ev.midi) && Math.abs(ev.beatInicio - this.beatActual) < 0.15) {
                    eventosEnEspera.push(ev);
                } else if (this.beatActual >= ev.beatInicio && this.beatActual <= ev.beatInicio + ev.duracionBeats) {
                    activas.push(ev);
                }
            }
            this._teclasManualesActivas.forEach((_c, midi) => {
                const t = global.BazilioMotor.MAPA_MIDI_TECLA.get(midi);
                if (t) activas.push(t);
            });

            this.onEstadoCambio({
                reproduciendo: this.reproduciendo,
                beatActual: this.beatActual,
                totalBeats: this.totalBeats,
                tempo: this.tempo,
                compas,
                pulso,
                compasBeats: this.compasBeats,
                segTranscurridos,
                notasActivas: activas,
                eventosEnEspera,
                esperandoMidi: Array.from(this._notasEsperadasPendientes),
            });
        }

        dibujar() {
            const ctx = this.ctx;
            const W = this._anchoCss || 800;
            const H = this._altoCss || 300;
            const topTeclado = H - this._alturaTeclado;
            const styles = getComputedStyle(document.documentElement);

            const rollBg = styles.getPropertyValue("--roll-bg").trim() || "#070b13";
            const laneAlt = styles.getPropertyValue("--roll-lane-alt").trim() || "#0b111d";
            const laneLine = styles.getPropertyValue("--roll-lane-line").trim() || "#131c2e";
            const beatLine = styles.getPropertyValue("--roll-beat-line").trim() || "#1a263d";
            const barLine = styles.getPropertyValue("--roll-bar-line").trim() || "#334669";
            const rollText = styles.getPropertyValue("--roll-text").trim() || "#94a3b8";

            // 1. Fondo del lienzo superior (Cascada del Piano Roll)
            ctx.fillStyle = rollBg;
            ctx.fillRect(0, 0, W, topTeclado);

            // Carriles verticales 1:1 por octava y tecla
            this._geometriaTeclas.forEach((g) => {
                if (!g.es_negra) {
                    if (g.info.octava % 2 === 1) {
                        ctx.fillStyle = laneAlt;
                        ctx.fillRect(g.x, 0, g.w, topTeclado);
                    }
                    ctx.strokeStyle = g.info.letra_base === "C" ? barLine : laneLine;
                    ctx.lineWidth = g.info.letra_base === "C" ? 1.2 : 0.6;
                    ctx.beginPath();
                    ctx.moveTo(g.x, 0);
                    ctx.lineTo(g.x, topTeclado);
                    ctx.stroke();
                }
            });

            // 2. Rejilla rítmica horizontal y líneas de compás descendentes
            const beatsVisiblesArriba = topTeclado / this._pxPorBeat;
            const minBeat = Math.max(0, Math.floor(this.beatActual));
            const maxBeat = Math.min(this.totalBeats + 4, Math.ceil(this.beatActual + beatsVisiblesArriba + 1));

            // Sombra de bucle A-B si está configurado
            if (this.bucleBeatA !== null && this.bucleBeatB !== null) {
                const yA = topTeclado - (this.bucleBeatA - this.beatActual) * this._pxPorBeat;
                const yB = topTeclado - (this.bucleBeatB - this.beatActual) * this._pxPorBeat;
                const yTopLoop = Math.max(0, Math.min(topTeclado, yB));
                const yBotLoop = Math.max(0, Math.min(topTeclado, yA));
                if (yBotLoop > yTopLoop) {
                    ctx.fillStyle = "rgba(16, 185, 129, 0.08)";
                    ctx.fillRect(0, yTopLoop, W, yBotLoop - yTopLoop);
                }
            }

            for (let b = minBeat; b <= maxBeat; b++) {
                const y = topTeclado - (b - this.beatActual) * this._pxPorBeat;
                if (y < 0 || y > topTeclado) continue;
                const esCompas = b % this.compasBeats === 0;
                ctx.strokeStyle = esCompas ? barLine : beatLine;
                ctx.lineWidth = esCompas ? 1.6 : 0.8;
                ctx.beginPath();
                ctx.moveTo(0, y);
                ctx.lineTo(W, y);
                ctx.stroke();

                if (esCompas) {
                    const numCompas = Math.floor(b / this.compasBeats) + 1;
                    ctx.fillStyle = rollText;
                    ctx.font = "bold 11px monospace";
                    ctx.fillText(`Compás ${numCompas}`, 8, y - 5);
                }
            }

            // 3. Bloques verticales descendentes con recorte binario O(log N + K) y cero shadowBlur costoso (60 FPS constantes)
            const teclasImpactadas = new Map();
            const startDrawIdx = this._hallarIndiceDesdeBeat(this.beatActual - 4.2);
            const maxBeatVisible = this.beatActual + beatsVisiblesArriba + 1.2;

            for (let i = startDrawIdx; i < this.eventos.length; i++) {
                const ev = this.eventos[i];
                if (ev.beatInicio > maxBeatVisible) break;
                if ((ev.canal === "sol" && this.silenciarSol) || (ev.canal === "fa" && this.silenciarFa)) {
                    continue;
                }
                const g = this._geometriaTeclas.get(ev.midi);
                if (!g) continue;

                const yBot = topTeclado - (ev.beatInicio - this.beatActual) * this._pxPorBeat;
                const yTop = topTeclado - (ev.beatInicio + ev.duracionBeats - this.beatActual) * this._pxPorBeat;
                if (yBot < -10 || yTop > topTeclado + 6) continue;

                const drawTop = Math.max(0, yTop);
                const drawBot = Math.min(topTeclado, yBot);
                const drawH = drawBot - drawTop;
                const enImpacto = this.beatActual >= ev.beatInicio && this.beatActual <= ev.beatInicio + ev.duracionBeats;
                const colores = this._colorEvento(ev);

                if (enImpacto) {
                    teclasImpactadas.set(ev.midi, colores);
                }

                if (drawH > 1) {
                    const padX = g.es_negra ? 0.8 : 1.4;
                    const rx = g.x + padX;
                    const rw = Math.max(3, g.w - padX * 2);

                    ctx.fillStyle = colores.fill;
                    ctx.strokeStyle = enImpacto ? "#ffffff" : colores.border;
                    ctx.lineWidth = enImpacto ? 1.8 : 1;
                    ctx.beginPath();
                    ctx.roundRect(rx, drawTop, rw, drawH, Math.min(5, rw / 2));
                    ctx.fill();
                    ctx.stroke();

                    if (rw >= 16 && drawH >= 18) {
                        ctx.fillStyle = ev.es_negra ? "#090d16" : "#ffffff";
                        ctx.font = "bold 10px monospace";
                        ctx.fillText(ev.original || ev.nombre, rx + 2, drawBot - 5);
                    }
                }
            }

            // Sumar teclas pulsadas manualmente por el usuario o WebMIDI
            this._teclasManualesActivas.forEach((colorHex, midi) => {
                teclasImpactadas.set(midi, { fill: colorHex, glow: "rgba(16, 185, 129, 0.75)" });
            });

            // Línea luminosa de impacto sobre las 88 teclas
            ctx.strokeStyle = "#10b981";
            ctx.lineWidth = 2.2;
            ctx.beginPath();
            ctx.moveTo(0, topTeclado);
            ctx.lineTo(W, topTeclado);
            ctx.stroke();

            // 4. Base acoplada: Las 88 Teclas Completas (Primero las 52 blancas, luego las 36 negras)
            const kwTop = styles.getPropertyValue("--key-white-top").trim() || "#fffffd";
            const kwBot = styles.getPropertyValue("--key-white-bot").trim() || "#e5e9f0";
            const kwBorder = styles.getPropertyValue("--key-white-border").trim() || "#94a3b8";
            const kbTop = styles.getPropertyValue("--key-black-top").trim() || "#22262e";
            const kbBot = styles.getPropertyValue("--key-black-bot").trim() || "#090c12";
            const kbBorder = styles.getPropertyValue("--key-black-border").trim() || "#020408";

            // 4a. 52 teclas blancas
            this._geometriaTeclas.forEach((g, midi) => {
                if (g.es_negra) return;
                const impacto = teclasImpactadas.get(midi);
                const esperando = this._notasEsperadasPendientes.has(midi);

                ctx.save();
                if (impacto) {
                    ctx.fillStyle = impacto.fill;
                } else if (esperando) {
                    ctx.fillStyle = "#f43f5e";
                } else {
                    const grad = ctx.createLinearGradient(0, g.y, 0, g.y + g.h);
                    grad.addColorStop(0, kwTop);
                    grad.addColorStop(1, kwBot);
                    ctx.fillStyle = grad;
                }

                ctx.strokeStyle = kwBorder;
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.roundRect(g.x + 0.5, g.y, Math.max(2, g.w - 1), g.h - 1, [0, 0, 4, 4]);
                ctx.fill();
                ctx.stroke();
                ctx.restore();

                // Etiquetas de octava (C1..C8 y A0) o todas las blancas si hay espacio
                const mostrarTexto = g.info.letra_base === "C" || g.info.nombre === "A0" || g.w >= 22;
                if (mostrarTexto && g.w >= 11) {
                    ctx.fillStyle = impacto ? "#ffffff" : (g.info.nombre === "C4" ? "#0284c7" : "#334155");
                    ctx.font = `${g.info.letra_base === "C" ? "bold " : ""}${g.w >= 24 ? 11 : 9}px monospace`;
                    ctx.textAlign = "center";
                    ctx.fillText(
                        g.w >= 24 ? g.info.nombre : (g.info.letra_base === "C" ? g.info.nombre : g.info.letra_base),
                        g.x + g.w / 2,
                        g.y + g.h - 8
                    );
                    ctx.textAlign = "left";
                }
            });

            // 4b. 36 teclas negras
            this._geometriaTeclas.forEach((g, midi) => {
                if (!g.es_negra) return;
                const impacto = teclasImpactadas.get(midi);
                const esperando = this._notasEsperadasPendientes.has(midi);

                ctx.save();
                if (impacto) {
                    ctx.fillStyle = impacto.fill;
                } else if (esperando) {
                    ctx.fillStyle = "#f43f5e";
                } else {
                    const grad = ctx.createLinearGradient(0, g.y, 0, g.y + g.h);
                    grad.addColorStop(0, kbTop);
                    grad.addColorStop(1, kbBot);
                    ctx.fillStyle = grad;
                }

                ctx.strokeStyle = kbBorder;
                ctx.lineWidth = 1;
                ctx.beginPath();
                ctx.roundRect(g.x, g.y, Math.max(2, g.w), g.h, [0, 0, 3, 3]);
                ctx.fill();
                ctx.stroke();
                ctx.restore();

                if (g.w >= 16) {
                    ctx.fillStyle = impacto ? "#090d16" : "#fbbf24";
                    ctx.font = "bold 8.5px monospace";
                    ctx.textAlign = "center";
                    ctx.fillText(g.info.nombre.replace(/\d/, ""), g.x + g.w / 2, g.y + g.h - 6);
                    ctx.textAlign = "left";
                }
            });
        }

        _hallarTeclaEnPunto(mx, my) {
            const topTeclado = this._altoCss - this._alturaTeclado;
            if (my < topTeclado) return null;
            // Primero revisar las teclas negras (están encima)
            for (const [midi, g] of this._geometriaTeclas.entries()) {
                if (g.es_negra && mx >= g.x && mx <= g.x + g.w && my >= g.y && my <= g.y + g.h) {
                    return midi;
                }
            }
            for (const [midi, g] of this._geometriaTeclas.entries()) {
                if (!g.es_negra && mx >= g.x && mx <= g.x + g.w && my >= g.y && my <= g.y + g.h) {
                    return midi;
                }
            }
            return null;
        }

        _vincularEventos() {
            let midiPulsadoRaton = null;

            const obtenerCoords = (ev) => {
                const rect = this.canvas.getBoundingClientRect();
                return {
                    x: ev.clientX - rect.left,
                    y: ev.clientY - rect.top,
                };
            };

            this.canvas.addEventListener("mousedown", (ev) => {
                const { x, y } = obtenerCoords(ev);
                const topTeclado = this._altoCss - this._alturaTeclado;
                if (y >= topTeclado) {
                    const midi = this._hallarTeclaEnPunto(x, y);
                    if (midi !== null) {
                        midiPulsadoRaton = midi;
                        this.pulsarTeclaUsuario(midi, true);
                    }
                } else {
                    // Clic en el lienzo del Piano Roll permite desplazarse al pulso clicado
                    const deltaBeats = (topTeclado - y) / this._pxPorBeat;
                    this.irABeat(this.beatActual + deltaBeats - 0.5);
                }
            });

            this.canvas.addEventListener("mousemove", (ev) => {
                if (midiPulsadoRaton === null) return;
                const { x, y } = obtenerCoords(ev);
                const nuevoMidi = this._hallarTeclaEnPunto(x, y);
                if (nuevoMidi !== midiPulsadoRaton) {
                    this.pulsarTeclaUsuario(midiPulsadoRaton, false);
                    midiPulsadoRaton = nuevoMidi;
                    if (nuevoMidi !== null) this.pulsarTeclaUsuario(nuevoMidi, true);
                }
            });

            const soltarRaton = () => {
                if (midiPulsadoRaton !== null) {
                    this.pulsarTeclaUsuario(midiPulsadoRaton, false);
                    midiPulsadoRaton = null;
                }
            };
            window.addEventListener("mouseup", soltarRaton);
            window.addEventListener("resize", () => this.redimensionar());

            // Atajos de teclado de computadora centrados en C4 (MIDI 60..76)
            const mapaPC = {
                a: 60, w: 61, s: 62, e: 63, d: 64, f: 65, t: 66,
                g: 67, y: 68, h: 69, u: 70, j: 71, k: 72, o: 73, l: 74, p: 75,
            };
            window.addEventListener("keydown", (ev) => {
                if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) return;
                if (ev.code === "Space") {
                    ev.preventDefault();
                    this.alternarReproduccion();
                    return;
                }
                const midi = mapaPC[ev.key.toLowerCase()];
                if (midi && !ev.repeat) {
                    this.pulsarTeclaUsuario(midi, true);
                }
            });
            window.addEventListener("keyup", (ev) => {
                const midi = mapaPC[ev.key.toLowerCase()];
                if (midi) {
                    this.pulsarTeclaUsuario(midi, false);
                }
            });
        }
    }

    global.PianoRoll88 = PianoRoll88;
})(window);
