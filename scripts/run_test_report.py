"""Genera docs/INFORME_PRUEBAS.md con métricas MEDIDAS al ejecutar (entregable 5).

    python scripts/run_test_report.py [--reps 10]

Nada del informe se escribe a mano salvo las lecciones aprendidas (sección fija):
los números salen de ejecutar los casos de la demo, los experimentos por agente
y la suite de pytest en esta misma máquina.
"""
from __future__ import annotations

import argparse
import os
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JARVIS_DISABLE_LLM"] = "1"
os.environ.setdefault("JARVIS_OUT", str(ROOT / "outputs"))

from agents.a1_rf_pipeline import RFPipelineAgent, make_demo_dataset  # noqa: E402
from agents.a2_radioenlace import fspl_db  # noqa: E402
from agents.a3_espectral import analyze, simulate  # noqa: E402
from agents.a4_actividad import ActividadAgent, inject_spikes, simulate_magnitude  # noqa: E402
from core.base import Frame  # noqa: E402
from core.demo_cases import CASES  # noqa: E402
from core.orchestrator import Orchestrator  # noqa: E402
from ingestion.conditioning import build_frame  # noqa: E402
from observability.logger import ExecutionLog  # noqa: E402

# frases etiquetadas para medir el router (agente esperado; "" = ninguno)
ROUTER_SET = [
    ("¿Es viable un enlace de 130 km a 5 GHz?", "A2"), ("calcula el FSPL para 50 km y 2.4 GHz", "A2"),
    ("distancia máxima de un radioenlace a 24 GHz", "A2"), ("¿necesito repetidor entre Bogotá e Ibagué?", "A2"),
    ("analiza la señal sísmica con FFT y Welch", "A3"), ("quiero la PSD de Welch y el filtro FIR a 60 Hz", "A3"),
    ("compara las ventanas Hamming y Blackman-Harris", "A3"), ("¿cuánto mejora el SNR tras filtrar la telemetría?", "A3"),
    ("simula una persona corriendo", "A4"), ("detecta si el teléfono en el bolsillo está caminando", "A4"),
    ("clasifica la actividad con el acelerómetro", "A4"), ("simula una secuencia de pasos y quieto", "A4"),
    ("genera capturas de ejemplo", "A1"), ("clasifica el lote de capturas RF", "A1"),
    ("procesa la carpeta de archivos de captura del sensor de radiofrecuencia", "A1"), ("extrae features de las capturas", "A1"),
    ("transcripción: llevo tres días sin internet", "A5"), ("analiza el sentimiento de esta nota de voz", "A5"),
    ("convierte el audio de WhatsApp a texto", "A5"), ("quiero la capa gold del medallón", "A5"),
    ("¿Por qué el Caso 1 no puede ser 4G?", "A6"), ("diferencia entre WCDMA y OFDMA", "A6"),
    ("¿la RIS es un repetidor?", "A6"), ("explica el ítem 7 del taller", "A6"),
    ("¿cuántos dB hay entre 28 y 140 GHz?", "A6"), ("¿qué es el beamforming masivo en 5G?", "A6"),
    ("hola, ¿cómo estás?", ""), ("¿qué hora es?", ""), ("cuéntame un chiste", ""), ("gracias", ""),
]


