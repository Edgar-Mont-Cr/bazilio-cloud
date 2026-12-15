#!/usr/bin/env python3
"""
Motor de Modelado Acústico Físico de Estudio (Bazilio Audio HQ)
Genera bancos estéreo WAV a 44.1 kHz (45 anclas, cada 2 semitonos desde A0=21 hasta C8=108)
para los instrumentos acústicos y orquestales General MIDI que no están grabados en
freepats-general-midi.sf2 (Violín, Viola, Violonchelo, Contrabajo, Ensamble de Cuerdas,
Pizzicato, Trompeta, Trombón, Tuba, Corno Francés, Flauta, Piccolo, Oboe, Corno Inglés,
Fagot, Clavecín, Marimba, Vibráfono, Celesta, Glockenspiel, Caja Musical, Acordeón,
Armónica, Bandoneón, Bajo Acústico, Coro humano, Sitar, Banjo, Steel Drums, etc.).
"""

import math
import sys
import wave
import numpy as np

SR = 44100
SLOT_SEC = 2.4
ANCLAS_HQ = list(range(21, 109, 2)) + [108]  # 45 anclas: 21, 23, ..., 107, 108 (máx ±1 semitono)


def _ganancia_formante(freq_hz, formantes):
    """Evalúa la respuesta de amplitud de una caja de resonancia acústica (suma de picos resonantes)."""
    acc = 0.12
    for f_centro, ancho_bw, amp in formantes:
        d = (freq_hz - f_centro) / max(20.0, ancho_bw)
        acc += amp / (1.0 + d * d)
    return acc


