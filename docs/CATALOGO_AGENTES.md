# Catálogo de agentes integrados en JARVIS

*Generado automáticamente por `scripts/gen_catalog.py` el 2026-12-15. Las fichas salen del código (`AgentCard` de cada agente) y el estado de integración se verifica ejecutando los casos de la demo.*

## Tabla resumen

| ID | Agente | Entrada → salida | Origen (actividad de clase) | Conectado al núcleo | Casos de flujo completo | Documentado |
|---|---|---|---|---|---|---|
| A1 | Pipeline de capturas RF (ingestión, features, clasificación) | archivos (CSV/XLSX/NPY) -> tabla de features + etiqueta | Cuestionario de sustentación: Diseño de Pipeline de Procesamiento e IA | ✅ | N4 ✅ · E7 ✅ | ✅ |
| A2 | Simulador de radioenlace (FSPL) | texto o evento -> tabla/diagnóstico | MATLAB Básico - Laboratorio 1: Tu primer script | ✅ | N1 ✅ · N7 ✅ · E1 ✅ | ✅ |
| A3 | Auditoría espectral sísmica (FFT·Welch·FIR) | señal (serie temporal + fs) -> métricas y figuras | Hackathon de Auditoría Espectral (script_pds_grupoX.m, informe Grupo 10) | ✅ | N2 ✅ · E2 ✅ | ✅ |
| A4 | Detector de actividad (acelerómetro) | señal (acelerómetro 3 ejes o magnitud) -> tabla de features y etiqueta | Laboratorio «Del Ruido a la Inteligencia» (Estación 4, app.html) | ✅ | N3 ✅ · E4 ✅ | ✅ |
| A5 | Voz a insights (Medallón Bronze/Silver/Gold) | audio -> texto -> tabla (SQLite) | Laboratorio «De Cero a IA con Snowflake y SQL» | ✅ | N5 ✅ · E5 ✅ · E6 ✅ | ✅ |
| A6 | Ingeniero SeñalMóvil (3G·4G·5G·6G) | texto -> texto | Agente de IA para Procesamiento de Señales (Gem «Ingeniero SeñalMóvil») | ✅ | N6 ✅ · E9 ✅ | ✅ |

> **Roles por integrante:** los autores salen de las portadas de cada informe. El reparto de roles dentro de la integración (quién mantiene qué agente) debe completarlo el equipo en la columna «Responsable JARVIS» de cada ficha.

## A1 · Pipeline de capturas RF (ingestión, features, clasificación)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A1** · Pipeline de capturas RF (ingestión, features, clasificación) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Ana María Ávila |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | Cuestionario de sustentación: Diseño de Pipeline de Procesamiento e IA |
| Rol | Procesa lotes de capturas de sensores RF: lee, filtra atípicos, extrae features y clasifica. |
| Dominio de señal/dato | archivos (CSV/XLSX/NPY) -> tabla de features + etiqueta |
| Etapas de procesamiento | 1. Preprocesamiento: listado con glob, lectura aislada por archivo (try/except), lista de longitudes variables<br>2. Transformación: máscara lógica de atípicos con mediana + MAD<br>3. Análisis: energía, picos, media, mediana, varianza, fracción de atípicos, razón espectral<br>4. Regla de decisión: RandomForest (libre / ocupado / interferido); salida: tabla + bitácora de fallos |
| Contrato de entrada | Frame file {paths:[archivos o carpetas]} o texto «genera capturas de ejemplo» |
| Contrato de salida | data: {tabla:[{archivo, features..., prediccion}], fallidos:[{archivo, error}], resumen} |
| Variables de entorno | ninguna |
| Dependencias | NumPy/SciPy (núcleo) |
| Manejo de fallos | • archivo corrupto/vacío/formato inválido -> se registra {archivo, mensaje} y se continúa<br>• ningún archivo válido -> AgentError<br>• etiqueta en el nombre (libre_01.csv) permite calcular la tasa de acierto |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N4 ✅ · E7 ✅ · documentado ✅ |

