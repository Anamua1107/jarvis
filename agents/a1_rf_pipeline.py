"""A1 · Pipeline de capturas RF: ingestión por lotes -> features -> clasificación.

Portado del cuestionario de sustentación (flujo MATLAB):

1. ``dir`` + ``for``  -> listar y recorrer los archivos de captura (glob);
2. ``try/catch`` + ``ME.message`` -> un archivo corrupto no tumba el lote; el
   error (archivo + mensaje) queda registrado;
3. ``Cell Array`` -> lista de vectores de longitud distinta (sin recortar ni
   rellenar con ceros);
4. máscara lógica ``x(abs(x - mediana) < umbral)`` -> filtrado vectorizado de
   atípicos; la **mediana** (robusta) en lugar de la media como referencia;
5. features resumidas (energía, picos, media, mediana, varianza, ...) en una
   tabla con ``VariableNames`` (DataFrame con columnas nombradas);
6. clasificador (en lugar de Classification Learner App: RandomForest).

Clases de demostración (el cuestionario no fija etiquetas; son un supuesto
del equipo, fácil de cambiar): ``libre`` (solo ruido), ``ocupado`` (portadora
presente) e ``interferido`` (pulsos intermitentes).
"""
from __future__ import annotations

import re
import warnings as _w
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from scipy.signal import find_peaks, welch
from sklearn.ensemble import RandomForestClassifier

from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame
from ingestion.conditioning import DATA_EXT, expand_paths, robust_sigma

CLASES = ["libre", "ocupado", "interferido"]
FEATURES = ["energia", "n_picos", "media", "mediana", "varianza", "frac_atipicos", "ratio_espectral_db"]
UMBRAL_MAD = 6.0
FS_DEMO = 1000.0


# ----------------------------------------------------------------------
# Lectura robusta de un archivo
# ----------------------------------------------------------------------
def read_capture(path: str) -> np.ndarray:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"no existe: {p.name}")
    if p.stat().st_size == 0:
        raise ValueError("archivo vacío")
    ext = p.suffix.lower()
    if ext == ".npy":
        x = np.load(p, allow_pickle=False).ravel()
    elif ext in (".xlsx", ".xls"):
        df = pd.read_excel(p, header=None)
        x = pd.to_numeric(df.iloc[:, 0], errors="coerce").to_numpy()
    elif ext in (".csv", ".txt"):
        df = pd.read_csv(p, header=None, sep=r"[,;\s]+", engine="python")
        x = pd.to_numeric(df.iloc[:, 0], errors="coerce").to_numpy()
    else:
        raise ValueError(f"formato no soportado: {ext}")
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if x.size < 64:
        raise ValueError(f"muy pocas muestras numéricas válidas ({x.size})")
    return x


# ----------------------------------------------------------------------
# Features
# ----------------------------------------------------------------------
def extract_features(x: np.ndarray, fs: float = FS_DEMO) -> dict[str, float]:
    x = np.asarray(x, float)
    med = np.median(x)
    sig = robust_sigma(x) or 1e-12
    mask = np.abs(x - med) < UMBRAL_MAD * sig          # máscara lógica (vectorizado)
    frac_atip = 1.0 - float(mask.mean())
    xc = x[mask]                                         # señal "limpia"
    pk, _ = find_peaks(xc, prominence=3 * robust_sigma(xc))
    f, P = welch(xc - xc.mean(), fs=fs, nperseg=min(512, xc.size))
    ratio = 10 * np.log10(P.max() / (np.median(P) + 1e-30) + 1e-30)
    return {"energia": float(np.sum(xc**2) / xc.size),   # energía por muestra (comparable entre longitudes)
            "n_picos": float(len(pk) / xc.size * 1000),   # picos por cada 1000 muestras
            "media": float(xc.mean()), "mediana": float(np.median(xc)),
            "varianza": float(xc.var()), "frac_atipicos": frac_atip,
            "ratio_espectral_db": float(ratio)}


