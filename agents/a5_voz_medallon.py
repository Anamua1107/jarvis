"""A5 · Voz -> texto -> insights con arquitectura Medallón (Bronze/Silver/Gold).

Portado del laboratorio «De Cero a IA con Snowflake y SQL». Las mismas tres
capas, ahora en SQLite (sin cuenta de pago ni funciones de IA restringidas):

* **Bronze**: transcripción cruda en JSON (``audio_duration`` y ``segments``
  con ``speaker_label``, ``start``, ``end``, ``text``). Equivale a
  ``AI_TRANSCRIBE``; se obtiene con Whisper local si está instalado o, como en
  la práctica original, con una transcripción manual (``payload['transcript']``
  o un ``<audio>.json`` junto al archivo).
* **Silver**: ``json_each`` (equivalente de ``LATERAL FLATTEN``): una fila por
  intervención, con hablante, segundo de inicio/fin y texto.
* **Gold**: resumen, sentimiento y categoría. Con LLM si hay clave; si no, con
  las reglas de palabras clave de la práctica (aproximación, documentada en
  ``nota_metodo``).

Mejora respecto a Snowflake: el INSERT es idempotente (índice único), por lo
que ejecutarlo dos veces ya no duplica la fila de Bronze.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

from core.base import AgentCard, AgentError, AgentResult, BaseAgent, Frame
from core.router import norm

# ----------------------------------------------------------------------
SENT_NEG = r"urgente|nadie|sin internet|molest|queja|reclamo|problema|pesimo|inconform|no funciona"
SENT_POS = r"gracias|excelente|perfecto|feliz|satisfech"
CATEGORIAS = [
    ("Queja de Cliente", r"queja|molest|nadie me contesta|reclamo|inconform|urgente"),
    ("Soporte Técnico", r"internet|falla|soporte|no funciona|tecnic|error"),
    ("Ventas", r"precio|compra|cotiza|venta"),
    ("Reunión Interna", r"reuni|equipo|agenda"),
]
SENTIMIENTOS = ["NEGATIVO", "POSITIVO", "NEUTRAL"]

DDL = """
CREATE TABLE IF NOT EXISTS bronze_transcripciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre_archivo TEXT NOT NULL, tipo_fuente TEXT, fecha_carga TEXT,
    metodo_transcripcion TEXT, respuesta_ia_json TEXT NOT NULL, huella TEXT NOT NULL,
    UNIQUE(nombre_archivo, huella)
);
CREATE TABLE IF NOT EXISTS gold_insights_multimedia (
    nombre_archivo TEXT PRIMARY KEY, duracion_segundos REAL, transcripcion_total TEXT,
    resumen_ejecutivo TEXT, sentimiento TEXT, categoria_principal TEXT, nota_metodo TEXT,
    actualizado TEXT
);
"""


def _connect(path: str) -> sqlite3.Connection:
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript(DDL)
    return con


# ----------------------------------------------------------------------
# Transcripción (equivalente a AI_TRANSCRIBE)
# ----------------------------------------------------------------------
class TranscriptionUnavailable(Exception):
    pass


def whisper_transcribe(path: str, model_size: Optional[str] = None) -> dict[str, Any]:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise TranscriptionUnavailable("faster-whisper no está instalado") from exc
    size = model_size or os.getenv("JARVIS_WHISPER_MODEL", "base")
    model = WhisperModel(size, device="cpu", compute_type="int8")
    segs, info = model.transcribe(path, language="es", vad_filter=True)
    segments = [{"speaker_label": "SPEAKER_00", "start": round(s.start, 2),
                 "end": round(s.end, 2), "text": s.text.strip()} for s in segs]
    if not segments:
        raise TranscriptionUnavailable("Whisper no detectó voz en el audio")
    return {"audio_duration": round(float(info.duration), 2), "segments": segments}


def normalize_transcript(t: Any, duration: Optional[float]) -> dict[str, Any]:
    """Acepta str, dict en formato AI_TRANSCRIBE o JSON serializado."""
    if isinstance(t, str):
        s = t.strip()
        if s.startswith("{"):
            try:
                t = json.loads(s)
            except json.JSONDecodeError as exc:
                raise AgentError(f"transcripción JSON inválida: {exc}")
        else:
            if not s:
                raise AgentError("la transcripción está vacía")
            t = {"audio_duration": duration or 0,
                 "segments": [{"speaker_label": "SPEAKER_00", "start": 0.0,
                               "end": float(duration or 0), "text": s}]}
    if not isinstance(t, dict) or not isinstance(t.get("segments"), list) or not t["segments"]:
        raise AgentError("la transcripción debe tener 'segments' (lista no vacía)")
    for i, sg in enumerate(t["segments"]):
        for k in ("start", "end", "text"):
            if k not in sg:
                raise AgentError(f"segmento {i} sin campo '{k}'")
        sg.setdefault("speaker_label", "SPEAKER_00")
    t.setdefault("audio_duration", max(float(s["end"]) for s in t["segments"]))
    return t


# ----------------------------------------------------------------------
# Capa Gold: reglas (respaldo) y LLM
# ----------------------------------------------------------------------
def rules_gold(texto: str) -> dict[str, str]:
    t = norm(texto)
    if re.search(SENT_NEG, t):
        sent = "NEGATIVO"
    elif re.search(SENT_POS, t):
        sent = "POSITIVO"
    else:
        sent = "NEUTRAL"
    cat = next((n for n, pat in CATEGORIAS if re.search(pat, t)), "Sin clasificar")
    frases = re.split(r"(?<=[.!?])\s+", re.sub(r"SPEAKER_\d+:\s*", "", texto).strip())
    resumen = " ".join(frases[:2])[:280]
    return {"sentimiento": sent, "categoria": cat, "resumen": resumen}


def llm_gold(llm, texto: str) -> Optional[dict[str, str]]:
    system = ("Eres un analista de atención al cliente. Responde SOLO con un JSON válido: "
              '{"resumen": "<máx. 2 frases en español>", "sentimiento": "NEGATIVO|POSITIVO|NEUTRAL", '
              '"categoria": "Queja de Cliente|Soporte Técnico|Ventas|Reunión Interna|Sin clasificar"}')
    try:
        raw = llm.complete(system, f"Transcripción:\n{texto}", max_tokens=300)
        m = re.search(r"\{.*\}", raw, re.S)
        d = json.loads(m.group(0)) if m else {}
        if d.get("sentimiento") in SENTIMIENTOS and d.get("resumen") and d.get("categoria"):
            return {k: str(d[k]) for k in ("resumen", "sentimiento", "categoria")}
    except Exception:
        return None
    return None


# ----------------------------------------------------------------------
class VozMedallonAgent(BaseAgent):
    card = AgentCard(
        id="A5", name="Voz a insights (Medallón Bronze/Silver/Gold)", version="1.0.0",
        authors=["Ana María Ávila"], integration_date="2026-12-14",
        role="Transcribe una nota de voz y la convierte en resumen, sentimiento y categoría de negocio.",
        domain="audio -> texto -> tabla (SQLite)",
        stages=["Preprocesamiento: decodificación, mono, normalización, SNR estimada y fracción de silencio",
                "Transformación: Bronze (JSON crudo) -> Silver (json_each, una fila por intervención)",
                "Análisis: Gold con LLM o reglas de palabras clave (sentimiento, categoría, resumen)",
                "Salida: fila Gold + trazabilidad de método (nota_metodo)"],
        contract_in="Frame audio {path} (+ opcional payload.transcript: str o JSON AI_TRANSCRIBE, o <audio>.json), "
                    "o texto «transcripción: ...»",
        contract_out="data: {bronze_id, silver:[...], gold:{...}, metodo_transcripcion, metodo_gold, calidad_audio}",
        env_vars=["ANTHROPIC_API_KEY (opcional)", "JARVIS_WHISPER_MODEL (opcional, por defecto base)",
                  "JARVIS_DB (opcional, ruta de SQLite)"],
        dependencies=["sqlite3 (JSON1)", "soundfile/ffmpeg", "faster-whisper (opcional)"],
        failure_modes=["audio ilegible + sin transcripción manual -> AgentError con instrucción",
                       "Whisper no disponible -> respaldo a transcripción manual/JSON lateral",
                       "SNR < 10 dB -> advertencia; INSERT repetido -> no duplica (índice único)",
                       "sin LLM -> reglas de palabras clave (menos robustas: sin contexto ni sarcasmo)"],
        source_activity="Laboratorio «De Cero a IA con Snowflake y SQL»",
        keywords=["nota de voz", "audio", "transcrib", "voz", "queja", "sentimiento", "medallon",
                  "bronze", "silver", "gold", "snowflake", "cliente molesto", "whatsapp", "grabacion",
                  "transcripcion"],
    )

    # ------------------------------------------------------------------
    @staticmethod
    def _text_transcript(text: str) -> Optional[str]:
        m = re.search(r"(?:transcripci[oó]n|mensaje|texto)\s*:\s*(.+)", text, re.I | re.S)
        return m.group(1).strip() if m else None

    def validate(self, frame: Frame) -> None:
        if frame.kind == "audio" and not frame.payload.get("path"):
            raise AgentError("falta la ruta del audio")
        if frame.kind == "text" and not self._text_transcript(frame.text):
            raise AgentError("adjunta una nota de voz o escribe «transcripción: <texto>»")

    def process(self, frame: Frame, context: dict[str, Any]) -> AgentResult:
        warnings: list[str] = []
        db_path = frame.meta.get("db_path") or os.getenv("JARVIS_DB", "outputs/medallon.db")
        p = frame.payload

        # ---------- 1) Transcripción (Bronze) ----------------------------
        if frame.kind == "audio":
            nombre = Path(p["path"]).name
            dur_audio = (len(p["_audio"]) / p["_audio_fs"]) if "_audio" in p else None
            transcript, metodo = None, None
            if "_audio_error" not in p:
                try:
                    transcript, metodo = whisper_transcribe(p["path"]), "whisper (faster-whisper)"
                except TranscriptionUnavailable as exc:
                    warnings.append(f"transcripción automática no disponible ({exc}); se busca una manual")
                except Exception as exc:
                    warnings.append(f"Whisper falló ({type(exc).__name__}: {exc}); se busca una manual")
            if transcript is None:
                manual = p.get("transcript")
                side = Path(p["path"]).with_suffix(".json")
                if manual is None and side.exists():
                    manual = side.read_text(encoding="utf-8")
                if manual is None:
                    raise AgentError(
                        "no hay transcripción: instala faster-whisper (pip install faster-whisper) "
                        f"o entrega la transcripción manual (payload.transcript o {side.name}) "
                        "con el formato {audio_duration, segments:[{speaker_label,start,end,text}]}")
                transcript, metodo = normalize_transcript(manual, dur_audio), "manual (JSON AI_TRANSCRIBE)"
            tipo = "AUDIO"
        else:
            nombre = "mensaje_texto"
            transcript = normalize_transcript(self._text_transcript(frame.text), None)
            metodo, tipo = "texto directo", "TEXTO"

        raw = json.dumps(transcript, ensure_ascii=False, sort_keys=True)
        huella = hashlib.sha1(raw.encode()).hexdigest()[:16]
        con = _connect(db_path)
        try:
            cur = con.execute(
                "INSERT OR IGNORE INTO bronze_transcripciones (nombre_archivo,tipo_fuente,fecha_carga,"
                "metodo_transcripcion,respuesta_ia_json,huella) VALUES (?,?,?,?,?,?)",
                (nombre, tipo, time.strftime("%Y-%m-%d %H:%M:%S"), metodo, raw, huella))
            if cur.rowcount == 0:
                warnings.append("la transcripción ya estaba en Bronze (INSERT idempotente: sin duplicar)")
            con.commit()
            bronze_id = con.execute(
                "SELECT id FROM bronze_transcripciones WHERE nombre_archivo=? AND huella=?",
                (nombre, huella)).fetchone()[0]

            # ---------- 2) Silver: json_each == LATERAL FLATTEN ----------
            con.execute("DROP TABLE IF EXISTS silver_conversaciones_limpias")
            con.execute(
                "CREATE TABLE silver_conversaciones_limpias AS "
                "SELECT b.nombre_archivo AS nombre_archivo, "
                "json_extract(seg.value,'$.speaker_label') AS hablante, "
                "ROUND(json_extract(seg.value,'$.start'),1) AS segundo_inicio, "
                "ROUND(json_extract(seg.value,'$.end'),1) AS segundo_fin, "
                "TRIM(json_extract(seg.value,'$.text')) AS texto_intervencion "
                "FROM bronze_transcripciones b, json_each(b.respuesta_ia_json,'$.segments') seg "
                "WHERE TRIM(json_extract(seg.value,'$.text')) != ''")
            silver = con.execute(
                "SELECT hablante,segundo_inicio,segundo_fin,texto_intervencion "
                "FROM silver_conversaciones_limpias WHERE nombre_archivo=? "
                "ORDER BY segundo_inicio", (nombre,)).fetchall()
            if not silver:
                raise AgentError("la transcripción no contiene texto utilizable")

            # ---------- 3) Gold -------------------------------------------
            texto_total = " | ".join(f"{h}: {t}" for h, _, _, t in silver)
            duracion = max(s[2] for s in silver)
            llm = context.get("llm")
            gold = llm_gold(llm, texto_total) if llm else None
            if gold:
                metodo_gold = f"LLM ({llm.name})"
                nota = f"Resumen, sentimiento y categoría: {llm.name}"
            else:
                gold = rules_gold(texto_total)
                metodo_gold = "reglas (palabras clave)"
                nota = ("Resumen extractivo; sentimiento y categoría: reglas de palabras clave "
                        "(sin LLM configurado). Aproximación: no interpreta contexto ni sarcasmo.")
                if llm:
                    warnings.append("el LLM no devolvió un JSON válido; se usaron las reglas de respaldo")
            con.execute(
                "INSERT OR REPLACE INTO gold_insights_multimedia VALUES (?,?,?,?,?,?,?,?)",
                (nombre, duracion, texto_total, gold["resumen"], gold["sentimiento"],
                 gold["categoria"], nota, time.strftime("%Y-%m-%d %H:%M:%S")))
            con.commit()
        finally:
            con.close()

        q = frame.quality or {}
        calidad = {k: q[k] for k in ("duracion_s", "snr_db_est", "silencio_frac", "estado") if k in q}
        icon = {"NEGATIVO": "🔴", "POSITIVO": "🟢", "NEUTRAL": "⚪"}[gold["sentimiento"]]
        msg = (f"**Voz → Medallón** · `{nombre}` · transcripción: {metodo}\n\n"
               f"- **Bronze**: JSON crudo guardado (id {bronze_id}).\n"
               f"- **Silver**: {len(silver)} intervención(es) → "
               + "; ".join(f"[{h} {a}–{b}s] {t}" for h, a, b, t in silver[:3]) + "\n"
               f"- **Gold** ({metodo_gold}): sentimiento {icon} **{gold['sentimiento']}**, "
               f"categoría **{gold['categoria']}**, duración {(str(round(duracion, 1)) + ' s') if duracion else 'n/d'}.\n"
               f"- Resumen: {gold['resumen']}")
        if "snr_db_est" in calidad:
            msg += (f"\n- Calidad de señal: SNR ≈ {calidad.get('snr_db_est', '—')} dB, "
                    f"silencio {calidad.get('silencio_frac', '—')}, estado {calidad.get('estado')}.")
        return AgentResult(ok=True, agent_id=self.card.id, message=msg, warnings=warnings,
                           data={"bronze_id": bronze_id, "silver": [dict(zip(
                               ("hablante", "inicio", "fin", "texto"), r)) for r in silver],
                               "gold": {**gold, "duracion_s": duracion, "nota_metodo": nota},
                               "metodo_transcripcion": metodo, "metodo_gold": metodo_gold,
                               "calidad_audio": calidad, "db": db_path})