## A2 · Simulador de radioenlace (FSPL)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A2** · Simulador de radioenlace (FSPL) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Ana María Ávila Gutiérrez |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | MATLAB Básico - Laboratorio 1: Tu primer script |
| Rol | Calcula la pérdida en espacio libre y decide si un radioenlace es viable. |
| Dominio de señal/dato | texto o evento -> tabla/diagnóstico |
| Etapas de procesamiento | 1. Preprocesamiento: extracción y validación de d (km) y f (GHz)<br>2. Análisis: FSPL = 92.4 + 20log10(d) + 20log10(f)<br>3. Regla de decisión: viable si FSPL < 140 dB<br>4. Salida: FSPL, diagnóstico, alcance máximo y frecuencia máxima |
| Contrato de entrada | Texto con «N km» y «N GHz», o evento {distance_km, freq_ghz, [punto_a, punto_b, umbral_db]} |
| Contrato de salida | data: {fspl_db, viable, umbral_db, margen_db, d_max_km, f_max_ghz} |
| Variables de entorno | ninguna |
| Dependencias | NumPy/SciPy (núcleo) |
| Manejo de fallos | • distancia o frecuencia ausentes/≤0 -> AgentError con mensaje claro<br>• valores absurdos (>40 000 km, >1 THz) -> advertencia |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N1 ✅ · N7 ✅ · E1 ✅ · documentado ✅ |

## A3 · Auditoría espectral sísmica (FFT·Welch·FIR)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A3** · Auditoría espectral sísmica (FFT·Welch·FIR) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Ana María Ávila Gutiérrez, Christian David Dávila |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | Hackathon de Auditoría Espectral (script_pds_grupoX.m, informe Grupo 10) |
| Rol | Audita una señal de telemetría sísmica contaminada por la red eléctrica: espectro, ventanas, PSD, filtrado FIR y ganancia de SNR. |
| Dominio de señal/dato | señal (serie temporal + fs) -> métricas y figuras |
| Etapas de procesamiento | 1. Preprocesamiento: validación de fs, interpolación de huecos, quita de DC<br>2. Transformación: FFT con 3 ventanas, PSD de Welch (50 % solape), FIR pasa-banda 2–30 Hz<br>3. Análisis: lóbulos secundarios, frecuencia central, atenuación a 60 Hz, SNR (PSD y referencia)<br>4. Salida: informe en texto, tabla de métricas y figura de 5 paneles |
| Contrato de entrada | Frame señal {samples, fs} (≥256 muestras), o texto «analiza la señal sísmica» (usa la señal sintética del laboratorio; «ruidosa/degradada» añade ruido, impulsos y huecos) |
| Contrato de salida | data: {f_central_hz, lobulos_db, atenuacion_60hz_db, snr_*_db, ganancia_snr_*} |
| Variables de entorno | ninguna |
| Dependencias | NumPy/SciPy (núcleo) |
| Manejo de fallos | • fs inválida o señal constante/vacía -> rechazada<br>• >20 % de muestras NaN -> rechazada; menos -> interpoladas y avisadas<br>• captura más corta que N=4096 -> N se reduce a la potencia de 2 disponible<br>• fs < 400 Hz -> advertencia de aliasing para la red de 180 Hz |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N2 ✅ · E2 ✅ · documentado ✅ |

## A4 · Detector de actividad (acelerómetro)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A4** · Detector de actividad (acelerómetro) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Luis Segura, Laura Tarquino, Ana Ávila, Andrés Ite, Roberto Cuero |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | Laboratorio «Del Ruido a la Inteligencia» (Estación 4, app.html) |
| Rol | Clasifica quieto / caminando / corriendo a partir del acelerómetro del teléfono. |
| Dominio de señal/dato | señal (acelerómetro 3 ejes o magnitud) -> tabla de features y etiqueta |
| Etapas de procesamiento | 1. Preprocesamiento: magnitud 3D, (opcional) filtro de Hampel anti-impulsos<br>2. Transformación: pasa-banda IIR 0.5–10 Hz, ventanas de 2 s (100 muestras a 50 Hz)<br>3. Análisis: RMS, pico-a-pico y frecuencia pico por DFT 0.5–10 Hz<br>4. Regla de decisión: árbol de umbrales; salida por ventana + estado predominante |
| Contrato de entrada | Frame señal con payload.accel (n×3) o payload.samples (magnitud) y fs (50 Hz por defecto); o texto «simula caminando/corriendo/secuencia» |
| Contrato de salida | data: {estado, ventanas:[{t, freq_pico_hz, rms, p2p, estado}], impulsos_corregidos, estado_sin_correccion} |
| Variables de entorno | ninguna |
| Dependencias | NumPy/SciPy (núcleo) |
| Manejo de fallos | • menos de una ventana (2 s) de datos -> AgentError<br>• fs < 21 Hz no respeta Nyquist para 10 Hz -> AgentError<br>• impulsos atípicos -> corregidos con Hampel y avisados |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N3 ✅ · E4 ✅ · documentado ✅ |

