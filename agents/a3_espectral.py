"""A3 · Auditoría espectral de telemetría sísmica.

Portado de ``script_pds_grupoX.m`` (MATLAB + Signal Processing Toolbox) a
NumPy/SciPy, conservando parámetros y orden de las etapas:

* Nyquist-Shannon y resolución espectral Δf = fs/N, demostración de aliasing;
* FFT con ventanas rectangular, Hamming y Blackman-Harris (periódicas) y nivel
  de lóbulos secundarios (FFT con relleno de ceros a 2^16);
* PSD por Welch (segmentos de N, Blackman-Harris, 50 % de solapamiento);
* FIR pasa-banda de fase lineal por ventanas (Hamming, orden 400, 2–30 Hz),
  aplicado con ``filtfilt`` (fase cero);
* ganancia de SNR por integración de la PSD dentro/fuera de la banda y, en
  simulación, contra la referencia limpia.
"""
from __future__ import annotations

import re
from typing import Any, Optional

import numpy as np
from scipy.integrate import trapezoid
from scipy.signal import filtfilt, find_peaks, firwin, freqz, welch
from scipy.signal.windows import blackmanharris, hamming

from agents._common import plt, save_fig
from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame
from ingestion.conditioning import condition_signal

# parámetros por defecto = los del script MATLAB
FS, N, T_OBS = 500.0, 4096, 60.0
BANDA = (2.0, 30.0)
ORDEN = 400
SOLAP = 0.5
F_MAX_UTIL = 200.0  # 60 Hz y armónicas hasta 180 Hz