# ----------------------------------------------------------------------
# Datos sintéticos (para entrenar y para la demo)
# ----------------------------------------------------------------------
def synth_capture(clase: str, rng: np.random.Generator, n: int = 4000, fs: float = FS_DEMO) -> np.ndarray:
    t = np.arange(n) / fs
    x = 0.3 * rng.standard_normal(n)
    if clase == "ocupado":
        x += rng.uniform(0.6, 1.2) * np.sin(2 * np.pi * rng.uniform(50, 400) * t + rng.uniform(0, 6.28))
    elif clase == "interferido":
        k = rng.integers(8, 25)
        idx = rng.choice(n, k, replace=False)
        x[idx] += rng.choice([-1, 1], k) * rng.uniform(4, 9, k)
    return x


def make_demo_dataset(folder: str, seed: int = 11, per_class: int = 4, corrupt: bool = True) -> list[str]:
    """Crea capturas de longitud variable (+ un xlsx corrupto y un csv vacío)."""
    rng = np.random.default_rng(seed)
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for c in CLASES:
        for i in range(per_class):
            x = synth_capture(c, rng, n=int(rng.integers(2500, 6000)))
            p = d / f"{c}_{i + 1:02d}.csv"
            pd.DataFrame({"amplitud": x}).to_csv(p, index=False, header=False)
            out.append(str(p))
    if corrupt:
        bad = d / "corrupto_01.xlsx"
        bad.write_bytes(b"PK\x03\x04 esto no es un excel valido \x00\xff\xfe")
        empty = d / "vacio_01.csv"
        empty.write_text("")
        out += [str(bad), str(empty)]
    return out


_MODEL: Optional[RandomForestClassifier] = None


def get_model() -> RandomForestClassifier:
    """Entrena (una vez) con datos sintéticos de semilla fija: reproducible."""
    global _MODEL
    if _MODEL is None:
        rng = np.random.default_rng(2026)
        X, y = [], []
        for c in CLASES:
            for _ in range(80):
                feats = extract_features(synth_capture(c, rng, n=int(rng.integers(2000, 7000))))
                X.append([feats[k] for k in FEATURES]); y.append(c)
        _MODEL = RandomForestClassifier(n_estimators=120, random_state=0).fit(
            pd.DataFrame(X, columns=FEATURES), y)
    return _MODEL