## A5 · Voz a insights (Medallón Bronze/Silver/Gold)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A5** · Voz a insights (Medallón Bronze/Silver/Gold) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Ana María Ávila |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | Laboratorio «De Cero a IA con Snowflake y SQL» |
| Rol | Transcribe una nota de voz y la convierte en resumen, sentimiento y categoría de negocio. |
| Dominio de señal/dato | audio -> texto -> tabla (SQLite) |
| Etapas de procesamiento | 1. Preprocesamiento: decodificación, mono, normalización, SNR estimada y fracción de silencio<br>2. Transformación: Bronze (JSON crudo) -> Silver (json_each, una fila por intervención)<br>3. Análisis: Gold con LLM o reglas de palabras clave (sentimiento, categoría, resumen)<br>4. Salida: fila Gold + trazabilidad de método (nota_metodo) |
| Contrato de entrada | Frame audio {path} (+ opcional payload.transcript: str o JSON AI_TRANSCRIBE, o <audio>.json), o texto «transcripción: ...» |
| Contrato de salida | data: {bronze_id, silver:[...], gold:{...}, metodo_transcripcion, metodo_gold, calidad_audio} |
| Variables de entorno | ANTHROPIC_API_KEY (opcional), JARVIS_WHISPER_MODEL (opcional, por defecto base), JARVIS_DB (opcional, ruta de SQLite) |
| Dependencias | sqlite3 (JSON1), soundfile/ffmpeg, faster-whisper (opcional) |
| Manejo de fallos | • audio ilegible + sin transcripción manual -> AgentError con instrucción<br>• Whisper no disponible -> respaldo a transcripción manual/JSON lateral<br>• SNR < 10 dB -> advertencia; INSERT repetido -> no duplica (índice único)<br>• sin LLM -> reglas de palabras clave (menos robustas: sin contexto ni sarcasmo) |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N5 ✅ · E5 ✅ · E6 ✅ · documentado ✅ |

## A6 · Ingeniero SeñalMóvil (3G·4G·5G·6G)

| Campo | Especificación |
|---|---|
| Identificador y nombre | **A6** · Ingeniero SeñalMóvil (3G·4G·5G·6G) · v1.0.0 · integrado el 2026-12-14 |
| Autor(es) (informe original) | Ana María Ávila Gutiérrez |
| Responsable JARVIS | *[por definir por el equipo]* |
| Actividad de origen | Agente de IA para Procesamiento de Señales (Gem «Ingeniero SeñalMóvil») |
| Rol | Responde y sustenta el taller «Procesos de Control de Señal en Redes Móviles». |
| Dominio de señal/dato | texto -> texto |
| Etapas de procesamiento | 1. Preprocesamiento: normalización del texto, detección de ítem/caso/generación<br>2. Análisis: LLM con el System Prompt original, o búsqueda en la clave del taller<br>3. Regla de decisión: reglas del prompt (numeración ambigua -> preguntar; sin «exclusivo»)<br>4. Salida: respuesta con problema/técnica/generación/evidencia/descarte |
| Contrato de entrada | Frame text (pregunta); historial de sesión en el contexto |
| Contrato de salida | data: {modo: llm|local, tema} |
| Variables de entorno | ANTHROPIC_API_KEY (opcional), JARVIS_LLM_MODEL (opcional) |
| Dependencias | anthropic (opcional) |
| Manejo de fallos | • sin clave de LLM -> modo local (solo preguntas del taller)<br>• error de red/API -> se cae al modo local con advertencia<br>• «el 1» sin indicar parte -> pregunta cuál (regla del prompt) |
| Estado de integración | conectado al núcleo ✅ · probado en flujo completo: N6 ✅ · E9 ✅ · documentado ✅ |

