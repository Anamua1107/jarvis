# JARVIS — núcleo centralizado de agentes

**Procesamiento Digital de Señales · Grupo 01N25 (ID 8339845) · Fundación Universitaria San Mateo**
Actividad Integradora: *Centralización de Agentes en JARVIS* (cierre 23-12-2026, 18:30–20:00).

JARVIS recibe texto, voz, archivos o señales; las **acondiciona** (validación, interpolación de huecos, detección de saturación e impulsos, SNR de audio), decide qué agente las atiende, ejecuta uno o varios agentes y **registra** cada ejecución (latencia, estado, error) en SQLite.

| ID | Agente | Origen (actividad de clase) | Tecnología original → Python |
|---|---|---|---|
| A1 | Pipeline de capturas RF | Cuestionario de sustentación | MATLAB → `a1_rf_pipeline.py` |
| A2 | Radioenlace (FSPL) | MATLAB Básico, Laboratorio 1 | MATLAB → `a2_radioenlace.py` |
| A3 | Auditoría espectral sísmica | Hackathon de Auditoría Espectral (Grupo 10) | MATLAB → `a3_espectral.py` |
| A4 | Detector caminar/correr | «Del Ruido a la Inteligencia», Estación 4 | HTML+JS → `a4_actividad.py` |
| A5 | Voz → Medallón (Bronze/Silver/Gold) | «De Cero a IA con Snowflake y SQL» | SQL Snowflake → SQLite |
| A6 | Ingeniero SeñalMóvil (3G–6G) | Agente de IA (Gem de Gemini) | System Prompt → LLM / base local |

## Inicio rápido

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/make_sample_data.py                        # datos de ejemplo (una vez)
python -m pytest -q                                       # 63 pruebas
python app_gradio.py                                      # http://127.0.0.1:7860
```

Sin ninguna clave todo funciona con respaldos locales. Para activar el LLM (A5 y A6) y la transcripción automática:

```bash
pip install anthropic faster-whisper
export ANTHROPIC_API_KEY=...      # ver config/.env.example; en Colab usa «Secrets»
```

Uso desde código:

```python
from core.orchestrator import Orchestrator
from ingestion.conditioning import build_frame

jarvis = Orchestrator()
print(jarvis.ask("¿Es viable un enlace Bogotá–Ibagué de 130 km a 5 GHz?").text)
print(jarvis.handle(build_frame(files=["data/samples/queja_cliente.wav"])).text)
```

**Colab:** abre `JARVIS_Demo.ipynb` (clona el repo, instala, lanza Gradio). Detalles en el propio cuaderno.

## Estructura

```
core/            contrato de agentes (base.py), registro, router, orquestador, LLM opcional, casos de demo
ingestion/       capa 1: construcción de tramas y acondicionamiento de señal/audio
agents/          capa 3: A1–A6 (+ knowledge/Agente_Instrucciones.md, el prompt original del Gem)
observability/   capa 4: bitácora SQLite y métricas
app_gradio.py    interfaz de la demo en vivo
scripts/         make_sample_data.py · run_test_report.py · gen_catalog.py
tests/           63 pruebas: por agente, núcleo y extremo a extremo (los casos de la demo)
docs/            ARQUITECTURA.md · CATALOGO_AGENTES.md · INFORME_PRUEBAS.md · fuentes_originales/ (app.html, script .m)
config/          .env.example (sin credenciales)
data/samples/    audios, capturas y transcripción de ejemplo
```

## Entregables de la guía → dónde están

| # | Entregable | Archivo |
|---|---|---|
| 1 | Documento técnico de arquitectura | `docs/ARQUITECTURA.md` (diagrama Mermaid, interfaces, DSP aplicado) |
| 2 | Catálogo de agentes | `docs/CATALOGO_AGENTES.md` (generado desde el código; estado verificado) |
| 3 | Código y repositorio | este repositorio |
| 4 | Demostración en vivo | `app_gradio.py` / `JARVIS_Demo.ipynb` + guion abajo |
| 5 | Informe de pruebas y métricas | `docs/INFORME_PRUEBAS.md` (se regenera con `python scripts/run_test_report.py`) |

## Guion de demostración (≈ 10 min)

1. **Pestaña Estado**: agentes cargados, si hay LLM/Whisper.
2. **Chat → A2**: «¿Es viable un enlace Bogotá–Ibagué de 130 km a 5 GHz?» → 148.66 dB, NO VIABLE.
3. **Chat → A5**: sube una nota de voz → Bronze/Silver/Gold, NEGATIVO · Queja de Cliente.
4. **Chat → A3**: «analiza la señal sísmica» → figura de 5 paneles (lóbulos −92 dB, 68.7 dB a 60 Hz).
5. **Pruebas de error → E2** (señal degradada) y **E3** (25 % NaN: la ingesta rechaza antes de llegar al agente).
6. **Pruebas de error → E4**: golpes al teléfono; JARVIS corrige y avisa qué habría dicho la app original.
7. **Cadena A2 + A6** (caso N7): dos agentes, una respuesta consolidada.
8. **Pestaña Observabilidad**: latencias p50/p95 y fallos registrados.

Preguntas técnicas probables: por qué la mediana y no la media (A1) · por qué Blackman-Harris pese a ensanchar el lóbulo (A3) · por qué fs = 50 Hz (A4) · qué cambia entre `AI_TRANSCRIBE` y Whisper (A5) · por qué el Caso 1 no es 4G (A6).

## Pendiente antes de sustentar

- [ ] Poner el **`queja_cliente.ogg` real** (y su `queja_cliente.json`) en `data/samples/`; el `.wav` incluido es sintético y no tiene habla.
- [ ] Probar en Colab **Whisper** y el **LLM** (no se pudieron ejecutar al desarrollar: sin red ni modelos).
- [ ] Completar «Responsable JARVIS» en cada ficha del catálogo y revisar los autores.
- [ ] Subir a GitHub (el `.gitignore` ya excluye `.env`, `outputs/` y `*.db`) y poner la URL en el cuaderno.
- [ ] Grabar un video de respaldo de la demo por si falla la red del aula.