def _sintetizar_nota_estereo(inst_num, midi_num, n_samples):
    t = np.arange(n_samples, dtype=np.float32) / SR
    f0 = 440.0 * (2.0 ** ((midi_num - 69.0) / 12.0))
    nyquist = SR * 0.46
    rng = np.random.default_rng(inst_num * 1000 + midi_num)

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)

    # ------------------------------------------------------------------
    # 1. CUERDAS FROTADAS SOLISTAS Y ENSAMBLE (40..44, 48, 49, 110)
    # ------------------------------------------------------------------
    if inst_num in (40, 41, 42, 43, 44, 48, 49, 110):
        if inst_num in (40, 110):  # Violín / Fiddle
            formantes = [(278, 55, 1.15), (465, 85, 1.30), (960, 180, 0.85), (2350, 550, 1.05), (3400, 650, 0.45)]
            atk, rel = 0.045, 0.28
            voces = [(-1.8, 5.6, 0.0055, 0.65), (1.8, 5.8, 0.0050, 0.35)]
        elif inst_num == 41:  # Viola
            formantes = [(225, 50, 1.25), (380, 75, 1.30), (820, 160, 0.90), (1650, 420, 0.85)]
            atk, rel = 0.052, 0.30
            voces = [(-2.0, 5.3, 0.0052, 0.62), (2.0, 5.5, 0.0048, 0.38)]
        elif inst_num == 42:  # Violonchelo (Cello)
            formantes = [(102, 35, 1.40), (208, 55, 1.35), (465, 110, 1.05), (1120, 280, 0.80)]
            atk, rel = 0.060, 0.34
            voces = [(-2.2, 5.0, 0.0052, 0.60), (2.2, 5.2, 0.0048, 0.40)]
        elif inst_num == 43:  # Contrabajo
            formantes = [(64, 26, 1.50), (132, 42, 1.35), (310, 90, 0.90), (720, 200, 0.45)]
            atk, rel = 0.072, 0.36
            voces = [(-2.5, 4.6, 0.0040, 0.58), (2.5, 4.8, 0.0040, 0.42)]
        else:  # 44 Tremolo, 48/49 String Ensemble 1 & 2
            formantes = [(140, 60, 1.15), (290, 90, 1.25), (520, 140, 1.10), (1450, 420, 0.90), (2600, 650, 0.55)]
            atk = 0.075 if inst_num != 49 else 0.14
            rel = 0.40
            voces = [
                (-9.5, 4.9, 0.0048, 0.85),
                (-4.2, 5.3, 0.0052, 0.70),
                (-1.1, 5.7, 0.0045, 0.55),
                (1.4, 5.1, 0.0050, 0.45),
                (4.8, 5.5, 0.0048, 0.30),
                (10.2, 5.9, 0.0044, 0.15),
            ]

        dur_arco = SLOT_SEC - 0.38
        env = np.ones_like(t)
        m_atk = t < atk
        env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
        m_rel = t > dur_arco
        env[m_rel] = np.exp(-(t[m_rel] - dur_arco) / max(0.08, rel * 0.45))

        if inst_num == 44:  # Tremolo de arco rápido (11.5 Hz)
            env *= 0.72 + 0.28 * np.sin(2.0 * np.pi * 11.5 * t)

        # Envolvente de entrada gradual del vibrato (como un violinista real)
        vib_env = np.clip((t - 0.14) / 0.22, 0.0, 1.0)
        max_h = min(26, int(nyquist / f0))

        for cents, vib_hz, vib_depth, pan_l in voces:
            f_voz = f0 * (2.0 ** (cents / 1200.0))
            fase_vib = vib_env * (vib_depth * f_voz / vib_hz) * np.sin(2.0 * np.pi * vib_hz * t + rng.uniform(0, 6.28))
            fase_base = 2.0 * np.pi * (f_voz * t + fase_vib / (2.0 * np.pi))
            onda = np.zeros_like(t)
            for h in range(1, max_h + 1):
                fh = f_voz * h
                if fh >= nyquist:
                    break
                amp_h = ((-1.0) ** (h + 1)) * (_ganancia_formante(fh, formantes) / (h ** 1.08))
                onda += amp_h * np.sin(h * fase_base + rng.uniform(0, 0.35))
            pan_r = math.sqrt(max(0.0, 1.0 - pan_l * pan_l))
            left += onda * pan_l
            right += onda * pan_r

        # Fricción sutil de resina del arco en los primeros 38 ms
        ruido_arco = rng.normal(0.0, 0.035, n_samples).astype(np.float32) * np.exp(-t / 0.032)
        left = (left + ruido_arco) * env
        right = (right + ruido_arco * 0.9) * env

    # ------------------------------------------------------------------
    # 2. CUERDAS PIZZICATO Y BAJO ACÚSTICO CONTRABAJO (32, 34, 35, 36, 37, 45)
    # ------------------------------------------------------------------
    elif inst_num in (32, 34, 35, 36, 37, 45):
        es_pizz = inst_num == 45
        decay_base = 0.26 if es_pizz else 0.95
        formantes = (
            [(190, 65, 1.25), (440, 120, 1.15), (1050, 280, 0.70)]
            if es_pizz
            else [(72, 30, 1.55), (155, 50, 1.40), (380, 110, 0.95), (950, 260, 0.55 if inst_num in (34, 36, 37) else 0.25)]
        )
        max_h = min(18, int(nyquist / f0))
        sig = np.zeros_like(t)
        for h in range(1, max_h + 1):
            fh = f0 * h
            if fh >= nyquist:
                break
            tau_h = decay_base / (1.0 + 0.38 * (h - 1))
            amp_h = _ganancia_formante(fh, formantes) / (h ** 1.15)
            sig += amp_h * np.exp(-t / tau_h) * np.sin(2.0 * np.pi * fh * t)
        golpe_dedo = rng.normal(0.0, 0.06, n_samples).astype(np.float32) * np.exp(-t / 0.008)
        atk_env = 1.0 - np.exp(-t / 0.0025)
        sig = (sig + golpe_dedo) * atk_env
        left, right = sig * 0.82, sig * 0.78

    # ------------------------------------------------------------------
    # 3. METALES ORQUESTALES REALES (56 Trompeta, 57 Trombón, 58 Tuba, 59 Sordina, 60 Corno, 61 Sección)
    # ------------------------------------------------------------------
    elif inst_num in (55, 56, 57, 58, 59, 60, 61):
        if inst_num == 56:  # Trompeta
            formantes = [(1180, 320, 1.45), (2450, 520, 1.15), (3600, 700, 0.55)]
            atk, brillo_exp = 0.024, 1.02
            voces = [(0.0, 0.58)]
        elif inst_num == 59:  # Trompeta con sordina Harmon
            formantes = [(1850, 300, 1.10), (2750, 420, 1.65), (3900, 600, 0.80)]
            atk, brillo_exp = 0.018, 0.92
            voces = [(0.0, 0.55)]
        elif inst_num == 57:  # Trombón
            formantes = [(640, 210, 1.45), (1380, 360, 1.15), (2300, 500, 0.50)]
            atk, brillo_exp = 0.032, 1.12
            voces = [(0.0, 0.56)]
        elif inst_num == 60:  # Corno Francés / Trompa
            formantes = [(360, 130, 1.55), (750, 220, 1.25), (1400, 350, 0.42)]
            atk, brillo_exp = 0.042, 1.32
            voces = [(-1.5, 0.60), (1.5, 0.40)]
        elif inst_num == 58:  # Tuba
            formantes = [(210, 85, 1.60), (490, 160, 1.20), (980, 260, 0.35)]
            atk, brillo_exp = 0.048, 1.38
            voces = [(0.0, 0.55)]
        else:  # 61 Brass Section / 55 Orchestra Hit
            formantes = [(580, 220, 1.25), (1220, 360, 1.35), (2400, 550, 0.90)]
            atk, brillo_exp = 0.028, 1.05
            voces = [(-6.0, 0.80), (-1.8, 0.60), (2.1, 0.40), (6.5, 0.20)]

        dur_sost = 0.55 if inst_num == 55 else (SLOT_SEC - 0.35)
        env = np.ones_like(t)
        m_atk = t < atk
        env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
        # Ligerísimo pico de ataque de labio ("brass blip") en los primeros 55 ms
        bloom = 1.0 + 0.28 * np.exp(-np.maximum(0.0, t - atk * 0.7) / 0.055)
        m_rel = t > dur_sost
        env[m_rel] = np.exp(-(t[m_rel] - dur_sost) / 0.11)

        vib = np.clip((t - 0.20) / 0.20, 0.0, 1.0) * 0.0032 * np.sin(2.0 * np.pi * 5.2 * t)
        max_h = min(24, int(nyquist / f0))

        for cents, pan_l in voces:
            fv = f0 * (2.0 ** (cents / 1200.0))
            fase = 2.0 * np.pi * fv * (t + vib / (2.0 * np.pi))
            onda = np.zeros_like(t)
            for h in range(1, max_h + 1):
                fh = fv * h
                if fh >= nyquist:
                    break
                # En los metales los armónicos altos brillan más durante el ataque (bloom)
                env_h = bloom if h >= 3 else 1.0
                amp_h = _ganancia_formante(fh, formantes) / (h ** brillo_exp)
                onda += amp_h * env_h * np.sin(h * fase)
            pan_r = math.sqrt(max(0.0, 1.0 - pan_l * pan_l))
            left += onda * pan_l * env
            right += onda * pan_r * env

    # ------------------------------------------------------------------
    # 4. FLAUTAS Y MADERAS DE LENGÜETA DOBLE / SIMPLE (64, 65, 67, 68, 69, 70, 72, 73, 75..78, 111)
    # ------------------------------------------------------------------
    elif inst_num in (64, 65, 67, 68, 69, 70, 72, 73, 75, 76, 77, 78, 111):
        es_flauta = inst_num in (72, 73, 75, 76, 77, 78)
        if es_flauta:
            atk = 0.034
            pesos_h = [1.0, 0.44, 0.20, 0.07, 0.03, 0.01] if inst_num in (72, 73) else [1.0, 0.16, 0.28, 0.05, 0.08]
            chiff_amp = 0.055 if inst_num in (75, 76, 77) else 0.030
            dur_sost = SLOT_SEC - 0.32
            env = np.ones_like(t)
            m_atk = t < atk
            env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
            m_rel = t > dur_sost
            env[m_rel] = np.exp(-(t[m_rel] - dur_sost) / 0.10)

            vib_e = np.clip((t - 0.16) / 0.20, 0.0, 1.0)
            vib_f = vib_e * 0.0038 * np.sin(2.0 * np.pi * 5.1 * t)
            trem_a = 1.0 + vib_e * 0.06 * np.sin(2.0 * np.pi * 5.1 * t)
            fase = 2.0 * np.pi * f0 * (t + vib_f / (2.0 * np.pi))

            sig = np.zeros_like(t)
            for h_idx, amp_h in enumerate(pesos_h, 1):
                if f0 * h_idx < nyquist:
                    sig += amp_h * np.sin(h_idx * fase)
            # Soplo de embocadura real (chiff de aire filtrado)
            ruido = rng.normal(0.0, 1.0, n_samples).astype(np.float32)
            chiff = ruido * np.sin(2.0 * np.pi * min(nyquist * 0.8, f0 * 2.0) * t) * (chiff_amp * np.exp(-t / 0.035) + 0.008)
            sig = (sig * trem_a + chiff) * env
            left, right = sig * 0.78, sig * 0.74
        else:
            # Oboe (68), Corno Inglés (69), Fagot (70), Saxofón Soprano/Alto/Barítono (64,65,67), Shanai (111)
            if inst_num in (68, 111):  # Oboe
                formantes = [(1120, 240, 1.55), (2750, 480, 1.20), (3800, 600, 0.45)]
            elif inst_num == 69:  # Corno Inglés
                formantes = [(830, 200, 1.55), (1920, 380, 1.10)]
            elif inst_num == 70:  # Fagot
                formantes = [(460, 130, 1.60), (1120, 260, 1.15), (2100, 400, 0.35)]
            else:  # Saxofones (64, 65, 67)
                formantes = [(540, 180, 1.45), (1320, 320, 1.30), (2450, 500, 0.75)]

            atk = 0.026
            dur_sost = SLOT_SEC - 0.32
            env = np.ones_like(t)
            m_atk = t < atk
            env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
            m_rel = t > dur_sost
            env[m_rel] = np.exp(-(t[m_rel] - dur_sost) / 0.10)

            vib = np.clip((t - 0.16) / 0.20, 0.0, 1.0) * 0.0042 * np.sin(2.0 * np.pi * 5.4 * t)
            fase = 2.0 * np.pi * f0 * (t + vib / (2.0 * np.pi))
            max_h = min(24, int(nyquist / f0))
            sig = np.zeros_like(t)
            for h in range(1, max_h + 1):
                fh = f0 * h
                if fh >= nyquist:
                    break
                amp_h = _ganancia_formante(fh, formantes) / (h ** 0.96)
                sig += amp_h * np.sin(h * fase)
            sig *= env
            left, right = sig * 0.76, sig * 0.74

    # ------------------------------------------------------------------
    # 5. CLAVECÍN, CLAVINET, CUERDAS PULSADAS ÉTNICAS (6, 7, 15, 104..107)
    # ------------------------------------------------------------------
    elif inst_num in (6, 7, 15, 104, 105, 106, 107):
        # Clavecín real de doble registro (8' + 4') con plectro brillante
        decay = 1.15 if inst_num in (6, 15, 107) else 0.65
        coros = [(1.0, 1.0), (2.0, 0.48)] if inst_num == 6 else [(1.0, 1.0), (1.0015, 0.35)]
        sig = np.zeros_like(t)
        max_h = min(22, int(nyquist / f0))
        for mult_oct, peso_c in coros:
            fc = f0 * mult_oct
            for h in range(1, max_h + 1):
                fh = fc * h
                if fh >= nyquist:
                    break
                # Posición de pulsación del plectro ~ 1/7 de la cuerda
                factor_plectro = abs(math.sin(math.pi * h * 0.14)) + 0.15
                tau_h = decay / (1.0 + 0.28 * (h - 1))
                sig += peso_c * (factor_plectro / (h ** 0.95)) * np.exp(-t / tau_h) * np.sin(2.0 * np.pi * fh * t)
        clic_plectro = rng.normal(0.0, 0.05, n_samples).astype(np.float32) * np.exp(-t / 0.004)
        sig = (sig + clic_plectro) * (1.0 - np.exp(-t / 0.0015))
        left, right = sig * 0.78, sig * 0.74

    # ------------------------------------------------------------------
    # 6. MARIMBA, VIBRÁFONO, CELESTA, GLOCKENSPIEL, CAJA MUSICAL, STEEL DRUMS (8..12, 112..118)
    # ------------------------------------------------------------------
    elif inst_num in (8, 9, 10, 11, 12, 112, 113, 114, 115, 116, 117, 118):
        if inst_num == 12:  # Marimba de palo de rosa (modos reales 1 : 3.99 : 9.2)
            modos = [(1.0, 1.0, 0.85), (3.99, 0.36, 0.22), (9.20, 0.10, 0.06)]
            trem = np.ones_like(t)
        elif inst_num == 11:  # Vibráfono con trémolo de motor (5.8 Hz)
            modos = [(1.0, 1.0, 1.75), (4.00, 0.32, 0.75), (10.0, 0.06, 0.18)]
            trem = 0.80 + 0.20 * np.sin(2.0 * np.pi * 5.8 * t)
        elif inst_num in (8, 9, 10, 112):  # Celesta (8), Glockenspiel (9), Caja Musical (10)
            d_largo = 1.45 if inst_num in (9, 10) else 1.05
            modos = [(1.0, 1.0, d_largo), (2.756, 0.34, d_largo * 0.45), (5.404, 0.14, d_largo * 0.22), (2.0, 0.22, d_largo * 0.6)]
            trem = np.ones_like(t)
        elif inst_num == 114:  # Steel Drums caribeños
            modos = [(1.0, 1.0, 0.85), (2.0, 0.65, 0.65), (3.0, 0.42, 0.40), (4.02, 0.20, 0.22)]
            trem = np.ones_like(t)
        else:  # Percusión melódica (Woodblock, Taiko, Agogo, Melodic Tom)
            modos = [(1.0, 1.0, 0.28), (1.58, 0.45, 0.12), (2.25, 0.22, 0.06)]
            trem = np.ones_like(t)

        sig = np.zeros_like(t)
        for ratio_f, amp_m, tau_m in modos:
            fm = f0 * ratio_f
            if fm < nyquist:
                sig += amp_m * np.exp(-t / tau_m) * np.sin(2.0 * np.pi * fm * t)
        golpe = rng.normal(0.0, 0.04, n_samples).astype(np.float32) * np.exp(-t / 0.005)
        sig = (sig * trem + golpe) * (1.0 - np.exp(-t / 0.0018))
        left, right = sig * 0.80, sig * 0.76

    # ------------------------------------------------------------------
    # 7. ACORDEÓN, BANDONEÓN, ARMÓNICA Y ÓRGANO DE LENGÜETA (20..23)
    # ------------------------------------------------------------------
    elif inst_num in (20, 21, 22, 23):
        # Lengüetas libres dobles con batimiento musette auténtico (±4.2 cents)
        detunes = [(-4.2, 0.65), (4.2, 0.65), (1200.0, 0.25 if inst_num == 23 else 0.12)]
        formantes = [(680, 220, 1.35), (1650, 380, 1.25), (3100, 600, 0.65)]
        atk = 0.028
        dur_sost = SLOT_SEC - 0.32
        env = np.ones_like(t)
        m_atk = t < atk
        env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
        m_rel = t > dur_sost
        env[m_rel] = np.exp(-(t[m_rel] - dur_sost) / 0.09)

        max_h = min(20, int(nyquist / f0))
        for cents, peso in detunes:
            fv = f0 * (2.0 ** (cents / 1200.0))
            if fv >= nyquist:
                continue
            onda = np.zeros_like(t)
            for h in range(1, max_h + 1):
                fh = fv * h
                if fh >= nyquist:
                    break
                onda += (_ganancia_formante(fh, formantes) / (h ** 1.05)) * np.sin(2.0 * np.pi * fh * t)
            left += onda * peso * env
            right += onda * peso * env * 0.95

    # ------------------------------------------------------------------
    # 8. CORO HUMANO (52 Choir Aahs, 53 Voice Oohs, 54 Synth Voice) Y RESTO
    # ------------------------------------------------------------------
    else:
        # Formantes vocálicos humanos reales ("Aah" o "Ooh") con 5 voces corales en estéreo
        formantes = (
            [(320, 75, 1.55), (800, 130, 1.20), (2250, 320, 0.55)]
            if inst_num == 53
            else [(730, 110, 1.50), (1090, 160, 1.30), (2440, 350, 0.75), (3400, 500, 0.35)]
        )
        atk = 0.085
        dur_sost = SLOT_SEC - 0.36
        env = np.ones_like(t)
        m_atk = t < atk
        env[m_atk] = 0.5 * (1.0 - np.cos(np.pi * t[m_atk] / atk))
        m_rel = t > dur_sost
        env[m_rel] = np.exp(-(t[m_rel] - dur_sost) / 0.18)

        voces = [(-8.0, 5.1, 0.82), (-3.0, 5.5, 0.65), (0.5, 5.3, 0.50), (3.8, 5.7, 0.35), (8.5, 4.9, 0.18)]
        max_h = min(24, int(nyquist / f0))
        vib_e = np.clip((t - 0.12) / 0.22, 0.0, 1.0)
        for cents, v_hz, pan_l in voces:
            fv = f0 * (2.0 ** (cents / 1200.0))
            vib = vib_e * 0.0055 * np.sin(2.0 * np.pi * v_hz * t + rng.uniform(0, 6.28))
            fase = 2.0 * np.pi * fv * (t + vib / (2.0 * np.pi))
            onda = np.zeros_like(t)
            for h in range(1, max_h + 1):
                fh = fv * h
                if fh >= nyquist:
                    break
                onda += (_ganancia_formante(fh, formantes) / (h ** 1.06)) * np.sin(h * fase)
            pan_r = math.sqrt(max(0.0, 1.0 - pan_l * pan_l))
            left += onda * pan_l * env
            right += onda * pan_r * env

    # Normalizar pico estéreo sin recorte (headroom limpio 0.82)
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-5)
    escala = 0.82 / peak
    left *= escala
    right *= escala

    # Fundido final de seguridad en los últimos 25 ms del slot para cero clics
    fade_n = int(0.025 * SR)
    fade_curve = np.linspace(1.0, 0.0, fade_n, dtype=np.float32)
    left[-fade_n:] *= fade_curve
    right[-fade_n:] *= fade_curve

    stereo = np.empty((n_samples, 2), dtype=np.int16)
    stereo[:, 0] = np.clip(left * 32767.0, -32767, 32767).astype(np.int16)
    stereo[:, 1] = np.clip(right * 32767.0, -32767, 32767).astype(np.int16)
    return stereo


def generar_wav_banco_acustico(inst_num, ruta_wav):
    slot_samples = int(round(SLOT_SEC * SR))
    bloques = [_sintetizar_nota_estereo(inst_num, midi_n, slot_samples) for midi_n in ANCLAS_HQ]
    completo = np.vstack(bloques)
    with wave.open(ruta_wav, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(completo.tobytes())


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(1)
    generar_wav_banco_acustico(int(sys.argv[1]), sys.argv[2])
