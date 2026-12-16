# Documento técnico de arquitectura JARVIS

Procesamiento Digital de Señales · Grupo 01N25 (ID 8339845) · Fundación Universitaria San Mateo

## 1. Visión general

JARVIS es un núcleo orquestador en Python que **registra, estandariza y conecta** los seis agentes construidos durante el ciclo. Cada petición atraviesa cuatro capas, tratadas como una cadena de procesamiento con parámetros medibles:

```mermaid
flowchart LR
    U([Usuario<br/>texto · voz · archivos · señal]) --> I

    subgraph L1["Capa 1 · Ingesta y acondicionamiento"]
        I[build_frame<br/>validación de campos] --> C[condition_frame<br/>interpolación NaN · saturación<br/>impulsos · SNR de audio · DC]
    end

    C -- "rechazada" --> X([Respuesta de error<br/>sin llegar a ningún agente])
    C --> R

    subgraph L2["Capa 2 · Orquestación (JARVIS)"]
        R[Router<br/>tipo de trama · palabras clave<br/>contexto de sesión] --> O[Orquestador<br/>ejecuta 1..n agentes<br/>consolida la respuesta]
    end

    subgraph L3["Capa 3 · Agentes especializados  (contrato Frame → AgentResult)"]
        A1[A1 Capturas RF]
        A2[A2 Radioenlace FSPL]
        A3[A3 Espectral sísmica]
        A4[A4 Actividad]
        A5[A5 Voz Medallón]
        A6[A6 SeñalMóvil]
    end

    O --> A1 & A2 & A3 & A4 & A5 & A6
    A1 & A2 & A3 & A4 & A5 & A6 --> O

    subgraph L4["Capa 4 · Observabilidad"]
        LOG[(SQLite<br/>ejecuciones)]
        MET[Métricas p50/p95<br/>tasa de éxito]
    end

    O -. "agente · estado · latencia · calidad · error" .-> LOG --> MET
    O --> OUT([Respuesta consolidada<br/>+ figuras])
    A5 -.-> DB[(SQLite Medallón<br/>Bronze/Silver/Gold)]
    A6 -.-> LLM{{LLM opcional}}
    A5 -.-> LLM
```

## 2. Capas y responsabilidades

| Capa | Módulo | Responsabilidad |
|---|---|---|
| 1 · Ingesta y acondicionamiento | `ingestion/conditioning.py` | Convierte lo que llega (texto, audio, archivos, señal, evento) en una `Frame` validada. Para señales: valida `fs`, interpola huecos, detecta saturación e impulsos y resume la calidad en `frame.quality`. Para audio: decodifica (soundfile/ffmpeg), pasa a mono, normaliza y estima SNR y silencio. Rechaza lo inutilizable **antes** de enrutar |
| 2 · Orquestación | `core/router.py`, `core/orchestrator.py` | Selecciona agente o cadena de agentes, mantiene el contexto de sesión (últimos 20 mensajes), ejecuta, consolida y registra |
| 3 · Agentes | `agents/` | Un módulo por agente con `AgentCard`, `validate()` y `process()`; `run()` añade aislamiento de excepciones y medición de latencia |
| 4 · Observabilidad | `observability/logger.py` | Bitácora SQLite con una fila por ejecución: sesión, agente, motivo de ruta, tipo de entrada, estado, calidad, latencia, advertencias, error. Métricas por agente (éxito, p50, p95, máx) y exportación a CSV |

## 3. Interfaces y protocolos

Todo el sistema habla un único protocolo interno, definido en `core/base.py`:

```text
Frame        kind: text | signal | audio | file | event
             text, payload{...}, fs, meta{...}, quality{...}  ← la llena la ingesta
AgentResult  ok, agent_id, message (Markdown), data{...}, warnings[], artifacts{nombre: ruta}, error, latency_ms
AgentCard    id, name, version, authors, integration_date, role, domain, stages[], contract_in/out,
             env_vars, dependencies, failure_modes, source_activity, keywords, status
```

- **Despacho:** `Router.route(frame, cards, available, last_agent) → Route(agents, reason, scores)`. Prioridad: agente forzado (`meta.agent`) → tipo de trama (audio→A5, archivos→A1, acelerómetro→A4) → puntuación por palabras clave y patrones numéricos (`130 km`, `5 GHz`, `caso 1`) → coincidencia débil → continuidad de sesión (solo mensajes cortos de seguimiento). Si dos agentes puntúan ≥ 60 % del primero se ejecuta una **cadena** y se consolida (p. ej. A2 + A6).
- **Aislamiento de fallos:** `BaseAgent.run()` captura `AgentError` (entrada inválida, mensaje claro al usuario) y cualquier otra excepción (se registra con traceback acotado); el orquestador nunca se cae por un agente. `AgentRegistry` carga cada módulo por separado: si uno no importa, queda como *no disponible* y el resto sigue.
- **LLM opcional:** `core/llm.py` expone `complete(system, user)`. Sin clave, A5 y A6 usan sus respaldos locales; con clave, A6 ejecuta el System Prompt original del Gem y A5 genera resumen/sentimiento/categoría.
- **Persistencia:** `outputs/jarvis_log.db` (bitácora) y `outputs/medallon.db` (Bronze/Silver/Gold de A5).

