"""Casos de demostración y de prueba de extremo a extremo.

Se usan en tres sitios, para que lo que se *muestra* sea lo mismo que lo que se
*mide*: la pestaña «Pruebas de error» de la interfaz, la suite de pytest y el
generador del informe de pruebas (``scripts/run_test_report.py``).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from agents.a3_espectral import simulate
from core.base import Frame
from ingestion.conditioning import build_frame

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"


@dataclass
class Case:
    id: str
    titulo: str
    agente: str                 # agente esperado ("" si ninguno)
    estado_esperado: str        # estado de JarvisResponse esperado
    tipo: str                   # normal | error | degradada
    build: Callable[[], Frame]
    verifica: str = ""          # qué se verifica además del estado


def _a(path):  # ruta absoluta de un ejemplo
    return str(SAMPLES / path)


def _nan_signal() -> Frame:
    x, _ = simulate()
    x = x.copy(); x[: int(0.25 * x.size)] = np.nan
    return build_frame(signal=x, fs=500, meta={"agent": "A3"})


def _audio(name: str, transcript=None, db="outputs/demo_medallon.db") -> Frame:
    f = build_frame(files=[_a(name)], meta={"db_path": db})
    if transcript:
        f.payload["transcript"] = transcript
    return f


CASES: list[Case] = [
    Case("N1", "Radioenlace Bogotá–Ibagué 130 km a 5 GHz", "A2", "ok", "normal",
         lambda: Frame(kind="text", text="¿Es viable un enlace Bogotá–Ibagué de 130 km a 5 GHz?"),
         "FSPL = 148.66 dB, NO VIABLE"),
    Case("N2", "Auditoría espectral de la señal sísmica", "A3", "ok", "normal",
         lambda: Frame(kind="text", text="analiza la señal sísmica con FFT y Welch", meta={"plots": True}),
         "f central 4.03 Hz, atenuación 60 Hz ≈ 68.7 dB"),
    Case("N3", "Secuencia quieto→caminando→corriendo→caminando→quieto", "A4", "ok", "normal",
         lambda: Frame(kind="text", text="simula una secuencia continua de actividad", meta={"plots": True}),
         "10 ventanas, los 3 estados"),
    Case("N4", "Lote de capturas RF (2 archivos defectuosos incluidos)", "A1", "ok", "normal",
         lambda: build_frame(files=[_a("rf_demo")]),
         "12 leídos, 2 omitidos"),
    Case("N5", "Nota de voz de queja (transcripción manual)", "A5", "ok", "normal",
         lambda: _audio("queja_cliente.wav"),
         "NEGATIVO · Queja de Cliente"),
    Case("N6", "¿Por qué el Caso 1 no puede ser 4G?", "A6", "ok", "normal",
         lambda: Frame(kind="text", text="¿Por qué el Caso 1 no puede ser 4G?"),
         "descarte de 4G (~10 ms)"),
    Case("N7", "Cadena A2 + A6: enlace de 24 GHz y retos de atenuación en 6G", "A2", "ok", "normal",
         lambda: Frame(kind="text", text="Calcula el radioenlace de 130 km a 24 GHz y explica por qué 6G sufre más atenuación"),
         "dos agentes consolidados"),
    Case("E1", "Distancia negativa (A2)", "A2", "error", "error",
         lambda: Frame(kind="text", text="enlace de -5 km a 5 GHz radioenlace"),
         "mensaje de validación claro"),
    Case("E2", "Señal sísmica DEGRADADA: ruido fuerte + impulsos + huecos (A3)", "A3", "ok", "degradada",
         lambda: Frame(kind="text", text="analiza la señal sísmica ruidosa y degradada", meta={"plots": True}),
         "interpola huecos, avisa y sigue; mide el SNR peor"),
    Case("E3", "Captura con 25 % de muestras NaN (ingesta rechaza)", "", "rechazada", "error",
         _nan_signal, "rechazada en ingesta, no llega al agente"),
    Case("E4", "Golpes al teléfono sobre la señal de carrera (A4)", "A4", "ok", "degradada",
         lambda: Frame(kind="text", text="simula una persona caminando con golpes al teléfono", meta={"plots": True}),
         "Hampel corrige; sin filtro sería CORRIENDO/QUIETO errado"),
    Case("E5", "Audio ilegible y sin transcripción (A5)", "A5", "error", "error",
         lambda: _audio("audio_corrupto.ogg"),
         "explica cómo entregar la transcripción"),
    Case("E6", "Audio solo ruido, transcripción manual (A5)", "A5", "ok", "degradada",
         lambda: _audio("ruido_blanco.wav", "Gracias, excelente servicio, todo perfecto."),
         "advierte SNR baja y sigue"),
    Case("E7", "Archivo inexistente (A1)", "A1", "error", "error",
         lambda: build_frame(files=["/no/existe/captura.csv"]),
         "bitácora de fallos con el mensaje"),
    Case("E8", "Petición sin agente (ruido en la conversación)", "", "sin_ruta", "error",
         lambda: Frame(kind="text", text="hola, ¿cómo estás?"),
         "responde con la ayuda de capacidades"),
    Case("E9", "Número ambiguo «el 1» (regla del prompt de A6)", "A6", "ok", "degradada",
         lambda: Frame(kind="text", text="En el taller de redes móviles, ¿por qué el 1 es esa generación?"),
         "pregunta si es ítem o Caso"),
]

BY_ID = {c.id: c for c in CASES}
