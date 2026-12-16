"""Cliente LLM opcional.

JARVIS funciona **sin** LLM (los agentes A5 y A6 tienen respaldo local). Si hay
una clave en el entorno, se usa para: resumen/sentimiento/categoría (A5),
respuestas abiertas del taller (A6) y desempate de rutas.

Variables de entorno (ver ``config/.env.example``):
    ANTHROPIC_API_KEY   clave de la API (en Colab: guardarla en *Secrets*)
    JARVIS_LLM_MODEL    modelo a usar (por defecto ``claude-sonnet-5-5``)

Para otro proveedor (Gemini, OpenAI...) basta con una clase con el mismo
método ``complete(system, user, max_tokens)``.
"""
from __future__ import annotations

import os
from typing import Optional, Protocol


class LLM(Protocol):
    name: str

    def complete(self, system: str, user: str, max_tokens: int = 900) -> str: ...


class AnthropicLLM:
    def __init__(self, api_key: str, model: str):
        import anthropic  # import perezoso: la dependencia es opcional
        self._client = anthropic.Anthropic(api_key=api_key)
        self.model = model
        self.name = f"anthropic:{model}"

    def complete(self, system: str, user: str, max_tokens: int = 900) -> str:
        msg = self._client.messages.create(
            model=self.model, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")


_cached: Optional[LLM] = None
_checked = False


def get_llm(force_reload: bool = False) -> Optional[LLM]:
    """Devuelve el cliente configurado o ``None`` (modo respaldo local)."""
    global _cached, _checked
    if _checked and not force_reload:
        return _cached
    _checked = True
    _cached = None
    if os.getenv("JARVIS_DISABLE_LLM") == "1":
        return None
    key = os.getenv("ANTHROPIC_API_KEY")
    if key:
        try:
            _cached = AnthropicLLM(key, os.getenv("JARVIS_LLM_MODEL", "claude-sonnet-5-5"))
        except Exception:  # paquete no instalado, etc.
            _cached = None
    return _cached
