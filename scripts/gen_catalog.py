"""Genera docs/CATALOGO_AGENTES.md (entregable 2) desde las fichas técnicas reales.

El «estado de integración» no se escribe a mano: se verifica ejecutando cada
agente a través del orquestador con sus casos de la demo.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JARVIS_DISABLE_LLM"] = "1"

from core.demo_cases import CASES  # noqa: E402
from core.orchestrator import Orchestrator  # noqa: E402
from observability.logger import ExecutionLog  # noqa: E402

orch = Orchestrator(log=ExecutionLog(":memory:"))
cards = orch.registry.cards()

verif: dict[str, list[str]] = {}
for c in CASES:
    if not c.agente:
        continue
    r = orch.handle(c.build(), "cat-" + c.id)
    good = r.status == c.estado_esperado and c.agente in r.agents
    verif.setdefault(c.agente, []).append(f"{c.id} {'✅' if good else '❌'}")

L = ["# Catálogo de agentes integrados en JARVIS", "",
     f"*Generado automáticamente por `scripts/gen_catalog.py` el {time.strftime('%Y-%m-%d')}. Las fichas salen del código "
     "(`AgentCard` de cada agente) y el estado de integración se verifica ejecutando los casos de la demo.*", "",
     "## Tabla resumen", "",
     "| ID | Agente | Entrada → salida | Origen (actividad de clase) | Conectado al núcleo | Casos de flujo completo | Documentado |",
     "|---|---|---|---|---|---|---|"]
for c in cards:
    L.append(f"| {c.id} | {c.name} | {c.domain} | {c.source_activity} | ✅ | {' · '.join(verif.get(c.id, ['—']))} | ✅ |")
L += ["", "> **Roles por integrante:** los autores salen de las portadas de cada informe. El reparto de roles dentro de "
      "la integración (quién mantiene qué agente) debe completarlo el equipo en la columna «Responsable JARVIS» de "
      "cada ficha.", ""]

for c in cards:
    L += [f"## {c.id} · {c.name}", "",
          "| Campo | Especificación |", "|---|---|",
          f"| Identificador y nombre | **{c.id}** · {c.name} · v{c.version} · integrado el {c.integration_date} |",
          f"| Autor(es) (informe original) | {', '.join(c.authors)} |",
          "| Responsable JARVIS | *[por definir por el equipo]* |",
          f"| Actividad de origen | {c.source_activity} |",
          f"| Rol | {c.role} |",
          f"| Dominio de señal/dato | {c.domain} |",
          "| Etapas de procesamiento | " + "<br>".join(f"{i}. {s}" for i, s in enumerate(c.stages, 1)) + " |",
          f"| Contrato de entrada | {c.contract_in} |",
          f"| Contrato de salida | {c.contract_out} |",
          f"| Variables de entorno | {', '.join(c.env_vars) or 'ninguna'} |",
          f"| Dependencias | {', '.join(c.dependencies) or 'NumPy/SciPy (núcleo)'} |",
          "| Manejo de fallos | " + "<br>".join(f"• {m}" for m in c.failure_modes) + " |",
          f"| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: {' · '.join(verif.get(c.id, ['—']))} · documentado ✅ |",
          "", ]

out = ROOT / "docs" / "CATALOGO_AGENTES.md"
out.write_text("\n".join(L) + "\n", encoding="utf-8")
print("escrito", out)