# ----------------------------------------------------------------------
def simulate(seed: int = 10, fs: float = FS, t_obs: float = T_OBS,
             degraded: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Señal sísmica sintética + red eléctrica (60/120/180 Hz) + ruido.

    Devuelve (x, referencia_limpia). Con ``degraded=True`` se añade ruido de
    banda ancha fuerte, impulsos y una pérdida de muestras (NaN).
    """
    rng = np.random.default_rng(seed)
    t = np.arange(0, t_obs, 1 / fs)
    sis = np.zeros_like(t)
    for f, a in zip((4.0, 9.0, 14.5), (1.0, 0.7, 0.4)):
        sis += a * np.sin(2 * np.pi * f * t + 2 * np.pi * rng.random())
    em = (1.2 * np.sin(2 * np.pi * 60 * t) + 0.6 * np.sin(2 * np.pi * 120 * t)
          + 0.4 * np.sin(2 * np.pi * 180 * t) + 0.3 * rng.standard_normal(t.size))
    x = sis + em
    if degraded:
        x = x + 1.5 * rng.standard_normal(t.size)                    # ruido de banda ancha
        idx = rng.choice(t.size, 6, replace=False)
        x[idx] += 25.0 * rng.choice([-1, 1], 6)                     # impulsos
        gap = rng.integers(2000, t.size - 2000)
        x[gap:gap + 120] = np.nan                                    # pérdida de datos
    return x, sis


def sidelobe_level_db(w: np.ndarray, nz: int = 2**16) -> float:
    """Mayor lóbulo secundario relativo al principal (dB). Réplica de la
    función local ``lobulo_secundario_dB`` del script."""
    W = np.abs(np.fft.fft(w, nz))
    W = W[: nz // 2 + 1]
    W = W / W.max()
    k = 1
    while k < W.size - 1 and W[k + 1] < W[k]:
        k += 1
    return float(20 * np.log10(W[k:].max()))


def alias_frequency(f_in: float, fs: float) -> float:
    return abs(f_in - fs * round(f_in / fs))


def analyze(x: np.ndarray, fs: float, *, n: int = N, banda=BANDA, orden: int = ORDEN,
            solap: float = SOLAP, x_ref: Optional[np.ndarray] = None) -> dict[str, Any]:
    x = np.asarray(x, float)
    x = x - x.mean()
    L = x.size
    df = fs / n
    out: dict[str, Any] = {"fs": fs, "N": n, "df": df, "f_nyquist": fs / 2,
                           "fs_min": 2 * F_MAX_UTIL, "L": L}

    # -- 2. Nyquist y aliasing ------------------------------------------
    out["aliasing_riesgo"] = fs < 2 * F_MAX_UTIL
    out["alias_260hz"] = alias_frequency(260.0, fs)

    # -- 4. FFT y ventanas ------------------------------------------------
    seg = x[:n]
    wins = {"Rectangular": np.ones(n), "Hamming": hamming(n, sym=False),
            "Blackman-Harris": blackmanharris(n, sym=False)}
    spectra = {k: np.abs(np.fft.fft(seg * w)) / w.sum() for k, w in wins.items()}
    k_test = int(round(60 / df))
    nn = np.arange(n)
    x_def = np.sum(seg * np.exp(-2j * np.pi * k_test * nn / n))
    out["chequeo_tdf"] = float(abs(x_def - np.fft.fft(seg)[k_test]))
    sll = {k: sidelobe_level_db(w) for k, w in wins.items()}
    out["lobulos_db"] = sll
    out["mejora_vs_rect_db"] = {k: sll["Rectangular"] - v for k, v in sll.items()}

    # -- 5. PSD de Welch ---------------------------------------------------
    w_sel = blackmanharris(n, sym=False)
    nov = int(round(solap * n))
    f_w, Pxx = welch(x, fs=fs, window=w_sel, noverlap=nov, nfft=n, detrend=False)
    m_band = (f_w >= banda[0]) & (f_w <= banda[1])
    f_central = float(f_w[np.argmax(Pxx * m_band)])
    pk, _ = find_peaks(10 * np.log10(Pxx + 1e-30), prominence=15)
    out["f_central_hz"] = f_central
    out["picos_psd_hz"] = [round(float(f_w[i]), 1) for i in pk]

    # -- 6. FIR pasa-banda ----------------------------------------------------
    b = firwin(orden + 1, banda, pass_zero=False, window="hamming", fs=fs)
    f_h, H = freqz(b, 1, worN=8192, fs=fs)
    i60 = int(np.argmax(f_h >= 60))
    out["atenuacion_60hz_db"] = float(20 * np.log10(abs(H[i60])))
    y = filtfilt(b, 1, x)

    # -- 7. SNR ----------------------------------------------------------------
    _, Pyy = welch(y, fs=fs, window=w_sel, noverlap=nov, nfft=n, detrend=False)
    bw = lambda P, m: float(trapezoid(P[m], f_w[m]))  # noqa: E731
    snr_in = 10 * np.log10(bw(Pxx, m_band) / bw(Pxx, ~m_band))
    snr_out = 10 * np.log10(bw(Pyy, m_band) / bw(Pyy, ~m_band))
    out.update(snr_in_db=float(snr_in), snr_out_db=float(snr_out),
               ganancia_snr_db=float(snr_out - snr_in))
    if x_ref is not None:
        xr = np.asarray(x_ref, float)[:L]
        xr = xr - xr.mean()
        s_in = 10 * np.log10(np.var(xr) / np.var(x - xr))
        s_out = 10 * np.log10(np.var(xr) / np.var(y - xr))
        out.update(snr_ref_in_db=float(s_in), snr_ref_out_db=float(s_out),
                   ganancia_snr_ref_db=float(s_out - s_in))

    out["_arrays"] = dict(x=x, y=y, f_w=f_w, Pxx=Pxx, Pyy=Pyy, f_h=f_h, H=H,
                          spectra=spectra, wins=wins, fs=fs, n=n, banda=banda)
    return out


# ----------------------------------------------------------------------
class EspectralAgent(BaseAgent):
    card = AgentCard(
        id="A3", name="Auditoría espectral sísmica (FFT·Welch·FIR)", version="1.0.0",
        authors=["Ana María Ávila Gutiérrez", "Christian David Dávila"],
        integration_date="2026-12-14",
        role="Audita una señal de telemetría sísmica contaminada por la red eléctrica: "
             "espectro, ventanas, PSD, filtrado FIR y ganancia de SNR.",
        domain="señal (serie temporal + fs) -> métricas y figuras",
        stages=["Preprocesamiento: validación de fs, interpolación de huecos, quita de DC",
                "Transformación: FFT con 3 ventanas, PSD de Welch (50 % solape), FIR pasa-banda 2–30 Hz",
                "Análisis: lóbulos secundarios, frecuencia central, atenuación a 60 Hz, SNR (PSD y referencia)",
                "Salida: informe en texto, tabla de métricas y figura de 5 paneles"],
        contract_in="Frame señal {samples, fs} (≥256 muestras), o texto «analiza la señal sísmica» "
                    "(usa la señal sintética del laboratorio; «ruidosa/degradada» añade ruido, impulsos y huecos)",
        contract_out="data: {f_central_hz, lobulos_db, atenuacion_60hz_db, snr_*_db, ganancia_snr_*}",
        failure_modes=["fs inválida o señal constante/vacía -> rechazada",
                       ">20 % de muestras NaN -> rechazada; menos -> interpoladas y avisadas",
                       "captura más corta que N=4096 -> N se reduce a la potencia de 2 disponible",
                       "fs < 400 Hz -> advertencia de aliasing para la red de 180 Hz"],
        source_activity="Hackathon de Auditoría Espectral (script_pds_grupoX.m, informe Grupo 10)",
        keywords=["sismic", "espectral", "fft", "welch", "psd", "ventana", "blackman", "hamming",
                  "fir", "snr", "telemetria", "60 hz", "red electrica", "lobulos", "aliasing",
                  "nyquist", "densidad espectral", "filtro pasa-banda", "armonicas"],
    )

    def validate(self, frame: Frame) -> None:
        if frame.kind == "signal" and "samples" not in frame.payload:
            raise AgentError("la trama de señal necesita payload['samples']")

    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        warnings: list[str] = []
        x_ref = None
        if frame.kind == "signal":
            fs = float(frame.fs or 0)
            x = np.asarray(frame.payload["samples"], float)
            origen = f"señal recibida ({x.size} muestras, fs={fs:g} Hz)"
            x_ref = frame.payload.get("reference")
            if not frame.quality.get("n"):  # llegó sin acondicionar
                x, rep = condition_signal(x, fs)
                warnings += rep["warnings"]
        else:
            degr = bool(re.search(r"ruid|degrad|corrupt|dañ|dan|hueco|impuls", frame.text.lower()))
            fs = float(frame.meta.get("fs", FS))
            x, x_ref = simulate(seed=int(frame.meta.get("seed", 10)), fs=fs, degraded=degr)
            x, rep = condition_signal(x, fs)
            warnings += rep["warnings"]
            origen = ("señal sintética del laboratorio" + (" DEGRADADA (ruido+impulsos+huecos)" if degr else "")
                      + f", fs={fs:g} Hz, {x.size / fs:g} s")

        n = N
        if x.size < n:
            n_new = 2 ** int(np.floor(np.log2(x.size)))
            if n_new < 256:
                raise AgentError(f"captura demasiado corta ({x.size} muestras); mínimo 256")
            warnings.append(f"captura < N={n}: se usó N={n_new} (Δf={fs / n_new:.3f} Hz)")
            n = n_new
        if fs < 2 * F_MAX_UTIL:
            warnings.append(f"fs={fs:g} Hz < 2·f_max={2 * F_MAX_UTIL:g} Hz: habrá aliasing de la red 120/180 Hz")
        orden = min(ORDEN, (x.size // 3) // 2 * 2)  # filtfilt exige len > padlen
        if orden < ORDEN:
            warnings.append(f"orden FIR reducido a {orden} por la longitud de la captura")

        r = analyze(x, fs, n=n, orden=orden, x_ref=x_ref)
        arr = r.pop("_arrays")
        sl = r["lobulos_db"]; mj = r["mejora_vs_rect_db"]
        msg = (f"**Auditoría espectral** · {origen}\n\n"
               f"- Muestreo: fs = {fs:g} Hz, Nyquist = {r['f_nyquist']:g} Hz, N = {n} → Δf = {r['df']:.3f} Hz. "
               f"Aliasing de un tono de 260 Hz → aparece en {r['alias_260hz']:g} Hz.\n"
               f"- Lóbulos secundarios: Rectangular {sl['Rectangular']:.1f} dB · Hamming {sl['Hamming']:.1f} dB "
               f"(+{mj['Hamming']:.1f}) · Blackman-Harris {sl['Blackman-Harris']:.1f} dB (+{mj['Blackman-Harris']:.1f}).\n"
               f"- PSD (Welch): frecuencia sísmica dominante = **{r['f_central_hz']:.2f} Hz**; picos en {r['picos_psd_hz']} Hz.\n"
               f"- FIR pasa-banda {BANDA[0]:g}–{BANDA[1]:g} Hz (orden {orden}): atenuación a 60 Hz = **{-r['atenuacion_60hz_db']:.1f} dB** (|H(60 Hz)| = {r['atenuacion_60hz_db']:.1f} dB).\n"
               f"- SNR por PSD: {r['snr_in_db']:.2f} → {r['snr_out_db']:.2f} dB (**+{r['ganancia_snr_db']:.1f} dB**).")
        if "ganancia_snr_ref_db" in r:
            msg += (f"\n- SNR contra la referencia limpia: {r['snr_ref_in_db']:.2f} → {r['snr_ref_out_db']:.2f} dB "
                    f"(**+{r['ganancia_snr_ref_db']:.1f} dB**, cota más realista).")
        artifacts = {}
        if frame.meta.get("plots"):
            artifacts["figura"] = self._plot(arr, r)
        return AgentResult(ok=True, agent_id=self.card.id, message=msg, warnings=warnings,
                           artifacts=artifacts, data=r)

    # ------------------------------------------------------------------
    def _plot(self, a: dict, r: dict) -> str:
        fs, n = a["fs"], a["n"]
        fig, ax = plt.subplots(3, 2, figsize=(11, 10))
        t = np.arange(int(2 * fs)) / fs
        ax[0, 0].plot(t, a["x"][: t.size], "k", lw=.6, label="cruda")
        ax[0, 0].plot(t, a["y"][: t.size], "b", lw=1, label="filtrada")
        ax[0, 0].set(title="Dominio del tiempo (2 s)", xlabel="s"); ax[0, 0].legend()
        f_ax = np.arange(n) * fs / n; half = slice(0, n // 2 + 1)
        for (k, s), c in zip(a["spectra"].items(), ("0.6", "r", "b")):
            ax[0, 1].plot(f_ax[half], 20 * np.log10(s[half] + 1e-12), color=c, lw=.8, label=k)
        ax[0, 1].set(title=f"FFT sin filtrar (Δf={fs / n:.3f} Hz)", xlabel="Hz", ylabel="dB"); ax[0, 1].legend()
        nz = 2**16
        for (k, w), c in zip(a["wins"].items(), ("0.6", "r", "b")):
            W = np.abs(np.fft.fft(w, nz))[: nz // 2 + 1]
            ax[1, 0].plot(np.arange(W.size) * n / nz, 20 * np.log10(W / W.max() + 1e-12), color=c, lw=.8, label=k)
        ax[1, 0].set(title="Respuesta de las ventanas", xlabel="bins", xlim=(0, 20), ylim=(-140, 5)); ax[1, 0].legend()
        ax[1, 1].plot(a["f_w"], 10 * np.log10(a["Pxx"] + 1e-30), "k", label="sin filtrar")
        ax[1, 1].plot(a["f_w"], 10 * np.log10(a["Pyy"] + 1e-30), "b", label="filtrada")
        for e in a["banda"]:
            ax[1, 1].axvline(e, color="r", ls="--", lw=.8)
        ax[1, 1].set(title="PSD de Welch", xlabel="Hz", ylabel="dB/Hz"); ax[1, 1].legend()
        ax[2, 0].plot(a["f_h"], 20 * np.log10(np.abs(a["H"]) + 1e-12), "b")
        ax[2, 0].set(title="Respuesta del FIR", xlabel="Hz", ylabel="dB", ylim=(-120, 5))
        ax[2, 1].axis("off")
        ax[2, 1].text(0, .95, "Resumen\n\n"
                      f"f central = {r['f_central_hz']:.2f} Hz\n"
                      f"atenuación 60 Hz = {-r['atenuacion_60hz_db']:.1f} dB\n"
                      f"lóbulo BH = {r['lobulos_db']['Blackman-Harris']:.1f} dB\n"
                      f"ganancia SNR (PSD) = {r['ganancia_snr_db']:.1f} dB", va="top", family="monospace")
        for x_ in ax.ravel():
            x_.grid(alpha=.3)
        fig.tight_layout()
        return save_fig(fig, "a3_espectral")