def pct(a, q):
    return float(np.percentile(a, q))


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main(reps: int) -> None:
    t_start = time.perf_counter()
    sec: list[str] = []

    # 1) pytest ---------------------------------------------------------------
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
                       capture_output=True, text=True, cwd=ROOT)
    resumen = (p.stdout.strip().splitlines() or ["(sin salida)"])[-1]
    m = re.search(r"(\d+) passed", resumen)
    n_pass = int(m.group(1)) if m else 0
    sec.append(f"## 1. Suite automática (pytest)\n\n`{resumen}`\n\n"
               "Cubre contratos por agente, ingesta, router, aislamiento de fallos, observabilidad y los "
               f"{len(CASES)} casos de extremo a extremo de la demo.")

    # 2) casos de la demo, repetidos ---------------------------------------------
    orch = Orchestrator(log=ExecutionLog(":memory:"))
    rows, lat_all = [], []
    for c in CASES:
        lats, st, ag = [], None, None
        for i in range(reps):
            r = orch.handle(c.build(), f"rep-{c.id}-{i}")
            lats.append(r.latency_ms); st, ag = r.status, ",".join(r.agents) or "—"
        ok = (st == c.estado_esperado) and ((not c.agente and ag == "—") or c.agente in ag)
        lat_all += lats
        rows.append([c.id, c.titulo, c.tipo, ag, st, "✅" if ok else "❌", f"{pct(lats, 50):.0f}", f"{pct(lats, 95):.0f}"])
    n_ok = sum(r[5] == "✅" for r in rows)
    sec.append(f"## 2. Casos de la demo ({len(CASES)} casos × {reps} repeticiones)\n\n"
               + md_table(["ID", "Caso", "Tipo", "Agente(s)", "Estado", "OK", "p50 ms", "p95 ms"], rows)
               + f"\n\n**Resultado:** {n_ok}/{len(CASES)} casos con el comportamiento esperado. "
               "Las latencias de N2, N3, E2 y E4 incluyen la generación de la figura (matplotlib), y A1 el entrenamiento "
               "del clasificador en la primera llamada. Medidas en CPU, sin LLM ni Whisper.")

    # 3) router ---------------------------------------------------------------------
    o2 = Orchestrator(log=ExecutionLog(":memory:"))
    fails, hits = [], 0
    for text, esp in ROUTER_SET:
        r = o2.handle(Frame(text=text), "router-" + text[:10])
        got = r.agents[0] if r.agents else ""
        if got == esp:
            hits += 1
        else:
            fails.append((text, esp or "(ninguno)", ",".join(r.agents) or "(ninguno)", r.route_reason))
    sec.append(f"## 3. Enrutamiento por intención\n\n{hits}/{len(ROUTER_SET)} frases enrutadas al agente correcto "
               f"({100 * hits / len(ROUTER_SET):.0f} %), incluyendo 4 frases fuera de dominio que deben quedar sin agente.\n\n"
               + ("Fallos:\n\n" + md_table(["Frase", "Esperado", "Obtenido", "Motivo"], fails) if fails else
                  "Sin fallos en este conjunto. **Advertencia:** en la primera ejecución fallaron 2 frases («¿la RIS es un "
                  "repetidor?» iba a radioenlace por la palabra «repetidor»; «dB entre 28 y 140 GHz» no tenía ruta) y se "
                  "añadieron patrones al router **mirando esas mismas frases**, así que este 100 % está ajustado al conjunto: "
                  "con usuarios reales la tasa será menor. Con LLM configurado se podría usar como desempate (mejora pendiente)."))

    # 4) experimentos por agente ------------------------------------------------------
    exp = []
    # A2
    tabla = [(130, 5, 148.66), (130, 24, 162.28), (130, 2.4, 142.28), (130, 1, 134.68), (13, 5, 128.66)]
    err = max(abs(fspl_db(d, f) - v) for d, f, v in tabla)
    exp.append(f"**A2 · FSPL.** Los 5 casos de la Tabla 1 del informe de radioenlace se reproducen con error máximo {err:.3f} dB.")
    # A3
    x, ref = simulate()
    r3 = analyze(x, 500, x_ref=ref)
    exp.append("**A3 · Espectral** (señal sintética del laboratorio, semilla 10 de NumPy; MATLAB usaba su propio `rng(10)`, "
               "por eso el ruido —y el SNR— difieren levemente):\n\n" + md_table(
        ["Métrica", "Informe (MATLAB)", "Esta implementación (Python)"],
        [["Lóbulo sec. rectangular", "−13.3 dB", f"{r3['lobulos_db']['Rectangular']:.1f} dB"],
         ["Lóbulo sec. Hamming", "−42.7 dB", f"{r3['lobulos_db']['Hamming']:.1f} dB"],
         ["Lóbulo sec. Blackman-Harris", "−92.0 dB", f"{r3['lobulos_db']['Blackman-Harris']:.1f} dB"],
         ["Frecuencia central (PSD)", "4.03 Hz", f"{r3['f_central_hz']:.2f} Hz"],
         ["Atenuación a 60 Hz", "68.7 dB", f"{-r3['atenuacion_60hz_db']:.1f} dB"],
         ["Ganancia SNR (PSD)", "33.1 dB", f"{r3['ganancia_snr_db']:.1f} dB"],
         ["Ganancia SNR (vs. referencia limpia)", "19.0 dB", f"{r3['ganancia_snr_ref_db']:.1f} dB"]]))
    # A4
    a4 = ActividadAgent()
    filas = []
    for act in ("quieto", "caminando", "corriendo"):
        tot = ok_c = ok_n = ok_h = 0
        for s in range(20):
            clean = simulate_magnitude([(act, 20)], seed=s)
            sp = inject_spikes(clean, seed=s)
            rc, _, _ = a4._run_windows(clean, 50, True)
            rn, _, _ = a4._run_windows(sp, 50, False)
            rh, _, _ = a4._run_windows(sp, 50, True)
            tot += len(rc); ok_c += sum(r["estado"] == act for r in rc)
            ok_n += sum(r["estado"] == act for r in rn); ok_h += sum(r["estado"] == act for r in rh)
        filas.append([act, tot, f"{100 * ok_c / tot:.0f} %", f"{100 * ok_n / tot:.0f} %", f"{100 * ok_h / tot:.0f} %"])
    exp.append("**A4 · Actividad** (20 semillas × 10 ventanas de 2 s por clase; señal sintética calibrada con la tabla del informe, "
               "**no** datos reales de un teléfono):\n\n" + md_table(
        ["Clase real", "Ventanas", "Acierto limpio", "Con 4 golpes, SIN filtro (app original)", "Con 4 golpes, CON Hampel (JARVIS)"], filas))
    # A1
    accs = []
    for s in range(30):
        d = ROOT / "outputs" / "rf_tmp"
        make_demo_dataset(str(d), seed=100 + s)
        accs.append(RFPipelineAgent().run(build_frame(files=[str(d)])).data["acierto"])
    exp.append(f"**A1 · Capturas RF.** Acierto medio {100 * np.mean(accs):.0f} % (mín. {100 * min(accs):.0f} %) en 30 lotes sintéticos, "
               "con 2 archivos defectuosos por lote siempre omitidos y registrados. **Cuidado:** las clases sintéticas "
               "(ruido / portadora / pulsos) están muy separadas; este número solo demuestra que la cadena funciona, "
               "no el rendimiento sobre capturas reales.")
    sec.append("## 4. Experimentos por agente\n\n" + "\n\n".join(exp))

    # 5) latencia y observabilidad --------------------------------------------------------
    met = orch.log.metrics()
    sec.append("## 5. Métricas de la bitácora (SQLite) tras los casos anteriores\n\n" + md_table(
        ["Agente", "Ejecuciones", "Exitosas", "Éxito %", "p50 ms", "p95 ms", "máx ms"],
        [[m["agente"], m["ejecuciones"], m["exitosas"], m["tasa_exito_%"], m["lat_p50_ms"], m["lat_p95_ms"], m["lat_max_ms"]] for m in met])
        + "\n\nLas filas con éxito < 100 % son **intencionales**: provienen de los casos de error (E1, E5, E7, E3, E8) "
          "que deben fallar de forma controlada.")

    # 6) lecciones -------------------------------------------------------------------------
    sec.append(LECCIONES)

    head = (f"# Informe de pruebas, métricas y lecciones aprendidas\n\n"
            f"*Generado automáticamente por `scripts/run_test_report.py` el {time.strftime('%Y-%m-%d %H:%M')} · "
            f"Python {platform.python_version()} · {platform.system()} · modo sin LLM · pytest: {n_pass} pruebas OK · "
            f"duración del informe {time.perf_counter() - t_start:.0f} s.*\n")
    out = ROOT / "docs" / "INFORME_PRUEBAS.md"
    out.write_text(head + "\n" + "\n\n".join(sec) + "\n", encoding="utf-8")
    print("escrito", out, f"| casos OK {n_ok}/{len(CASES)} | router {hits}/{len(ROUTER_SET)} | pytest: {resumen}")


