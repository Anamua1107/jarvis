"""Orquestador central JARVIS.

Pipeline por petición::

    entrada -> acondicionamiento (ingesta) -> router -> agente(s) -> consolidación
                                   \\______________ bitácora (SQLite) ______________/
"""
from __future__ import annotations

import time
import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field

from core.base import AgentResult, Frame
from core.llm import get_llm
from core.registry import AgentRegistry
from core.router import route
from ingestion.conditioning import condition_frame
from observability.logger import ExecutionLog

HELP_TEXT = (
    "No identifiqué qué agente debe atender la petición. Puedo ayudarte con:\n"
    "- **Radioenlace (A2):** «viabilidad de un enlace de 130 km a 5 GHz»\n"
    "- **Sísmica/espectral (A3):** «analiza la señal sísmica con FFT y Welch»\n"
    "- **Actividad (A4):** «simula una persona corriendo»\n"
    "- **Voz (A5):** adjunta una nota de voz\n"
    "- **Capturas RF (A1):** adjunta archivos CSV/XLSX de capturas\n"
    "- **Redes móviles (A6):** «¿por qué el Caso 1 no puede ser 4G?»"
)


class JarvisResponse(BaseModel):
    ok: bool
    status: str  # ok | error | rechazada | sin_ruta | parcial
    text: str
    agents: list[str] = Field(default_factory=list)
    results: list[AgentResult] = Field(default_factory=list)
    route_reason: str = ""
    quality: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = 0.0
    session_id: str = "default"


class Orchestrator:
    def __init__(self, registry: Optional[AgentRegistry] = None,
                 log: Optional[ExecutionLog] = None, use_llm: bool = True,
                 max_history: int = 20):
        self.registry = registry or AgentRegistry()
        self.log = log or ExecutionLog()
        self.use_llm = use_llm
        self.max_history = max_history
        self.sessions: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    def _session(self, sid: str) -> dict[str, Any]:
        return self.sessions.setdefault(sid, {"history": [], "last_agent": None})

    def new_session(self) -> str:
        return uuid.uuid4().hex[:8]

    @staticmethod
    def _summary(frame: Frame) -> str:
        if frame.kind == "text":
            return frame.text
        if frame.kind in ("audio", "file"):
            paths = frame.payload.get("paths") or [frame.payload.get("path", "")]
            return f"{frame.text} [{len(paths)} archivo(s): " + ", ".join(
                str(p).split("/")[-1] for p in paths[:5]) + "]"
        if frame.kind == "signal":
            n = len(frame.payload.get("samples", frame.payload.get("accel", [])))
            return f"{frame.text} [señal n={n}, fs={frame.fs}]"
        return f"{frame.text} [evento {list(frame.payload)[:5]}]"

    # ------------------------------------------------------------------
    def handle(self, frame: Frame, session_id: str = "default") -> JarvisResponse:
        t0 = time.perf_counter()
        sess = self._session(session_id)
        frame = condition_frame(frame)
        q = frame.quality
        entrada = self._summary(frame)

        if q.get("estado") == "rechazada":
            ms = (time.perf_counter() - t0) * 1000
            self.log.record(sesion=session_id, agente=None, ruta_motivo="ingesta",
                            tipo_entrada=frame.kind, entrada=entrada, estado="rechazada",
                            calidad="rechazada", latencia_ms=ms,
                            advertencias=q.get("warnings", []), error=q.get("error"))
            return JarvisResponse(
                ok=False, status="rechazada", quality=q, session_id=session_id,
                latency_ms=round(ms, 2),
                text=f"⛔ Entrada rechazada en la capa de ingesta: {q.get('error')}")

        r = route(frame, self.registry.cards(), self.registry.ids(), sess["last_agent"])
        if not r.found:
            ms = (time.perf_counter() - t0) * 1000
            self.log.record(sesion=session_id, agente=None, ruta_motivo=r.reason,
                            tipo_entrada=frame.kind, entrada=entrada, estado="sin_ruta",
                            calidad=q.get("estado", "ok"), latencia_ms=ms,
                            advertencias=q.get("warnings", []), error=None)
            return JarvisResponse(ok=False, status="sin_ruta", text=HELP_TEXT,
                                  route_reason=r.reason, quality=q,
                                  session_id=session_id, latency_ms=round(ms, 2))

        context = {"session": list(sess["history"]), "session_id": session_id,
                   "llm": get_llm() if self.use_llm else None, "prev_results": []}
        results: list[AgentResult] = []
        for aid in r.agents:
            agent = self.registry.get(aid)
            res = agent.run(frame, context)
            results.append(res)
            context["prev_results"].append(res)
            self.log.record(
                sesion=session_id, agente=aid, ruta_motivo=r.reason,
                tipo_entrada=frame.kind, entrada=entrada,
                estado="ok" if res.ok else "error", calidad=q.get("estado", "ok"),
                latencia_ms=res.latency_ms, advertencias=res.warnings, error=res.error)
            if res.ok:
                sess["last_agent"] = aid

        n_ok = sum(r_.ok for r_ in results)
        status = "ok" if n_ok == len(results) else ("parcial" if n_ok else "error")
        text = self._consolidate(results)
        sess["history"].append({"role": "user", "content": entrada})
        sess["history"].append({"role": "assistant", "content": text[:1500]})
        sess["history"] = sess["history"][-self.max_history:]
        ms = (time.perf_counter() - t0) * 1000
        return JarvisResponse(ok=n_ok > 0, status=status, text=text, agents=r.agents,
                              results=results, route_reason=r.reason, quality=q,
                              session_id=session_id, latency_ms=round(ms, 2))

    # ------------------------------------------------------------------
    def ask(self, text: str, session_id: str = "default", **meta) -> JarvisResponse:
        """Atajo para consultas de texto."""
        return self.handle(Frame(kind="text", text=text, meta=meta), session_id)

    def _consolidate(self, results: list[AgentResult]) -> str:
        names = {c.id: c.name for c in self.registry.cards()}
        parts = []
        for res in results:
            body = res.message if res.ok else f"⚠️ {res.message}"
            if res.warnings:
                body += "\n\n" + "\n".join(f"- ⚠️ {w}" for w in res.warnings)
            parts.append(body if len(results) == 1 else
                         f"### {res.agent_id} · {names.get(res.agent_id, '')}\n{body}")
        return "\n\n".join(parts)