# ----------------------------------------------------------------------
class RFPipelineAgent(BaseAgent):
    card = AgentCard(
        id="A1", name="Pipeline de capturas RF (ingestión, features, clasificación)", version="1.0.0",
        authors=["Ana María Ávila"], integration_date="2026-12-14",
        role="Procesa lotes de capturas de sensores RF: lee, filtra atípicos, extrae features y clasifica.",
        domain="archivos (CSV/XLSX/NPY) -> tabla de features + etiqueta",
        stages=["Preprocesamiento: listado con glob, lectura aislada por archivo (try/except), lista de longitudes variables",
                "Transformación: máscara lógica de atípicos con mediana + MAD",
                "Análisis: energía, picos, media, mediana, varianza, fracción de atípicos, razón espectral",
                "Regla de decisión: RandomForest (libre / ocupado / interferido); salida: tabla + bitácora de fallos"],
        contract_in="Frame file {paths:[archivos o carpetas]} o texto «genera capturas de ejemplo»",
        contract_out="data: {tabla:[{archivo, features..., prediccion}], fallidos:[{archivo, error}], resumen}",
        failure_modes=["archivo corrupto/vacío/formato inválido -> se registra {archivo, mensaje} y se continúa",
                       "ningún archivo válido -> AgentError",
                       "etiqueta en el nombre (libre_01.csv) permite calcular la tasa de acierto"],
        source_activity="Cuestionario de sustentación: Diseño de Pipeline de Procesamiento e IA",
        keywords=["capturas de ejemplo", "lote de capturas", "capturas rf", "lote", "carpeta", "archivos de captura", "sensor de radiofrecuencia",
                  "sensor rf", "antena", "monitoreo", "dataset", "clasificar capturas", "features",
                  "caracteristicas", "atipicos", "outliers", "mediana", "classification learner"],
    )

    def validate(self, frame: Frame) -> None:
        pass

    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        warnings: list[str] = []
        if frame.kind == "file":
            paths = expand_paths(frame.payload.get("paths", []))
            origen = f"{len(paths)} archivo(s) recibidos"
        elif re.search(r"ejemplo|demo|simul|genera", frame.text.lower()):
            folder = str(Path(frame.meta.get("out_dir", "outputs")) / "rf_demo")
            paths = make_demo_dataset(folder, seed=int(frame.meta.get("seed", 11)))
            origen = f"lote sintético generado en {folder} (incluye 1 xlsx corrupto y 1 csv vacío)"
        else:
            raise AgentError("adjunta archivos/carpeta de capturas o pide «genera capturas de ejemplo»")
        paths = [p for p in paths if Path(p).suffix.lower() in DATA_EXT or not Path(p).exists()]
        if not paths:
            raise AgentError("no hay archivos de captura (CSV, XLSX, TXT o NPY)")

        señales: list[np.ndarray] = []       # equivalente al Cell Array
        nombres: list[str] = []
        fallidos: list[dict[str, str]] = []
        for p in paths:                      # equivalente a dir + for
            try:
                with _w.catch_warnings():
                    _w.simplefilter("ignore")
                    señales.append(read_capture(p))
                nombres.append(Path(p).name)
            except Exception as exc:         # equivalente a catch ME
                fallidos.append({"archivo": Path(p).name, "error": f"{type(exc).__name__}: {exc}"})
        if not señales:
            raise AgentError("ningún archivo se pudo leer: " +
                             "; ".join(f"{f['archivo']} ({f['error']})" for f in fallidos[:3]))
        if fallidos:
            warnings.append(f"{len(fallidos)} archivo(s) omitidos (ver bitácora del lote)")

        rows = []
        for nom, x in zip(nombres, señales):
            f = extract_features(x)
            rows.append({"archivo": nom, "n_muestras": int(x.size), **{k: round(v, 4) for k, v in f.items()}})
        df = pd.DataFrame(rows)                             # columnas con nombre (VariableNames)
        pred = get_model().predict(df[FEATURES])
        proba = get_model().predict_proba(df[FEATURES]).max(axis=1)
        df["prediccion"] = pred
        df["confianza"] = np.round(proba, 2)

        # tasa de acierto si el nombre trae la etiqueta (libre_01.csv ...)
        etq = [next((c for c in CLASES if n.lower().startswith(c)), None) for n in df["archivo"]]
        etiquetados = [(e, p) for e, p in zip(etq, pred) if e]
        acc = (sum(e == p for e, p in etiquetados) / len(etiquetados)) if etiquetados else None

        conteo = df["prediccion"].value_counts().to_dict()
        msg = (f"**Pipeline RF** · {origen}\n\n"
               f"- Leídos: **{len(señales)}** · omitidos: **{len(fallidos)}** (longitudes entre "
               f"{min(map(len, señales))} y {max(map(len, señales))} muestras, sin recortar ni rellenar).\n"
               f"- Predicciones: " + ", ".join(f"{k}: {v}" for k, v in conteo.items()))
        if acc is not None:
            msg += f"\n- Acierto frente a la etiqueta del nombre del archivo: **{acc:.0%}** ({len(etiquetados)} capturas)."
        if fallidos:
            msg += "\n\n**Bitácora de fallos (ME.message):**\n" + "\n".join(
                f"- `{f['archivo']}` → {f['error']}" for f in fallidos)
        msg += "\n\n" + df[["archivo", "n_muestras", "energia", "frac_atipicos",
                             "ratio_espectral_db", "prediccion", "confianza"]].to_markdown(index=False)
        return AgentResult(ok=True, agent_id=self.card.id, message=msg, warnings=warnings,
                           data={"tabla": df.to_dict("records"), "fallidos": fallidos,
                                 "acierto": acc, "n_leidos": len(señales), "n_fallidos": len(fallidos)})
