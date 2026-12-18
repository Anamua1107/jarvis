"""Interfaz en vivo de JARVIS (Gradio).

    python app_gradio.py            # http://127.0.0.1:7860
    python app_gradio.py --share    # enlace público temporal (Colab)

Pestañas: chat del orquestador · pruebas de error (casos de la demo) ·
observabilidad (bitácora y métricas) · catálogo de agentes · estado.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)  # rutas relativas (outputs/, data/) estables aunque se lance desde otro sitio

import gradio as gr  # noqa: E402
import pandas as pd  # noqa: E402

from core.demo_cases import CASES  # noqa: E402
from core.llm import get_llm  # noqa: E402
from core.orchestrator import JarvisResponse, Orchestrator  # noqa: E402
from ingestion.conditioning import build_frame  # noqa: E402

ORCH = Orchestrator()


def _artifacts(resp: JarvisResponse):
    """Figuras con leyenda «Agente · nombre»; la galería se oculta si no hay ninguna."""
    figs = [(p, f"{r.agent_id} · {k.replace('_', ' ')}")
            for r in resp.results for k, p in r.artifacts.items() if Path(p).exists()]
    return gr.update(value=figs, visible=bool(figs))


def _info(resp: JarvisResponse) -> str:
    agentes = ", ".join(resp.agents) or "—"
    calidad = resp.quality.get("estado", "—")
    return (f"**Agente(s):** {agentes} · **estado:** {resp.status} · **calidad de entrada:** {calidad} · "
            f"**latencia:** {resp.latency_ms:.0f} ms  \n*Ruta:* {resp.route_reason}")


# ----------------------------------------------------------------------
def chat(text, files, audio, history, session):
    history = history or []
    paths = list(files or []) + ([audio] if audio else [])
    paths = [p if isinstance(p, str) else getattr(p, "name", str(p)) for p in paths]
    try:
        frame = build_frame(text=text or "", files=paths or None, meta={"plots": True})
    except Exception as exc:  # entrada vacía, etc.
        history += [{"role": "assistant", "content": f"⛔ {exc}"}]
        return history, "", None, None, gr.update(value=[], visible=False), "", session
    label = (text or "").strip() or "(archivo adjunto)"
    if paths:
        label += "  \n📎 " + ", ".join(Path(p).name for p in paths)
    resp = ORCH.handle(frame, session)
    history += [{"role": "user", "content": label}, {"role": "assistant", "content": resp.text}]
    return history, "", None, None, _artifacts(resp), _info(resp), session


def new_session():
    return [], ORCH.new_session(), gr.update(value=[], visible=False), ""


def run_case(case_id):
    case = next(c for c in CASES if c.id == case_id.split(" · ")[0])
    resp = ORCH.handle(case.build(), "demo-" + case.id)
    cab = f"### {case.id} · {case.titulo}\n*Se espera:* {case.verifica}  \n\n"
    return cab + resp.text, _artifacts(resp), _info(resp)


def obs_tables():
    rows = ORCH.log.rows(200)
    metr = ORCH.log.metrics()
    df_r = pd.DataFrame(rows, columns=["id", "ts", "sesion", "agente", "tipo_entrada", "estado", "calidad",
                                       "latencia_ms", "ruta_motivo", "error"]) if rows else pd.DataFrame()
    return pd.DataFrame(metr), df_r


def export_log():
    return ORCH.log.export_csv("outputs/bitacora_jarvis.csv")


def catalog():
    rows = [{"ID": c.id, "Agente": c.name, "Versión": c.version, "Autores": ", ".join(c.authors),
             "Rol": c.role, "Entrada/Salida": c.domain, "Estado": c.status, "Origen": c.source_activity}
            for c in ORCH.registry.cards()]
    return pd.DataFrame(rows)


def status_md():
    llm = get_llm()
    s = f"- **LLM:** {llm.name if llm else 'no configurado → los agentes A5/A6 usan el modo local de respaldo'}\n"
    s += f"- **Agentes cargados:** {', '.join(ORCH.registry.ids())}\n"
    for k, v in ORCH.registry.unavailable.items():
        s += f"- ⚠️ **{k} no disponible:** {v}\n"
    try:
        import faster_whisper  # noqa: F401
        s += "- **Whisper (transcripción automática):** disponible\n"
    except ImportError:
        s += "- **Whisper:** no instalado → A5 pide transcripción manual (`pip install faster-whisper`)\n"
    return s


with gr.Blocks(title="JARVIS · PDS") as demo:
    gr.Markdown("# 🛰️ JARVIS — núcleo centralizado de agentes\n"
                "Procesamiento Digital de Señales · 01N25 · Fundación Universitaria San Mateo")
    session = gr.State(ORCH.new_session())

    with gr.Tab("JARVIS (chat)"):
        chatbot = gr.Chatbot(height=420, label="Conversación")
        info = gr.Markdown()
        with gr.Row():
            txt = gr.Textbox(label="Mensaje", placeholder="Ej.: ¿Es viable un enlace de 130 km a 5 GHz?  ·  "
                             "simula una persona corriendo  ·  ¿por qué el Caso 1 no puede ser 4G?",
                             scale=4, lines=2)
            send = gr.Button("Enviar", variant="primary", scale=1)
        with gr.Row():
            files = gr.File(label="Archivos (CSV/XLSX de capturas, audios)", file_count="multiple", type="filepath")
            mic = gr.Audio(label="Nota de voz (micrófono o archivo)", type="filepath", sources=["microphone", "upload"])
        gallery = gr.Gallery(label="Figuras generadas", columns=2, height=380, visible=False)
        reset = gr.Button("Nueva sesión")
        ins = [txt, files, mic, chatbot, session]
        outs = [chatbot, txt, files, mic, gallery, info, session]
        send.click(chat, ins, outs)
        txt.submit(chat, ins, outs)
        reset.click(new_session, None, [chatbot, session, gallery, info])

    with gr.Tab("Pruebas de error"):
        gr.Markdown("Casos preparados para la sustentación: señal degradada, archivo corrupto, entrada rechazada…")
        choices = [f"{c.id} · {c.titulo}" for c in CASES]
        case_dd = gr.Dropdown(choices, value=choices[7], label="Caso")
        run_b = gr.Button("Ejecutar caso", variant="primary")
        case_out = gr.Markdown()
        case_info = gr.Markdown()
        case_gal = gr.Gallery(label="Figuras", columns=2, height=380, visible=False)
        run_b.click(run_case, case_dd, [case_out, case_gal, case_info])

    with gr.Tab("Observabilidad"):
        refresh = gr.Button("Actualizar")
        gr.Markdown("**Métricas por agente** (éxito y latencia)")
        t_metr = gr.Dataframe(interactive=False)
        gr.Markdown("**Bitácora de ejecuciones** (las 200 más recientes)")
        t_rows = gr.Dataframe(interactive=False)
        exp = gr.Button("Exportar bitácora a CSV")
        exp_file = gr.File(label="CSV exportado")
        refresh.click(obs_tables, None, [t_metr, t_rows])
        exp.click(export_log, None, exp_file)
        demo.load(obs_tables, None, [t_metr, t_rows])

    with gr.Tab("Catálogo de agentes"):
        gr.Dataframe(value=catalog, interactive=False, wrap=True)

    with gr.Tab("Estado"):
        gr.Markdown(value=status_md)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--share", action="store_true", help="enlace público temporal (útil en Colab)")
    ap.add_argument("--port", type=int, default=7860)
    a = ap.parse_args()
    demo.launch(share=a.share, server_port=a.port, theme=gr.themes.Soft())

