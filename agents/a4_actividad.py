"""A4 · Detector de actividad (quieto / caminando / corriendo).

Portado de ``app.html`` (Estación 4, «Del Ruido a la Inteligencia»). Se conserva
la cadena DSP original y los umbrales del clasificador:

1. magnitud 3D ``√(ax²+ay²+az²)`` (independiente de la orientación del teléfono);
2. pasa-altos 0.5 Hz + pasa-bajos 10 Hz, IIR de primer orden en cascada;
3. ventanas de 2 s (100 muestras a 50 Hz);
4. features: RMS, pico-a-pico y frecuencia pico (DFT 0.5–10 Hz, paso 0.25 Hz);
5. reglas: QUIETO si rms<0.6 y p2p<2; CORRIENDO si rms≥3.2 o (f≥2.4 y p2p≥8).

Mejoras respecto a la app: (a) el filtro se inicializa con la primera muestra
(la app arranca desde 0 y produce un transitorio por el escalón de la gravedad);
(b) filtro de Hampel opcional contra impulsos (golpes al teléfono), que en la
app original disparan el pico-a-pico y falsean «CORRIENDO».
"""
from __future__ import annotations

import re
from typing import Any

import numpy as np
from scipy.signal import lfilter, lfilter_zi

from agents._common import plt, save_fig
from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame
from ingestion.conditioning import despike, outlier_ratio

FS_DEFAULT = 50.0
WIN_S = 2.0
F_HP, F_LP = 0.5, 10.0
FREQS = np.arange(0.5, 10.0 + 1e-9, 0.25)
LABELS = {"quieto": "🧍 QUIETO", "caminando": "🚶 CAMINANDO", "corriendo": "🏃 CORRIENDO"}


# ----------------------------------------------------------------------
# DSP
# ----------------------------------------------------------------------
def magnitude(accel: np.ndarray) -> np.ndarray:
    return np.sqrt((np.asarray(accel, float) ** 2).sum(axis=1))


def bandpass_iir(x: np.ndarray, fs: float) -> np.ndarray:
    """HP(0.5 Hz) -> LP(10 Hz), misma recursión que ``filtroPasaBanda`` del HTML."""
    dt = 1.0 / fs
    rc_hp = 1.0 / (2 * np.pi * F_HP)
    a_hp = rc_hp / (rc_hp + dt)
    rc_lp = 1.0 / (2 * np.pi * F_LP)
    a_lp = dt / (rc_lp + dt)
    x = np.asarray(x, float)
    # estado inicial en régimen para una entrada constante = primera muestra:
    # evita el transitorio que produce el escalón de la gravedad (9.8 m/s²)
    b_hp, den_hp = [a_hp, -a_hp], [1.0, -a_hp]
    hp, _ = lfilter(b_hp, den_hp, x, zi=lfilter_zi(b_hp, den_hp) * x[0])
    return lfilter([a_lp], [1.0, -(1.0 - a_lp)], hp)


def dft_spectrum(w: np.ndarray, fs: float) -> tuple[float, np.ndarray]:
    n = np.arange(w.size)
    ang = 2 * np.pi * np.outer(FREQS, n) / fs
    re = (w * np.cos(ang)).sum(axis=1)
    im = -(w * np.sin(ang)).sum(axis=1)
    mag = np.sqrt(re**2 + im**2) / w.size
    return float(FREQS[int(np.argmax(mag))]), mag


def window_features(w: np.ndarray, fs: float) -> dict[str, float]:
    f_pk, _ = dft_spectrum(w, fs)
    return {"freq_pico_hz": f_pk, "rms": float(np.sqrt(np.mean(w**2))),
            "p2p": float(w.max() - w.min())}


def classify(rms: float, p2p: float, f_pk: float) -> str:
    """Árbol de decisión de la app original."""
    if rms < 0.6 and p2p < 2.0:
        return "quieto"
    if rms >= 3.2 or (f_pk >= 2.4 and p2p >= 8.0):
        return "corriendo"
    return "caminando"


# ----------------------------------------------------------------------
# Simulación (para demo y pruebas)
# ----------------------------------------------------------------------
_PARAMS = {  # frecuencia de paso [Hz], amplitud [m/s²] — calibrado con la Tabla del informe
    "quieto": (0.0, 0.0), "caminando": (1.75, 1.85), "corriendo": (3.0, 4.8)}


