"""A2 · Simulador de radioenlace (FSPL).

Portado de ``SimuladorEnlace.m`` (MATLAB Básico, Laboratorio 1):

    FSPL(dB) = 92.4 + 20·log10(d_km) + 20·log10(f_GHz)

Decisión: enlace viable si FSPL < umbral (140 dB por defecto).
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional

from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame

UMBRAL_DB = 140.0


def fspl_db(d_km: float, f_ghz: float) -> float:
    return 92.4 + 20 * math.log10(d_km) + 20 * math.log10(f_ghz)


def max_distance_km(f_ghz: float, umbral_db: float = UMBRAL_DB) -> float:
    return 10 ** ((umbral_db - 92.4 - 20 * math.log10(f_ghz)) / 20)


def max_freq_ghz(d_km: float, umbral_db: float = UMBRAL_DB) -> float:
    return 10 ** ((umbral_db - 92.4 - 20 * math.log10(d_km)) / 20)


_NUM = r"(-?\d+(?:[.,]\d+)?)"


def parse_text(text: str) -> dict[str, Any]:
    """Extrae distancia, frecuencia y nombres de puntos de una frase libre."""
    t = text.replace(",", ".") if re.search(r"\d,\d", text) else text
    out: dict[str, Any] = {}
    m = re.search(_NUM + r"\s*km\b", t, re.I)
    if m:
        out["distance_km"] = float(m.group(1))
    m = re.search(_NUM + r"\s*(ghz|mhz)\b", t, re.I)
    if m:
        v = float(m.group(1))
        out["freq_ghz"] = v / 1000 if m.group(2).lower() == "mhz" else v
    m = (re.search(r"(?:entre|de)\s+([A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)\s+(?:y|a)\s+([A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)", text)
         or re.search(r"([A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)\s*[-–—]\s*([A-ZÁÉÍÓÚÑ][\wáéíóúñ]+)", text))
    if m:
        out["punto_a"], out["punto_b"] = m.group(1), m.group(2)
    return out


class RadioenlaceAgent(BaseAgent):
    card = AgentCard(
        id="A2", name="Simulador de radioenlace (FSPL)", version="1.0.0",
        authors=["Ana María Ávila Gutiérrez"], integration_date="2026-12-14",
        role="Calcula la pérdida en espacio libre y decide si un radioenlace es viable.",
        domain="texto o evento -> tabla/diagnóstico",
        stages=["Preprocesamiento: extracción y validación de d (km) y f (GHz)",
                "Análisis: FSPL = 92.4 + 20log10(d) + 20log10(f)",
                "Regla de decisión: viable si FSPL < 140 dB",
                "Salida: FSPL, diagnóstico, alcance máximo y frecuencia máxima"],
        contract_in="Texto con «N km» y «N GHz», o evento {distance_km, freq_ghz, "
                    "[punto_a, punto_b, umbral_db]}",
        contract_out="data: {fspl_db, viable, umbral_db, margen_db, d_max_km, f_max_ghz}",
        failure_modes=["distancia o frecuencia ausentes/≤0 -> AgentError con mensaje claro",
                       "valores absurdos (>40 000 km, >1 THz) -> advertencia"],
        source_activity="MATLAB Básico - Laboratorio 1: Tu primer script",
        keywords=["radioenlace", "enlace", "fspl", "espacio libre", "viabilidad",
                  "viable", "atenuacion de espacio", "distancia", "repetidor",
                  "perdida de trayectoria", "link budget"],
    )

    @staticmethod
    def _params(frame: Frame) -> dict[str, Any]:
        p = dict(frame.payload) if frame.kind == "event" else {}
        p.setdefault("distance_km", p.pop("distancia_km", None))
        p.setdefault("freq_ghz", p.pop("frecuencia_ghz", None))
        from_text = parse_text(frame.text) if frame.text else {}
        for k, v in from_text.items():
            if p.get(k) is None:
                p[k] = v
        return p

    def validate(self, frame: Frame) -> None:
        p = self._params(frame)
        d, f = p.get("distance_km"), p.get("freq_ghz")
        if d is None or f is None:
            faltan = [n for n, v in (("distancia (km)", d), ("frecuencia (GHz)", f)) if v is None]
            raise AgentError("faltan datos: " + " y ".join(faltan) +
                             ". Ejemplo: «enlace Bogotá–Ibagué de 130 km a 5 GHz»")
        try:
            d, f = float(d), float(f)
        except (TypeError, ValueError):
            raise AgentError("distancia y frecuencia deben ser números")
        if not (math.isfinite(d) and math.isfinite(f)) or d <= 0 or f <= 0:
            raise AgentError(f"distancia y frecuencia deben ser positivas (d={d}, f={f})")

    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        p = self._params(frame)
        d, f = float(p["distance_km"]), float(p["freq_ghz"])
        umbral = float(p.get("umbral_db") or UMBRAL_DB)
        a, b = p.get("punto_a") or "A", p.get("punto_b") or "B"

        fspl = fspl_db(d, f)
        viable = fspl < umbral
        d_max, f_max = max_distance_km(f, umbral), max_freq_ghz(d, umbral)
        warnings = []
        if d > 40000:
            warnings.append(f"distancia {d:g} km mayor que la circunferencia terrestre")
        if f > 1000:
            warnings.append(f"frecuencia {f:g} GHz fuera de rango práctico (>1 THz)")

        estado = ("**VIABLE**: la atenuación está dentro de los límites operativos."
                  if viable else
                  "**NO VIABLE**: la pérdida es muy alta; se requiere repetidor, "
                  "más potencia o antenas de mayor ganancia.")
        msg = (f"**Enlace {a} – {b}** ({d:g} km, {f:g} GHz)\n\n"
               f"- Pérdida en espacio libre (FSPL): **{fspl:.2f} dB** (umbral {umbral:g} dB, "
               f"margen {umbral - fspl:+.2f} dB)\n"
               f"- Diagnóstico: {estado}\n"
               f"- A {f:g} GHz el alcance máximo en espacio libre es ≈ {d_max:.1f} km; "
               f"a {d:g} km la frecuencia máxima es ≈ {f_max:.2f} GHz.\n"
               f"- Regla útil: duplicar distancia o frecuencia suma ≈ 6 dB.")
        return AgentResult(
            ok=True, agent_id=self.card.id, message=msg, warnings=warnings,
            data={"distance_km": d, "freq_ghz": f, "fspl_db": round(fspl, 2),
                  "viable": viable, "umbral_db": umbral,
                  "margen_db": round(umbral - fspl, 2),
                  "d_max_km": round(d_max, 2), "f_max_ghz": round(f_max, 3)})