## 4. Aplicación de conceptos de procesamiento digital de señales

| Concepto | Dónde se aplica | Detalle |
|---|---|---|
| **Muestreo y Nyquist** | Ingesta (valida `fs`), A3, A4 | A3: fs = 500 Hz ≥ 2·200 Hz; aliasing de 260 Hz → 240 Hz. A4: fs = 50 Hz ≫ 2·10 Hz y se rechaza fs < 21 Hz. Resolución espectral Δf = fs/N = 0.122 Hz (A3) |
| **Normalización** | Ingesta de audio, A3, A4 | Quita de DC; pico a 0.9 en audio; magnitud 3D del acelerómetro (invariante a la orientación) |
| **Ruido y robustez** | Ingesta, A1, A4 | Interpolación de huecos (límite 20 %); detección de impulsos con z robusto (MAD); filtro de Hampel (A4); máscara lógica con mediana + MAD (A1) en lugar de la media |
| **Filtrado** | A3, A4 | A3: FIR pasa-banda de fase lineal por ventanas (Hamming, orden 400, 2–30 Hz) con `filtfilt` (fase cero); atenuación de 60 Hz ≈ 68.7 dB. A4: IIR de 1.er orden HP 0.5 Hz + LP 10 Hz |
| **Ventanado y fuga espectral** | A3, A4 | Rectangular −13.3 dB, Hamming −42.7 dB, Blackman-Harris −92.0 dB de lóbulo secundario; ventanas de 2 s (100 muestras) en A4 |
| **Representación espectral** | A3, A4, A1 | FFT y TDF verificada contra la sumatoria; PSD de Welch (50 % solape); DFT 0.5–10 Hz en A4; razón pico/mediana espectral como feature en A1 |
| **Relación señal a ruido** | A3, ingesta de audio | Ganancia de SNR por integración de la PSD y contra referencia limpia; SNR de audio por percentiles de energía de trama (alerta < 10 dB) |
| **Cuantización / señal de voz** | A5 | La nota de voz se trata como señal muestreada (fs, nivel, saturación) antes de la transcripción |
| **Latencia** | Observabilidad | Latencia por agente en cada ejecución; p50/p95 en el informe; la sobrecarga de ingesta+ruta es del orden de 1 ms frente a decenas o cientos de ms de los agentes más pesados (A3, A4, A1) |
| **Extracción de características** | A1, A4 | Del dominio del tiempo y la frecuencia a vectores de tamaño fijo (energía, picos, RMS, pico-a-pico, frecuencia pico) para el clasificador, en vez de la serie cruda |

## 5. Flujo de datos por agente (resumen)

- **A1:** carpeta/archivos → lectura aislada por archivo → lista de señales de longitud variable → máscara de atípicos → features → RandomForest → tabla + bitácora de fallos.
- **A2:** texto/evento → extracción de d y f → FSPL → decisión (umbral 140 dB) → alcance máximo y frecuencia máxima.
- **A3:** señal + fs → acondicionamiento → FFT con 3 ventanas → Welch → FIR → SNR → figura de 5 paneles.
- **A4:** acelerómetro → magnitud → (Hampel) → pasa-banda → ventanas de 2 s → RMS, pico-a-pico, frecuencia pico → árbol de umbrales → estado por ventana y predominante.
- **A5:** audio → calidad → transcripción (Whisper o manual) → Bronze (JSON) → Silver (`json_each`) → Gold (LLM o reglas).
- **A6:** pregunta + historial → LLM con el System Prompt original, o búsqueda en la clave del taller → respuesta.

## 6. Decisiones de diseño y límites

- **Python como lenguaje único del núcleo:** las actividades vienen de MATLAB, JavaScript, SQL y un Gem; portarlas permite una sola interfaz, pruebas automáticas y reproducibilidad (`requirements.txt`).
- **Respaldos locales en lugar de dependencias duras:** la demo no debe depender de la red del aula.
- **Límites conocidos:** router por reglas (no entiende paráfrasis raras); clasificadores de A1 y A4 entrenados/calibrados con datos sintéticos; Whisper y el LLM por verificar en Colab. Ver `INFORME_PRUEBAS.md`.
