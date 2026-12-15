/* ==========================================================================
   Apartado 3 & Paso 4: Guardado Local Offline (BazilioPianoDB_v23)
   - IndexedDB (BazilioPianoDB_v23 con compatibilidad BazilioPianoDB_v22):
     almacena el archivo binario .pdf, el arreglo de eventos polifónicos a
     doble mano con coordenadas pdf_rect, mapas de tempo, notas MIDI, código
     fuente .bzl, etiquetas de estudio y marcadores de bucle A-B.
   - LocalStorage: tema activo (claro/oscuro), zoom PDF, última partitura,
     tempo e instrumento.
   - Exportación e importación de respaldos portátiles (.json) sin nube.
   ========================================================================== */

(function (global) {
    const DB_NAME = "BazilioPianoDB_v23";
    const LEGACY_DB_NAME = "BazilioPianoDB_v22";
    const DB_VERSION = 1;
    const STORE_OBRAS = "partituras";

    function abrirDB(nombre = DB_NAME) {
        return new Promise((resolve, reject) => {
            if (!global.indexedDB) {
                reject(new Error("IndexedDB no disponible"));
                return;
            }
            const req = global.indexedDB.open(nombre, DB_VERSION);
            req.onupgradeneeded = (ev) => {
                const db = ev.target.result;
                if (!db.objectStoreNames.contains(STORE_OBRAS)) {
                    db.createObjectStore(STORE_OBRAS, { keyPath: "id" });
                }
            };
            req.onsuccess = () => resolve(req.result);
            req.onerror = () => reject(req.error);
        });
    }

    function blobABase64(blob) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onloadend = () => resolve(reader.result);
            reader.onerror = reject;
            reader.readAsDataURL(blob);
        });
    }

    const LocalDB = {
        async listarObras() {
            try {
                const db = await abrirDB();
                return await new Promise((resolve, reject) => {
                    const tx = db.transaction(STORE_OBRAS, "readonly");
                    const req = tx.objectStore(STORE_OBRAS).getAll();
                    req.onsuccess = () => resolve(req.result || []);
                    req.onerror = () => reject(req.error);
                });
            } catch {
                return [];
            }
        },

        async obtenerObra(id) {
            try {
                const db = await abrirDB();
                return await new Promise((resolve, reject) => {
                    const tx = db.transaction(STORE_OBRAS, "readonly");
                    const req = tx.objectStore(STORE_OBRAS).get(id);
                    req.onsuccess = () => resolve(req.result || null);
                    req.onerror = () => reject(req.error);
                });
            } catch {
                return null;
            }
        },

        async guardarObra(obra) {
            const registro = {
                id: obra.id,
                version: "2.3",
                motorScoreVersion: obra.motorScoreVersion || "",
                titulo: obra.titulo || "Partitura",
                archivoServidor: obra.archivoServidor || null,
                pdfUrlServidor: obra.pdfUrlServidor || null,
                pdfDataUrl: obra.pdfDataUrl || null,
                midDataUrl: obra.midDataUrl || null,
                codigoBzl: obra.codigoBzl || "",
                notasTexto: obra.notasTexto || "",
                compas: obra.compas || "4/4",
                tempos: Array.isArray(obra.tempos) ? obra.tempos : [],
                eventos: Array.isArray(obra.eventos) ? obra.eventos : [],
                tempo: obra.tempo || 120,
                instrumento: obra.instrumento || "piano",
                multicanal: Boolean(obra.multicanal),
                canalesResumen: Array.isArray(obra.canalesResumen) ? obra.canalesResumen : [],
                midiInfo: obra.midiInfo || null,
                lyUrl: obra.lyUrl || null,
                midUrl: obra.midUrl || null,
                etiqueta: obra.etiqueta || "",
                bucleA: typeof obra.bucleA === "number" ? obra.bucleA : null,
                bucleB: typeof obra.bucleB === "number" ? obra.bucleB : null,
                tiempoPracticaSeg: obra.tiempoPracticaSeg || 0,
                actualizadoEn: Date.now(),
            };
            try {
                const db = await abrirDB();
                await new Promise((resolve, reject) => {
                    const tx = db.transaction(STORE_OBRAS, "readwrite");
                    tx.objectStore(STORE_OBRAS).put(registro);
                    tx.oncomplete = () => resolve(true);
                    tx.onerror = () => reject(tx.error);
                });
            } catch {}
            return registro;
        },

        async eliminarObra(id) {
            try {
                const db = await abrirDB();
                await new Promise((resolve, reject) => {
                    const tx = db.transaction(STORE_OBRAS, "readwrite");
                    tx.objectStore(STORE_OBRAS).delete(id);
                    tx.oncomplete = () => resolve(true);
                    tx.onerror = () => reject(tx.error);
                });
            } catch {}
        },

        obtenerFuentePdf(obra) {
            if (!obra) return null;
            return obra.pdfDataUrl || obra.pdfUrlServidor || null;
        },

        async cachearPdfDesdeUrl(url) {
            if (!url) return null;
            try {
                const resp = await fetch(url);
                if (!resp.ok) return null;
                const blob = await resp.blob();
                return await blobABase64(blob);
            } catch {
                return null;
            }
        },

        async exportarRespaldoPortatil() {
            const obras = await this.listarObras();
            const paquete = {
                version: "2.2",
                db: DB_NAME,
                exportadoEn: new Date().toISOString(),
                preferencias: Preferencias.exportarTodas(),
                partituras: obras,
            };
            const blob = new Blob([JSON.stringify(paquete, null, 2)], { type: "application/json" });
            const url = URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `respaldo_bazilio_v22_${new Date().toISOString().slice(0, 10)}.json`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            setTimeout(() => URL.revokeObjectURL(url), 1500);
        },

        async restaurarRespaldoPortatil(archivoJson) {
            const texto = await archivoJson.text();
            const paquete = JSON.parse(texto);
            if (!paquete || !Array.isArray(paquete.partituras)) {
                throw new Error("El archivo no es un respaldo válido de la plataforma.");
            }
            if (paquete.preferencias) {
                Preferencias.importarTodas(paquete.preferencias);
            }
            for (const obra of paquete.partituras) {
                if (obra && obra.id) {
                    await this.guardarObra(obra);
                }
            }
            return paquete.partituras.length;
        },
    };

    const Preferencias = {
        getTema() {
            return localStorage.getItem("bz22_tema") || "dark";
        },
        setTema(t) {
            const val = t === "light" ? "light" : "dark";
            localStorage.setItem("bz22_tema", val);
            document.documentElement.setAttribute("data-theme", val);
        },
        getUltimaPartituraId() {
            return localStorage.getItem("bz22_ultima_partitura") || "";
        },
        setUltimaPartituraId(id) {
            localStorage.setItem("bz22_ultima_partitura", id || "");
        },
        getZoomPdf() {
            const z = parseInt(localStorage.getItem("bz22_zoom_pdf") || "100", 10);
            return Math.max(60, Math.min(180, z || 100));
        },
        setZoomPdf(z) {
            localStorage.setItem("bz22_zoom_pdf", String(Math.max(60, Math.min(180, parseInt(z, 10) || 100))));
        },
        getTempo() {
            const t = parseInt(localStorage.getItem("bz22_tempo") || "120", 10);
            return t >= 20 && t <= 300 ? t : 120;
        },
        setTempo(bpm) {
            localStorage.setItem("bz22_tempo", String(bpm));
        },
        getInstrumento() {
            return localStorage.getItem("bz22_instrumento") || "piano";
        },
        setInstrumento(inst) {
            localStorage.setItem("bz22_instrumento", String(inst));
        },
        getModoEncuadre88() {
            return localStorage.getItem("bz22_encuadre_88") || "ajustar";
        },
        setModoEncuadre88(modo) {
            localStorage.setItem("bz22_encuadre_88", modo);
        },
        exportarTodas() {
            return {
                tema: this.getTema(),
                ultimaPartitura: this.getUltimaPartituraId(),
                zoomPdf: this.getZoomPdf(),
                tempo: this.getTempo(),
                instrumento: this.getInstrumento(),
                encuadre88: this.getModoEncuadre88(),
            };
        },
        importarTodas(p) {
            if (p.tema) this.setTema(p.tema);
            if (p.ultimaPartitura) this.setUltimaPartituraId(p.ultimaPartitura);
            if (p.zoomPdf) this.setZoomPdf(p.zoomPdf);
            if (p.tempo) this.setTempo(p.tempo);
            if (p.instrumento !== undefined) this.setInstrumento(p.instrumento);
            if (p.encuadre88) this.setModoEncuadre88(p.encuadre88);
        },
    };

    Preferencias.setTema(Preferencias.getTema());

    global.BazilioStorage = {
        DB_NAME,
        LocalDB,
        Preferencias,
        blobABase64,
    };
})(window);
