"""Registro de agentes: carga cada módulo de forma aislada.

Si un agente falla al importarse (dependencia ausente, error de sintaxis) se
registra como *no disponible* y el resto de JARVIS sigue funcionando.
"""
from __future__ import annotations

import importlib
import logging
from typing import Optional

from core.base import AgentCard, BaseAgent

log = logging.getLogger("jarvis")

# (id, módulo, clase) — el orden define el orden del catálogo
AGENT_SPECS = [
    ("A1", "agents.a1_rf_pipeline", "RFPipelineAgent"),
    ("A2", "agents.a2_radioenlace", "RadioenlaceAgent"),
    ("A3", "agents.a3_espectral", "EspectralAgent"),
    ("A4", "agents.a4_actividad", "ActividadAgent"),
    ("A5", "agents.a5_voz_medallon", "VozMedallonAgent"),
    ("A6", "agents.a6_senalmovil", "SenalMovilAgent"),
]


class AgentRegistry:
    def __init__(self, specs=AGENT_SPECS):
        self._agents: dict[str, BaseAgent] = {}
        self.unavailable: dict[str, str] = {}
        for aid, mod, cls in specs:
            try:
                m = importlib.import_module(mod)
                self._agents[aid] = getattr(m, cls)()
            except Exception as exc:  # aislamiento de fallos de carga
                self.unavailable[aid] = f"{type(exc).__name__}: {exc}"
                log.error("agente %s no disponible: %s", aid, exc)

    def get(self, agent_id: str) -> Optional[BaseAgent]:
        return self._agents.get(agent_id)

    def ids(self) -> list[str]:
        return list(self._agents)

    def cards(self) -> list[AgentCard]:
        return [a.card for a in self._agents.values()]

    def register(self, agent: BaseAgent) -> None:
        """Permite agregar (o reemplazar) un agente en tiempo de ejecución."""
        self._agents[agent.card.id] = agent
        self.unavailable.pop(agent.card.id, None)