def simulate_magnitude(plan: list[tuple[str, float]], fs: float = FS_DEFAULT,
                       seed: int = 7, noise: float = 0.14) -> np.ndarray:
    rng = np.random.default_rng(seed)
    chunks = []
    for act, secs in plan:
        n = int(secs * fs)
        t = np.arange(n) / fs
        f, a = _PARAMS[act]
        s = a * np.sin(2 * np.pi * f * t) + 0.25 * a * np.sin(2 * np.pi * 2 * f * t + 0.6) if a else 0 * t
        chunks.append(9.81 + s + rng.normal(0, noise, n))
    return np.concatenate(chunks)


def mag_to_accel(mag: np.ndarray, orientation=(0.3, 0.2, 0.93)) -> np.ndarray:
    u = np.asarray(orientation, float)
    u /= np.linalg.norm(u)
    return np.outer(mag, u)  # |accel| == mag, para cualquier orientación


def inject_spikes(mag: np.ndarray, n: int = 4, amp: float = 45.0, seed: int = 3) -> np.ndarray:
    """Golpes al teléfono: impulsos aislados de gran amplitud."""
    rng = np.random.default_rng(seed)
    y = mag.copy()
    idx = rng.choice(np.arange(10, y.size - 10), size=n, replace=False)
    y[idx] += amp * rng.choice([-1, 1], size=n)
    return y