LECCIONES = """## 6. Problemas encontrados durante la centralización y lecciones aprendidas

Cada punto salió de ejecutar los agentes juntos; los marcados con 🐞 fueron fallos reales de esta integración que las pruebas atraparon.

| # | Problema | Causa | Solución / lección |
|---|---|---|---|
| 1 | El script espectral original está en **MATLAB**, no en Python | Cada actividad usó una herramienta distinta (MATLAB, JavaScript, SQL de Snowflake, un Gem de Gemini) | Se portó cada una a un módulo Python con la misma interfaz. Las cifras de lóbulos, frecuencia central y atenuación se reprodujeron; el SNR difiere en ±0.1–0.2 dB porque la semilla del ruido no es la de MATLAB |
| 2 | 🐞 `app.html`: la primera ventana de «quieto» salía como «caminando» | El filtro pasa-altos arranca en 0 y el escalón de la gravedad (9.8 m/s²) crea un transitorio | El filtro se inicializa en régimen con la primera muestra (prueba `test_a4_sin_transitorio_inicial`) |
| 3 | 🐞 Los golpes al teléfono falsean la actividad | El pico-a-pico y el RMS no son robustos a impulsos; la app original no los filtra | Filtro de Hampel con piso de ruido estimado por la primera diferencia y desviación local. Primera versión: marcaba picos legítimos de la carrera (falsos positivos); se ajustó hasta 0 falsos positivos en las 60 señales limpias probadas |
| 4 | 🐞 «enlace de **-5** km» se calculaba como 5 km | La expresión regular que extrae la distancia ignoraba el signo menos | El caso de error E1 lo detectó; la regex acepta signo y el agente rechaza distancias ≤ 0 |
| 5 | 🐞 «genera capturas de ejemplo» se enviaba al agente de actividad | La «continuidad de sesión» del router pisaba coincidencias débiles | Prioridad: coincidencia débil > continuidad, y la continuidad solo aplica a mensajes cortos que parecen seguimiento («y por qué…») |
| 6 | 🐞 CSV de capturas no se leían | `read_csv(sep=None)` confunde decimales y signos con delimitadores | Separador explícito `[,;\\s]+` |
| 7 | Snowflake duplicó la fila de Bronze al ejecutar el INSERT dos veces | No había restricción de unicidad | En SQLite el INSERT es idempotente (`UNIQUE(nombre_archivo, huella)`) |
| 8 | El Gem de Gemini no se puede llamar desde código | Los Gems solo viven dentro de la interfaz de Gemini | Se conserva su System Prompt íntegro y se ejecuta con un LLM por API o, sin red, con la clave del taller leída del mismo archivo |
| 9 | Funciones de IA de Snowflake no disponibles en la cuenta de prueba | Restricción de la cuenta | A5 usa Whisper local + LLM, con reglas de palabras clave como respaldo (documentado en `nota_metodo`) |

### Lo que NO se pudo verificar (honestidad técnica)

- **Whisper (transcripción automática de A5)** y la **llamada real al LLM** (A5/A6) no se ejecutaron en el entorno de desarrollo (sin red ni modelos). Están implementados con respaldo local y probados con un LLM simulado; hay que probarlos en Colab antes de la sustentación.
- **Todos los datos de A1 y A4 son sintéticos.** Ningún porcentaje de acierto de este informe es evidencia sobre capturas reales ni sobre un teléfono real.
- El audio de ejemplo (`queja_cliente.wav`) es sintético, sin habla; la transcripción viene del JSON de la práctica de Snowflake.
- El reparto de roles por integrante en el catálogo es provisional y debe confirmarlo el equipo.

### Plan de mejora para la siguiente versión

1. Probar Whisper y el LLM en Colab con la nota de voz real y medir la tasa de error de palabras (WER).
2. Reentrenar A1 con capturas RF reales etiquetadas y A4 con datos reales del acelerómetro (con validación cruzada por persona).
3. Enrutador híbrido: reglas + desempate con LLM cuando la puntuación es baja.
4. Timeout y reintentos por agente en el orquestador; cola asíncrona para audios largos.
5. Sustituir las reglas de sentimiento por el modelo cuando haya clave (las reglas no entienden negaciones: «no hay problema» → NEGATIVO).
6. Exponer cada agente como servicio (FastAPI) para integrarlos desde fuera de Python (la app web original en JavaScript).
"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=10)
    main(ap.parse_args().reps)
