"""Contrato común de todos los agentes de JARVIS.

Cada agente hereda de :class:`BaseAgent`, declara una :class:`AgentCard`
(ficha técnica) y implementa ``validate`` y ``process``. El método ``run``
envuelve ambos con manejo de fallos y medición de latencia, de modo que un
agente defectuoso nunca tumba al orquestador.
"""
from __future__ import annotations

import time
import traceback
from abc import ABC, abstractmethod
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

FrameKind = Literal["text", "signal", "audio", "file", "event"]


class Frame(BaseModel):
    """Trama de entrada normalizada que viaja por JARVIS.

    * ``text``   : consulta en lenguaje natural o comando.
    * ``signal`` : serie numérica (``payload['samples']``) con ``fs``.
    * ``audio``  : ruta a un archivo de audio (``payload['path']``).
    * ``file``   : una o varias rutas (``payload['paths']``) para lotes.
    * ``event``  : diccionario estructurado (p. ej. parámetros de un enlace).
    """

    kind: FrameKind = "text"
    text: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)
    fs: Optional[float] = None
    meta: dict[str, Any] = Field(default_factory=dict)
    #: se llena en la capa de ingesta (calidad de la señal, avisos)
    quality: dict[str, Any] = Field(default_factory=dict)


class AgentCard(BaseModel):
    """Ficha técnica exigida por la guía (sección 3)."""

    id: str
    name: str
    version: str
    authors: list[str]
    integration_date: str
    role: str
    domain: str  # tipo de entrada/salida: texto, audio/señal, tabla, evento
    stages: list[str]  # preproceso -> análisis -> regla de decisión -> salida
    contract_in: str
    contract_out: str
    env_vars: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    failure_modes: list[str] = Field(default_factory=list)
    source_activity: str = ""
    keywords: list[str] = Field(default_factory=list)  # para el router
    status: str = "integrado"  # integrado | parcial | pendiente


class AgentResult(BaseModel):
    ok: bool
    agent_id: str
    message: str = ""  # resumen legible en español
    data: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    artifacts: dict[str, str] = Field(default_factory=dict)  # nombre -> ruta
    error: Optional[str] = None
    latency_ms: float = 0.0


class AgentError(Exception):
    """Error controlado (entrada inválida, recurso no disponible, etc.)."""


class BaseAgent(ABC):
    card: AgentCard

    def validate(self, frame: Frame) -> None:  # pragma: no cover - por defecto nada
        """Lanza :class:`AgentError` si la trama no cumple el contrato."""

    @abstractmethod
    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        ...

    # ------------------------------------------------------------------
    def run(self, frame: Frame, context: Optional[dict[str, Any]] = None) -> AgentResult:
        context = context or {}
        t0 = time.perf_counter()
        try:
            self.validate(frame)
            result = self.process(frame, context)
        except AgentError as exc:
            result = AgentResult(
                ok=False, agent_id=self.card.id, error=str(exc),
                message=f"No se pudo procesar la entrada: {exc}",
            )
        except Exception as exc:  # fallo inesperado: se registra, no se propaga
            result = AgentResult(
                ok=False, agent_id=self.card.id,
                error=f"{type(exc).__name__}: {exc}",
                message="Error interno del agente (revisa la bitácora).",
                data={"traceback": traceback.format_exc(limit=4)},
            )
        result.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        # las advertencias de la capa de ingesta se propagan al resultado
        for w in frame.quality.get("warnings", []):
            if w not in result.warnings:
                result.warnings.append(w)
        return result