# ----------------------------------------------------------------------
class ActividadAgent(BaseAgent):
    card = AgentCard(
        id="A4", name="Detector de actividad (acelerómetro)", version="1.0.0",
        authors=["Luis Segura", "Laura Tarquino", "Ana Ávila", "Andrés Ite", "Roberto Cuero"],
        integration_date="2026-12-14",
        role="Clasifica quieto / caminando / corriendo a partir del acelerómetro del teléfono.",
        domain="señal (acelerómetro 3 ejes o magnitud) -> tabla de features y etiqueta",
        stages=["Preprocesamiento: magnitud 3D, (opcional) filtro de Hampel anti-impulsos",
                "Transformación: pasa-banda IIR 0.5–10 Hz, ventanas de 2 s (100 muestras a 50 Hz)",
                "Análisis: RMS, pico-a-pico y frecuencia pico por DFT 0.5–10 Hz",
                "Regla de decisión: árbol de umbrales; salida por ventana + estado predominante"],
        contract_in="Frame señal con payload.accel (n×3) o payload.samples (magnitud) y fs "
                    "(50 Hz por defecto); o texto «simula caminando/corriendo/secuencia»",
        contract_out="data: {estado, ventanas:[{t, freq_pico_hz, rms, p2p, estado}], "
                     "impulsos_corregidos, estado_sin_correccion}",
        failure_modes=["menos de una ventana (2 s) de datos -> AgentError",
                       "fs < 21 Hz no respeta Nyquist para 10 Hz -> AgentError",
                       "impulsos atípicos -> corregidos con Hampel y avisados"],
        source_activity="Laboratorio «Del Ruido a la Inteligencia» (Estación 4, app.html)",
        keywords=["caminando", "caminar", "correr", "corriendo", "acelerometro", "actividad",
                  "bolsillo", "quieto", "pasos", "trotar", "movimiento humano", "simula una persona"],
    )

    # -- entrada --------------------------------------------------------
    def _plan_from_text(self, text: str) -> list[tuple[str, float]]:
        t = text.lower()
        if any(k in t for k in ("secuencia", "transicion", "transición", "continua")):
            return [("quieto", 4), ("caminando", 4), ("corriendo", 4), ("caminando", 4), ("quieto", 4)]
        for act, pats in (("corriendo", r"corr|trot"), ("caminando", r"camin"), ("quieto", r"quiet|repos")):
            if re.search(pats, t):
                return [(act, 12)]
        return []

    def _get_magnitude(self, frame: Frame) -> tuple[np.ndarray, float, str]:
        p = frame.payload
        fs = float(frame.fs or FS_DEFAULT)
        if "accel" in p:
            return magnitude(p["accel"]), fs, "acelerómetro 3 ejes"
        if "samples" in p:
            return np.asarray(p["samples"], float), fs, "magnitud"
        plan = self._plan_from_text(frame.text)
        if not plan:
            raise AgentError("no hay señal. Adjunta datos del acelerómetro o pide "
                             "«simula caminando/corriendo/secuencia»")
        mag = simulate_magnitude(plan, fs)
        if re.search(r"golpe|impulso|ruido|espur|degrad", frame.text.lower()):
            mag = inject_spikes(mag)
        return mag, fs, "simulada: " + ", ".join(f"{a} {s:g}s" for a, s in plan)

    def validate(self, frame: Frame) -> None:
        fs = float(frame.fs or FS_DEFAULT)
        if fs < 21:
            raise AgentError(f"fs={fs:g} Hz no cumple Nyquist para la banda de 10 Hz (mínimo 20 Hz)")

    # -- proceso --------------------------------------------------------
    def _run_windows(self, mag: np.ndarray, fs: float, robust: bool):
        spikes = 0
        x = mag
        if robust:
            x, spikes = despike(mag)
        y = bandpass_iir(x, fs)
        W = int(round(WIN_S * fs))
        rows = []
        for i in range(y.size // W):
            w = y[i * W:(i + 1) * W]
            f = window_features(w, fs)
            rows.append({"t_inicio_s": round(i * WIN_S, 1), **{k: round(v, 3) for k, v in f.items()},
                         "estado": classify(f["rms"], f["p2p"], f["freq_pico_hz"])})
        return rows, y, spikes

    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        mag, fs, origen = self._get_magnitude(frame)
        if mag.size < int(round(WIN_S * fs)):
            raise AgentError(f"se necesitan ≥{WIN_S:g} s de datos ({int(WIN_S*fs)} muestras); "
                             f"llegaron {mag.size}")
        robust = bool(frame.meta.get("robust", True))
        rows, y, spikes = self._run_windows(mag, fs, robust)

        # contraste con la app original (sin Hampel) cuando hubo impulsos
        warnings, naive_state = [], None
        if robust and (spikes > 0 or outlier_ratio(mag) > 0):
            naive_rows, _, _ = self._run_windows(mag, fs, robust=False)
            naive_state = max(set(r["estado"] for r in naive_rows),
                              key=[r["estado"] for r in naive_rows].count)
            warnings.append(f"{spikes} impulso(s) atípico(s) corregido(s) con filtro de Hampel")

        votes = [r["estado"] for r in rows]
        estado = max(set(votes), key=votes.count)
        dist = {k: votes.count(k) for k in LABELS}
        msg = (f"**Actividad detectada: {LABELS[estado]}**  \n"
               f"Fuente: {origen}, fs={fs:g} Hz, {len(rows)} ventana(s) de {WIN_S:g} s.\n\n"
               + "Distribución: " + ", ".join(f"{LABELS[k]} {v}" for k, v in dist.items() if v) + "\n\n"
               "| t (s) | f pico (Hz) | RMS (m/s²) | pico-a-pico | estado |\n|---|---|---|---|---|\n"
               + "\n".join(f"| {r['t_inicio_s']} | {r['freq_pico_hz']:.2f} | {r['rms']:.2f} | "
                           f"{r['p2p']:.2f} | {LABELS[r['estado']]} |" for r in rows[:12]))
        if naive_state and naive_state != estado:
            msg += (f"\n\n⚠️ Sin el filtro anti-impulsos (app original) el resultado habría sido "
                    f"**{LABELS[naive_state]}**: los golpes inflan el pico-a-pico.")
        artifacts = {}
        if frame.meta.get("plots"):
            artifacts["grafica"] = self._plot(mag, y, fs, rows)
        return AgentResult(ok=True, agent_id=self.card.id, message=msg, warnings=warnings,
                           artifacts=artifacts,
                           data={"estado": estado, "distribucion": dist, "ventanas": rows,
                                 "impulsos_corregidos": spikes,
                                 "estado_sin_correccion": naive_state, "fs": fs})

    def _plot(self, mag, y, fs, rows) -> str:
        t = np.arange(mag.size) / fs
        fig, ax = plt.subplots(2, 1, figsize=(8, 5), sharex=True)
        ax[0].plot(t, mag, lw=0.8, color="gray"); ax[0].set_ylabel("|a| cruda [m/s²]")
        ax[1].plot(t, y, lw=0.9, color="tab:blue"); ax[1].set_ylabel("filtrada 0.5–10 Hz")
        ax[1].set_xlabel("Tiempo [s]")
        col = {"quieto": "#cbd5e1", "caminando": "#7dd3fc", "corriendo": "#fca5a5"}
        for r in rows:
            for a in ax:
                a.axvspan(r["t_inicio_s"], r["t_inicio_s"] + WIN_S, color=col[r["estado"]], alpha=0.35)
        for a in ax:
            a.grid(alpha=0.3)
        fig.suptitle("A4 · señal cruda vs. acondicionada (color = estado por ventana)")
        return save_fig(fig, "a4_actividad")
