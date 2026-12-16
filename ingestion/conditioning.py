"""Capa de ingesta y acondicionamiento.

Recibe entradas de texto, audio, archivos o eventos estructurados, valida los
campos, normaliza formatos y *acondiciona* la señal antes de enrutarla:

* señales numéricas: validación de ``fs``, interpolación de huecos (NaN/inf),
  detección de saturación (clipping) y de impulsos atípicos, y estimación de
  calidad;
* audio: decodificación (soundfile o ffmpeg), mono, normalización, estimación
  de nivel de ruido y de SNR por percentiles de energía, fracción de silencio.

La calidad se resume en ``frame.quality`` (``estado`` = ok | degradada |
rechazada) y se propaga como advertencias hasta el resultado del agente.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import medfilt

from core.base import AgentError, Frame

AUDIO_EXT = {".wav", ".ogg", ".opus", ".mp3", ".m4a", ".flac", ".aac"}
DATA_EXT = {".csv", ".txt", ".npy", ".xlsx", ".xls"}

MAX_NAN_FRAC = 0.20       # más huecos que esto => la captura se rechaza
CLIP_WARN_FRAC = 0.01     # >1 % de muestras saturadas => advertencia
OUTLIER_Z = 6.0           # z robusto (MAD) para marcar impulsos


# ----------------------------------------------------------------------
# Señales numéricas
# ----------------------------------------------------------------------
def robust_sigma(x: np.ndarray) -> float:
    """Desviación robusta: 1.4826 * MAD (insensible a atípicos)."""
    x = np.asarray(x, dtype=float)
    return float(1.4826 * np.median(np.abs(x - np.median(x))))


def interpolate_gaps(x: np.ndarray) -> tuple[np.ndarray, float]:
    """Reemplaza NaN/inf por interpolación lineal. Devuelve (x, fracción)."""
    x = np.asarray(x, dtype=float).copy()
    bad = ~np.isfinite(x)
    frac = float(bad.mean()) if x.size else 0.0
    if bad.any() and (~bad).sum() >= 2:
        idx = np.arange(x.size)
        x[bad] = np.interp(idx[bad], idx[~bad], x[~bad])
    return x, frac


def clipping_fraction(x: np.ndarray) -> float:
    """Fracción de muestras iguales al máximo o mínimo (saturación ADC)."""
    if x.size < 10:
        return 0.0
    hi, lo = x.max(), x.min()
    if hi == lo:
        return 0.0
    return float(((x >= hi - 1e-12) | (x <= lo + 1e-12)).mean())


def outlier_ratio(x: np.ndarray, z: float = OUTLIER_Z) -> float:
    s = robust_sigma(x)
    if s == 0:
        return 0.0
    return float((np.abs(x - np.median(x)) > z * s).mean())


def despike(x: np.ndarray, kernel: int = 5, z: float = 6.0, win: int = 51,
            k_local: float = 1.5) -> tuple[np.ndarray, int]:
    """Filtro de Hampel: sustituye impulsos por la mediana local.

    Una muestra se marca si su residuo respecto a la mediana móvil supera
    ``z`` veces la desviación del ruido de fondo (estimada de forma robusta con
    la primera diferencia, que un impulso solo contamina en 2 muestras) y, además, ``k_local``
    veces la desviación estándar *local* (ventana de ``win`` muestras). El piso
    local evita recortar los picos legítimos de una oscilación de gran
    amplitud (p. ej. una carrera) aunque el resto de la captura sea tranquilo,
    y solo se tocan los impulsos aislados.
    """
    x = np.asarray(x, dtype=float)
    if x.size < max(kernel, 3) + 2:
        return x.copy(), 0
    med = medfilt(x, kernel_size=kernel)
    resid = x - med
    m1 = uniform_filter1d(x, size=win, mode="nearest")
    m2 = uniform_filter1d(x * x, size=win, mode="nearest")
    local_std = np.sqrt(np.maximum(m2 - m1 * m1, 0.0))
    sigma_noise = robust_sigma(np.diff(x)) / np.sqrt(2.0)
    thr = np.maximum(z * sigma_noise, k_local * local_std)
    mask = np.abs(resid) > thr
    y = x.copy()
    y[mask] = med[mask]
    return y, int(mask.sum())


def condition_signal(x: Any, fs: Optional[float], *, remove_dc: bool = False,
                     name: str = "señal") -> tuple[np.ndarray, dict]:
    """Valida y acondiciona una serie 1-D. Lanza AgentError si es inutilizable."""
    try:
        arr = np.asarray(x, dtype=float).ravel()
    except (TypeError, ValueError) as exc:
        raise AgentError(f"{name}: no se pudo convertir a números ({exc})")
    if arr.size < 8:
        raise AgentError(f"{name}: muy pocas muestras ({arr.size})")
    if fs is None or not np.isfinite(fs) or fs <= 0:
        raise AgentError(f"{name}: frecuencia de muestreo fs inválida ({fs!r})")

    arr, nan_frac = interpolate_gaps(arr)
    warnings: list[str] = []
    estado = "ok"
    if nan_frac > MAX_NAN_FRAC:
        raise AgentError(
            f"{name}: {nan_frac:.0%} de muestras inválidas (NaN/inf); "
            f"el límite es {MAX_NAN_FRAC:.0%}. Captura rechazada.")
    if nan_frac > 0:
        warnings.append(f"{nan_frac:.1%} de muestras inválidas interpoladas")
        estado = "degradada"
    if not np.any(arr != arr[0]):
        raise AgentError(f"{name}: señal constante (sensor sin respuesta)")

    clip = clipping_fraction(arr)
    if clip > CLIP_WARN_FRAC:
        warnings.append(f"saturación detectada en {clip:.1%} de las muestras")
        estado = "degradada"
    out = outlier_ratio(arr)
    if out > 0:
        warnings.append(f"{out:.2%} de muestras atípicas (impulsos)")
        estado = "degradada"
    if remove_dc:
        arr = arr - arr.mean()

    report = {
        "n": int(arr.size), "fs": float(fs), "duracion_s": round(arr.size / fs, 3),
        "nan_frac": round(nan_frac, 4), "clip_frac": round(clip, 4),
        "outlier_frac": round(out, 4), "rms": round(float(np.sqrt(np.mean(arr**2))), 4),
        "estado": estado, "warnings": warnings,
    }
    return arr, report


# ----------------------------------------------------------------------
# Audio
# ----------------------------------------------------------------------
def load_audio(path: str, target_fs: int = 16000) -> tuple[np.ndarray, int]:
    """Carga audio como mono float32. soundfile primero, ffmpeg de respaldo."""
    p = Path(path)
    if not p.exists():
        raise AgentError(f"audio no encontrado: {path}")
    data, fs = None, None
    try:
        import soundfile as sf
        data, fs = sf.read(str(p), dtype="float32", always_2d=True)
        data = data.mean(axis=1)
    except Exception:
        data = None
    if data is None:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise AgentError(
                f"no se pudo decodificar {p.name}: instala soundfile con soporte "
                f"de {p.suffix} o ffmpeg")
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "a.wav")
            r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(p),
                                "-ac", "1", "-ar", str(target_fs), out],
                               capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(out):
                raise AgentError(f"archivo de audio dañado o ilegible: {p.name}")
            import soundfile as sf
            data, fs = sf.read(out, dtype="float32", always_2d=True)
            data = data.mean(axis=1)
    if data.size == 0:
        raise AgentError(f"audio vacío: {p.name}")
    return data.astype(np.float32), int(fs)


def audio_quality(x: np.ndarray, fs: int, frame_ms: float = 25.0) -> dict:
    """Métricas de calidad por energía de trama (sin modelos externos)."""
    n = max(int(fs * frame_ms / 1000), 1)
    nfr = x.size // n
    if nfr < 4:
        return {"estado": "degradada", "warnings": ["audio demasiado corto"],
                "duracion_s": round(x.size / fs, 3)}
    fr = x[: nfr * n].reshape(nfr, n)
    e = np.sqrt((fr ** 2).mean(axis=1)) + 1e-12
    noise = np.percentile(e, 10)
    speech = np.percentile(e, 90)
    snr = float(20 * np.log10(speech / noise))
    silence = float((e < 2.0 * noise).mean())
    peak = float(np.max(np.abs(x)))
    clip = float((np.abs(x) >= 0.999).mean())
    warnings, estado = [], "ok"
    if snr < 10:
        warnings.append(f"SNR estimada baja ({snr:.1f} dB): la transcripción puede fallar")
        estado = "degradada"
    if clip > CLIP_WARN_FRAC:
        warnings.append(f"audio saturado ({clip:.1%} de muestras)")
        estado = "degradada"
    if peak < 0.01:
        warnings.append("nivel de señal muy bajo (casi silencio)")
        estado = "degradada"
    return {"fs": fs, "duracion_s": round(x.size / fs, 3), "snr_db_est": round(snr, 1),
            "silencio_frac": round(silence, 3), "pico": round(peak, 3),
            "clip_frac": round(clip, 4), "estado": estado, "warnings": warnings}


def normalize_audio(x: np.ndarray) -> np.ndarray:
    """Quita el DC y normaliza el pico a 0.9 (acondicionamiento de amplitud)."""
    x = x - float(np.mean(x))
    m = float(np.max(np.abs(x)))
    return (0.9 * x / m).astype(np.float32) if m > 0 else x


# ----------------------------------------------------------------------
# Construcción de tramas
# ----------------------------------------------------------------------
def expand_paths(paths: list[str]) -> list[str]:
    out: list[str] = []
    for p in paths:
        pp = Path(p)
        if pp.is_dir():
            out += sorted(str(f) for f in pp.iterdir()
                          if f.suffix.lower() in DATA_EXT | AUDIO_EXT)
        else:
            out.append(str(pp))
    return out


def build_frame(text: str = "", files: Optional[list[str]] = None,
                signal: Any = None, fs: Optional[float] = None,
                event: Optional[dict] = None, meta: Optional[dict] = None) -> Frame:
    """Construye una trama a partir de lo que entregue la interfaz."""
    meta = dict(meta or {})
    text = (text or "").strip()
    if signal is not None:
        payload = {"samples": signal} if not isinstance(signal, dict) else dict(signal)
        return Frame(kind="signal", text=text, payload=payload, fs=fs, meta=meta)
    if event:
        return Frame(kind="event", text=text, payload=dict(event), fs=fs, meta=meta)
    if files:
        paths = expand_paths([f for f in files if f])
        audio = [p for p in paths if Path(p).suffix.lower() in AUDIO_EXT]
        if audio and len(audio) == len(paths):
            return Frame(kind="audio", text=text, payload={"path": audio[0], "paths": audio},
                         meta=meta)
        return Frame(kind="file", text=text, payload={"paths": paths}, meta=meta)
    if not text:
        raise AgentError("entrada vacía: escribe una consulta o adjunta datos")
    return Frame(kind="text", text=text, meta=meta)


def condition_frame(frame: Frame) -> Frame:
    """Acondiciona la trama in-place (devuelve la misma) y rellena quality."""
    q: dict[str, Any] = {"estado": "ok", "warnings": []}
    try:
        if frame.kind == "signal":
            p = frame.payload
            if "accel" in p:  # acelerómetro de 3 ejes (n, 3)
                a = np.asarray(p["accel"], dtype=float)
                if a.ndim != 2 or a.shape[1] != 3:
                    raise AgentError("accel debe tener forma (n, 3): ejes x, y, z")
                cols, reps = [], []
                for i, ax in enumerate("xyz"):
                    c, r = condition_signal(a[:, i], frame.fs, name=f"eje {ax}")
                    cols.append(c); reps.append(r)
                p["accel"] = np.stack(cols, axis=1)
                q.update(reps[0]); q["warnings"] = sorted({w for r in reps for w in r["warnings"]})
                q["estado"] = "degradada" if q["warnings"] else "ok"
            else:
                key = "samples" if "samples" in p else None
                if key is None:
                    raise AgentError("la trama de señal requiere 'samples' o 'accel'")
                p[key], rep = condition_signal(p[key], frame.fs)
                q.update(rep)
        elif frame.kind == "audio":
            try:
                x, fs = load_audio(frame.payload["path"])
                q.update(audio_quality(x, fs))
                frame.payload["_audio"] = normalize_audio(x)
                frame.payload["_audio_fs"] = fs
            except AgentError as exc:
                # no se rechaza: el agente de voz puede seguir con una
                # transcripción manual (mismo respaldo que se usó en Snowflake)
                q["estado"] = "degradada"
                q["warnings"].append(f"audio no decodificable: {exc}")
                frame.payload["_audio_error"] = str(exc)
        elif frame.kind == "file":
            paths = frame.payload.get("paths", [])
            if not paths:
                raise AgentError("no se encontraron archivos en la entrada")
            missing = [p for p in paths if not Path(p).exists()]
            if missing:
                q["warnings"].append(f"{len(missing)} archivo(s) no existen")
                q["estado"] = "degradada"
    except AgentError as exc:
        q["estado"] = "rechazada"
        q["warnings"].append(str(exc))
        q["error"] = str(exc)
    frame.quality = q
    return frame
