"""Router: decide qué agente (o cadena de agentes) atiende una trama.

Reglas de despacho, de mayor a menor prioridad:

1. ``frame.meta['agent']`` (pestaña directa de la interfaz).
2. Tipo de trama: audio -> A5; archivos -> A1 (o A5 si todos son audio);
   acelerómetro -> A4; ``payload['domain']`` explícito.
3. Puntuación por palabras clave del texto (sin tildes, minúsculas) más
   patrones numéricos (``130 km``, ``5 GHz``...).
4. Continuidad de contexto: una pregunta corta sin pistas se envía al último
   agente usado en la sesión.

Si dos agentes puntúan alto y distinto, se devuelve una *cadena* y el
orquestador ejecuta ambos y consolida la respuesta.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional

from core.base import AgentCard, Frame

MIN_SCORE = 2.0
CHAIN_RATIO = 0.6


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


@dataclass
class Route:
    agents: list[str] = field(default_factory=list)
    reason: str = ""
    scores: dict[str, float] = field(default_factory=dict)

    @property
    def found(self) -> bool:
        return bool(self.agents)


# patrones numéricos que refuerzan un agente
_PATTERNS = {
    "A2": [(r"\b\d+(?:[.,]\d+)?\s*km\b", 2.0), (r"\bfspl\b", 3.0)],
    "A6": [(r"\b[3-6]\s*g\b", 2.0), (r"\bcaso\s*[1-4]\b", 2.0), (r"\bitem\s*\d+\b", 2.0),
           (r"\bris\b", 2.0), (r"\b\d+(?:\.\d+)?\s*(?:y|a)\s*\d+(?:\.\d+)?\s*ghz\b", 2.0)],
    "A3": [(r"\b60\s*hz\b", 1.0), (r"\bfs\s*=", 1.0)],
    "A5": [(r"transcripcion\s*:", 3.0)],
    "A1": [(r"\bcapturas?\b", 1.0), (r"\b(?:xlsx|csv)\b", 1.0)],
}

# mensajes cortos que solo tienen sentido como continuación de la conversación
_FOLLOWUP = re.compile(r"^\s*(?:y\b|entonces|por que|porque|y si|que pasa|cual|explica|"
                       r"dame|mas detalle|amplia|y por)")


def score_text(text: str, cards: list[AgentCard]) -> dict[str, float]:
    t = norm(text)
    scores: dict[str, float] = {}
    for c in cards:
        s = 0.0
        for kw in c.keywords:
            k = norm(kw)
            if re.search(r"(?<![a-z0-9])" + re.escape(k), t):
                s += 2.0 if " " in k else 1.0
        for pat, w in _PATTERNS.get(c.id, []):
            if re.search(pat, t):
                s += w
        if s:
            scores[c.id] = s
    return scores


def route(frame: Frame, cards: list[AgentCard], available: list[str],
          last_agent: Optional[str] = None) -> Route:
    ids = set(available)

    def pick(aid: str, reason: str) -> Route:
        if aid in ids:
            return Route([aid], reason, {aid: 99.0})
        return Route([], f"{reason} (pero {aid} no está disponible)")

    # 1) forzado por la interfaz
    forced = frame.meta.get("agent")
    if forced:
        return pick(forced, "agente elegido explícitamente")

    # 2) por tipo de trama
    p = frame.payload
    if frame.kind == "audio":
        return pick("A5", "entrada de audio -> voz/transcripción")
    if frame.kind == "file":
        return pick("A1", "lote de archivos de captura -> pipeline RF")
    if frame.kind == "signal":
        dom = str(p.get("domain", "")).lower()
        if "accel" in p or dom in {"actividad", "acelerometro", "a4"}:
            return pick("A4", "señal de acelerómetro -> actividad física")
        if dom in {"sismica", "espectral", "a3"}:
            return pick("A3", "dominio sísmico/espectral")
        if dom in {"rf", "a1"}:
            return pick("A1", "dominio RF")
    if frame.kind == "event":
        if "distance_km" in p or "distancia_km" in p:
            return pick("A2", "evento con distancia/frecuencia -> radioenlace")
        if p.get("agent"):
            return pick(str(p["agent"]), "agente indicado en el evento")

    # 3) palabras clave
    scores = score_text(frame.text, [c for c in cards if c.id in ids])
    if scores:
        ranked = sorted(scores.items(), key=lambda kv: -kv[1])
        top_id, top = ranked[0]
        if top >= MIN_SCORE:
            agents = [top_id]
            if len(ranked) > 1:
                sec_id, sec = ranked[1]
                if sec >= max(MIN_SCORE, CHAIN_RATIO * top):
                    agents.append(sec_id)
            why = "palabras clave: " + ", ".join(f"{a}={scores[a]:g}" for a in agents)
            return Route(agents, why, scores)

    # 3a) pistas débiles: mejor el agente con alguna coincidencia que ninguno
    if scores:
        top_id = max(scores, key=scores.get)
        return Route([top_id], f"coincidencia débil: {top_id}={scores[top_id]:g}", scores)

    # 3b) señal numérica sin pistas -> A3 (caso general de análisis espectral)
    if frame.kind == "signal":
        return pick("A3", "señal numérica genérica -> análisis espectral")

    # 4) continuidad de contexto
    t_norm = norm(frame.text).replace("¿", "").strip()
    if (last_agent and last_agent in ids and frame.text and len(t_norm.split()) <= 10
            and _FOLLOWUP.search(t_norm)):
        return Route([last_agent], f"continuidad de sesión con {last_agent}", scores)

    return Route([], "sin coincidencias", scores)
