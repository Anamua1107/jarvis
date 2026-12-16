"""A6 · Ingeniero SeñalMóvil (redes móviles 3G/4G/5G/6G).

El agente original es un *Gem* de Gemini que no se puede invocar desde código.
Aquí se conserva **tal cual** su System Prompt (``knowledge/Agente_Instrucciones.md``)
y se ofrecen dos modos:

* **Con LLM** (``ANTHROPIC_API_KEY``): el System Prompt completo + el historial
  de la sesión se envían al modelo; responde como lo hacía el Gem.
* **Sin LLM** (respaldo local, para demo sin internet): se lee la «CLAVE DEL
  TALLER» del mismo archivo y se responden las preguntas del taller (ítems 1–10,
  Casos 1–4, Preguntas 1–2, comparativa y errores típicos). Respeta las reglas
  de numeración del prompt (pregunta si «el 1» es ambiguo). No improvisa
  variaciones de los casos: para eso hace falta el LLM.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Optional

from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame
from core.router import norm

PROMPT_PATH = Path(__file__).parent / "knowledge" / "Agente_Instrucciones.md"
GENS = ["3G", "4G", "5G", "6G"]


# ----------------------------------------------------------------------
# Lectura de la base de conocimiento desde el propio prompt
# ----------------------------------------------------------------------
def _section(md: str, start: str, end: Optional[str]) -> str:
    i = md.index(start)
    j = md.index(end, i + len(start)) if end else len(md)
    return md[i:j]


def parse_kb(md: str) -> dict[str, Any]:
    kb: dict[str, Any] = {"parte1": {}, "parte2": {}, "parte3": {}, "errores": [], "comparativa": {}}

    for ln in _section(md, "### Parte I\n", "### Parte II").splitlines():
        m = re.match(r"\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*([3-6]G)\s*\|\s*(.+?)\s*\|$", ln)
        if m:
            kb["parte1"][int(m.group(1))] = {"mecanismo": m.group(2), "gen": m.group(3), "razon": m.group(4)}

    for ln in _section(md, "### Parte II\n", "### Parte III").splitlines():
        m = re.match(r"(\d)\.\s+\*\*(.+?)\s*→\s*([3-6]G)\.\*\*\s*(.+)", ln)
        if not m:
            continue
        n, titulo, gen, resto = int(m.group(1)), m.group(2), m.group(3), m.group(4)
        variacion = ""
        if "Variación:" in resto:
            resto, variacion = resto.split("Variación:", 1)
        tecnica, _, desc = resto.partition("Descarte:")
        descartes: dict[str, str] = {}
        for seg in desc.split(";"):
            seg = seg.strip().rstrip(".")
            head = re.match(r"((?:[3-6]G(?:\s*(?:,|y)\s*)?)+)", seg)
            if head:
                for g in re.findall(r"[3-6]G", head.group(1)):
                    descartes[g] = seg
        kb["parte2"][n] = {"titulo": titulo, "gen": gen, "tecnica": tecnica.strip(),
                           "descartes": descartes, "variacion": variacion.strip()}
    # el taller original no da el descarte de 6G en el Caso 4; se completa con lo
    # que ya decía la entrega del agente («transición histórica a All-IP»)
    if 4 in kb["parte2"] and "6G" not in kb["parte2"][4]["descartes"]:
        kb["parte2"][4]["descartes"]["6G"] = (
            "6G (visión IMT-2030) parte de un núcleo nativo en la nube y de IA, lejos de la transición "
            "histórica de redes de circuitos a un núcleo All-IP")

    p3 = _section(md, "### Parte III", "## COMPARATIVA RÁPIDA")
    for m in re.finditer(r"\*\*Pregunta (\d)[^*]*\*\*\s*(.+)", p3):
        kb["parte3"][int(m.group(1))] = m.group(2).strip()

    for ln in _section(md, "## ERRORES QUE NUNCA DEBES COMETER", "## CLAVE DEL TALLER").splitlines():
        if ln.startswith("- "):
            kb["errores"].append(ln[2:].strip())

    rows = [ln for ln in _section(md, "## COMPARATIVA RÁPIDA", None).splitlines() if ln.startswith("|")]
    hdr = [c.strip() for c in rows[0].strip("|").split("|")]
    for ln in rows[2:]:
        cells = [c.strip() for c in ln.strip("|").split("|")]
        kb["comparativa"][cells[0]] = dict(zip(hdr[1:], cells[1:]))
    return kb


def _fmt_case(kb: dict, n: int, only: Optional[str] = None) -> str:
    c = kb["parte2"][n]
    out = f"**Caso {n}: {c['titulo']} → {c['gen']}.**\n\n**Técnica:** {c['tecnica']}\n\n"
    if only:
        out += f"**Por qué no {only}:** {c['descartes'].get(only, 'sin descarte específico en la clave del taller')}."
    else:
        out += "**Descarte:**\n" + "\n".join(f"- {t}" for t in dict.fromkeys(c["descartes"].values()))
        if c["variacion"]:
            out += f"\n\n**Variación:** {c['variacion']}"
    return out


# ----------------------------------------------------------------------
class SenalMovilAgent(BaseAgent):
    card = AgentCard(
        id="A6", name="Ingeniero SeñalMóvil (3G·4G·5G·6G)", version="1.0.0",
        authors=["Ana María Ávila Gutiérrez"], integration_date="2026-12-14",
        role="Responde y sustenta el taller «Procesos de Control de Señal en Redes Móviles».",
        domain="texto -> texto",
        stages=["Preprocesamiento: normalización del texto, detección de ítem/caso/generación",
                "Análisis: LLM con el System Prompt original, o búsqueda en la clave del taller",
                "Regla de decisión: reglas del prompt (numeración ambigua -> preguntar; sin «exclusivo»)",
                "Salida: respuesta con problema/técnica/generación/evidencia/descarte"],
        contract_in="Frame text (pregunta); historial de sesión en el contexto",
        contract_out="data: {modo: llm|local, tema}",
        env_vars=["ANTHROPIC_API_KEY (opcional)", "JARVIS_LLM_MODEL (opcional)"],
        dependencies=["anthropic (opcional)"],
        failure_modes=["sin clave de LLM -> modo local (solo preguntas del taller)",
                       "error de red/API -> se cae al modo local con advertencia",
                       "«el 1» sin indicar parte -> pregunta cuál (regla del prompt)"],
        source_activity="Agente de IA para Procesamiento de Señales (Gem «Ingeniero SeñalMóvil»)",
        keywords=["3g", "4g", "5g", "6g", "wcdma", "ofdm", "ofdma", "lte", "handover", "mimo",
                  "beamforming", "urllc", "isac", "ris", "rake", "cdma", "taller", "redes moviles",
                  "caso 1", "caso 2", "caso 3", "caso 4", "item", "mecanismo", "generacion",
                  "sub-thz", "terahercios", "imt-2030", "control de potencia"],
    )

    def __init__(self) -> None:
        self.system_prompt = PROMPT_PATH.read_text(encoding="utf-8")
        self.kb = parse_kb(self.system_prompt)

    def validate(self, frame: Frame) -> None:
        if not frame.text.strip():
            raise AgentError("escribe una pregunta sobre el taller de redes móviles")

    # ------------------------------------------------------------------
    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        warnings: list[str] = []
        llm = context.get("llm")
        if llm:
            try:
                hist = "\n".join(f"{m['role']}: {m['content']}" for m in context.get("session", [])[-6:])
                user = (f"Historial reciente de la sesión:\n{hist}\n\n" if hist else "") + \
                       f"Pregunta actual: {frame.text}"
                prev = [r for r in context.get("prev_results", []) if r.ok]
                if prev:
                    user += "\n\nDatos calculados por otros agentes de JARVIS (úsalos si ayudan):\n" + \
                            "\n".join(f"[{r.agent_id}] {r.message}" for r in prev)
                ans = llm.complete(self.system_prompt, user, max_tokens=1200)
                return AgentResult(ok=True, agent_id=self.card.id, message=ans,
                                   data={"modo": "llm", "modelo": llm.name})
            except Exception as exc:
                warnings.append(f"LLM no disponible ({type(exc).__name__}); se respondió en modo local")
        ans, tema = self._local(frame.text)
        warnings.append("Modo local (sin LLM): solo preguntas de la clave del taller") if not warnings else None
        return AgentResult(ok=True, agent_id=self.card.id, message=ans, warnings=warnings,
                           data={"modo": "local", "tema": tema})

    # ------------------------------------------------------------------
    def _local(self, text: str) -> tuple[str, str]:
        kb = self.kb
        t = norm(text)
        gens = [g.upper() for g in re.findall(r"\b([3-6]g)\b", t)]
        caso = re.search(r"\bcasos?\s*(\d)\b", t)
        item = re.search(r"\b(?:item|items|mecanismo|numero)\s*(\d{1,2})\b", t)
        preg = re.search(r"\bpregunta\s*(\d)\b", t)

        # regla del prompt: número suelto sin parte -> preguntar
        bare = re.search(r"\b(?:el|la)\s+(?:numero\s+)?(\d{1,2})\b", t)
        if bare and not (caso or item or preg) and not re.search(r"\d+\s*(?:ghz|km|mhz|db|ms)", t):
            return (f"¿Te refieres al **ítem/mecanismo {bare.group(1)} de la Parte I** o al **Caso "
                    f"{bare.group(1)} de la Parte II**? (el prompt original pide aclararlo antes de responder).",
                    "aclaración")

        if caso and int(caso.group(1)) in kb["parte2"]:
            n = int(caso.group(1))
            neg = re.search(r"\bpor que\b.*\bno\b", t) or re.search(r"\bno (?:puede|es|seria|sera)\b", t)
            if neg and gens:
                g = next((g for g in gens if g != kb["parte2"][n]["gen"]), gens[0])
                return _fmt_case(kb, n, only=g), f"caso {n} descarte {g}"
            return _fmt_case(kb, n), f"caso {n}"

        if item and int(item.group(1)) in kb["parte1"]:
            n = int(item.group(1)); r = kb["parte1"][n]
            neg = re.search(r"\bpor que\b.*\bno\b", t) and gens
            extra = ""
            if neg:
                extra = (f"\n\n*No es {gens[0]}* porque lo definitorio de este mecanismo pertenece a "
                         f"{r['gen']}; ojo con los matices entre generaciones (evita decir «exclusivo»: "
                         f"MIMO 2x2 ya existe en HSPA+ y el núcleo IP evoluciona en 5G).")
            return (f"**Ítem {n} (Parte I): {r['mecanismo']} → {r['gen']}**\n\n{r['razon']}{extra}",
                    f"item {n}")

        if preg and int(preg.group(1)) in kb["parte3"]:
            n = int(preg.group(1))
            return f"**Pregunta {n} (Parte III).** {kb['parte3'][n]}", f"pregunta {n}"

        # dB entre dos frecuencias (FSPL ∝ f²)
        m = re.search(r"(\d+(?:\.\d+)?)\s*ghz.*?(\d+(?:\.\d+)?)\s*ghz", t)
        if m and ("db" in t or "atenua" in t or "perdida" in t):
            f1, f2 = float(m.group(1)), float(m.group(2))
            return (f"FSPL crece con f²: ΔFSPL = 20·log10({f2:g}/{f1:g}) = **{20 * math.log10(f2 / f1):.1f} dB** "
                    f"de pérdida adicional solo por frecuencia (sin contar absorción molecular).", "fspl")

        faq = self._faq(t)
        if faq:
            return faq

        if len(set(gens)) >= 2:
            cols = sorted(set(gens))
            rows = [f"| {k} | " + " | ".join(v.get(c, c + "") if c in v else "—" for c in cols) + " |"
                    for k, v in kb["comparativa"].items()]
            hdr = "| | " + " | ".join(cols) + " |\n|---|" + "---|" * len(cols) + "\n"
            return "**Comparativa rápida** (de la clave del taller)\n\n" + hdr + "\n".join(rows), "comparativa"

        return ("En **modo local** (sin LLM) respondo las preguntas del taller: *ítem N* (Parte I), "
                "*Caso N* o «¿por qué el Caso 1 no puede ser 4G?» (Parte II), *Pregunta 1/2* (Parte III), "
                "comparativas entre generaciones y errores típicos. Para variaciones del enunciado "
                "(otra frecuencia, otra tasa...) configura `ANTHROPIC_API_KEY`.", "ayuda")

    def _faq(self, t: str) -> Optional[tuple[str, str]]:
        e = self.kb["errores"]
        pick = lambda s: next((x for x in e if s in norm(x)), None)  # noqa: E731
        rules = [
            (r"\bofdm\b.*\b3g\b|\b3g\b.*\bofdm\b", "3g no usa ofdm"),
            (r"soft handover|handover", "soft handover"),
            (r"control de potencia|1500", "control de potencia rapido"),
            (r"massive mimo|beamforming masivo|mimo 2x2", "beamforming masivo"),
            (r"\bris\b|repetidor|superficie", "ris no es un repetidor"),
            (r"urllc|1 ms|extremo a extremo", "el 1 ms de urllc"),
            (r"6g.*(existe|estandar|comercial)|(existe|estandar|comercial).*6g", "6g no existe"),
        ]
        for pat, key in rules:
            if re.search(pat, t):
                s = pick(key)
                if s:
                    return f"**Punto clave del taller:** {s}", "faq"
        if re.search(r"atenua|fspl|propagacion|sub-?thz|terahertz|sincroniza|ruido de fase|ia nativa", t):
            return (f"**Pregunta 2 (retos 5G → 6G).** {self.kb['parte3'][2]}", "pregunta 2")
        if re.search(r"3g.*4g.*5g|control de potencia|recurso critico", t):
            return (f"**Pregunta 1.** {self.kb['parte3'][1]}", "pregunta 1")
        return None
