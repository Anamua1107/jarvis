# Informe de pruebas, métricas y lecciones aprendidas

*Generado automáticamente por `scripts/run_test_report.py` el 2026-12-15 14:02 · Python 3.13.18 · Linux · modo sin LLM · pytest: 63 pruebas OK · duración del informe 30 s.*

## 1. Suite automática (pytest)

`63 passed in 3.89s`

Cubre contratos por agente, ingesta, router, aislamiento de fallos, observabilidad y los 16 casos de extremo a extremo de la demo.

## 2. Casos de la demo (16 casos × 10 repeticiones)

| ID | Caso | Tipo | Agente(s) | Estado | OK | p50 ms | p95 ms |
|---|---|---|---|---|---|---|---|
| N1 | Radioenlace Bogotá–Ibagué 130 km a 5 GHz | normal | A2 | ok | ✅ | 0 | 3 |
| N2 | Auditoría espectral de la señal sísmica | normal | A3 | ok | ✅ | 669 | 823 |
| N3 | Secuencia quieto→caminando→corriendo→caminando→quieto | normal | A4 | ok | ✅ | 136 | 164 |
| N4 | Lote de capturas RF (2 archivos defectuosos incluidos) | normal | A1 | ok | ✅ | 99 | 542 |
| N5 | Nota de voz de queja (transcripción manual) | normal | A5 | ok | ✅ | 8 | 13 |
| N6 | ¿Por qué el Caso 1 no puede ser 4G? | normal | A6 | ok | ✅ | 0 | 1 |
| N7 | Cadena A2 + A6: enlace de 24 GHz y retos de atenuación en 6G | normal | A2,A6 | ok | ✅ | 0 | 1 |
| E1 | Distancia negativa (A2) | error | A2 | error | ✅ | 0 | 0 |
| E2 | Señal sísmica DEGRADADA: ruido fuerte + impulsos + huecos (A3) | degradada | A3 | ok | ✅ | 591 | 725 |
| E3 | Captura con 25 % de muestras NaN (ingesta rechaza) | error | — | rechazada | ✅ | 0 | 0 |
| E4 | Golpes al teléfono sobre la señal de carrera (A4) | degradada | A4 | ok | ✅ | 103 | 113 |
| E5 | Audio ilegible y sin transcripción (A5) | error | A5 | error | ✅ | 44 | 49 |
| E6 | Audio solo ruido, transcripción manual (A5) | degradada | A5 | ok | ✅ | 5 | 7 |
| E7 | Archivo inexistente (A1) | error | A1 | error | ✅ | 0 | 0 |
| E8 | Petición sin agente (ruido en la conversación) | error | — | sin_ruta | ✅ | 0 | 0 |
| E9 | Número ambiguo «el 1» (regla del prompt de A6) | degradada | A6 | ok | ✅ | 0 | 0 |

**Resultado:** 16/16 casos con el comportamiento esperado. Las latencias de N2, N3, E2 y E4 incluyen la generación de la figura (matplotlib), y A1 el entrenamiento del clasificador en la primera llamada. Medidas en CPU, sin LLM ni Whisper.

## 3. Enrutamiento por intención

30/30 frases enrutadas al agente correcto (100 %), incluyendo 4 frases fuera de dominio que deben quedar sin agente.

Sin fallos en este conjunto. **Advertencia:** en la primera ejecución fallaron 2 frases («¿la RIS es un repetidor?» iba a radioenlace por la palabra «repetidor»; «dB entre 28 y 140 GHz» no tenía ruta) y se añadieron patrones al router **mirando esas mismas frases**, así que este 100 % está ajustado al conjunto: con usuarios reales la tasa será menor. Con LLM configurado se podría usar como desempate (mejora pendiente).

## 4. Experimentos por agente

**A2 · FSPL.** Los 5 casos de la Tabla 1 del informe de radioenlace se reproducen con error máximo 0.003 dB.

**A3 · Espectral** (señal sintética del laboratorio, semilla 10 de NumPy; MATLAB usaba su propio `rng(10)`, por eso el ruido —y el SNR— difieren levemente):

| Métrica | Informe (MATLAB) | Esta implementación (Python) |
|---|---|---|
| Lóbulo sec. rectangular | −13.3 dB | -13.3 dB |
| Lóbulo sec. Hamming | −42.7 dB | -42.7 dB |
| Lóbulo sec. Blackman-Harris | −92.0 dB | -92.0 dB |
| Frecuencia central (PSD) | 4.03 Hz | 4.03 Hz |
| Atenuación a 60 Hz | 68.7 dB | 68.7 dB |
| Ganancia SNR (PSD) | 33.1 dB | 33.2 dB |
| Ganancia SNR (vs. referencia limpia) | 19.0 dB | 19.0 dB |

**A4 · Actividad** (20 semillas × 10 ventanas de 2 s por clase; señal sintética calibrada con la tabla del informe, **no** datos reales de un teléfono):

| Clase real | Ventanas | Acierto limpio | Con 4 golpes, SIN filtro (app original) | Con 4 golpes, CON Hampel (JARVIS) |
|---|---|---|---|---|
| quieto | 200 | 100 % | 64 % | 100 % |
| caminando | 200 | 100 % | 95 % | 100 % |
| corriendo | 200 | 100 % | 100 % | 100 % |

**A1 · Capturas RF.** Acierto medio 100 % (mín. 100 %) en 30 lotes sintéticos, con 2 archivos defectuosos por lote siempre omitidos y registrados. **Cuidado:** las clases sintéticas (ruido / portadora / pulsos) están muy separadas; este número solo demuestra que la cadena funciona, no el rendimiento sobre capturas reales.

## 5. Métricas de la bitácora (SQLite) tras los casos anteriores

| Agente | Ejecuciones | Exitosas | Éxito % | p50 ms | p95 ms | máx ms |
|---|---|---|---|---|---|---|
| (sin agente) | 20 | 0 | 0.0 | 0.2 | 0.3 | 0.3 |
| A1 | 20 | 10 | 50.0 | 41.5 | 347.0 | 716.8 |
| A2 | 30 | 20 | 66.7 | 0.0 | 0.1 | 0.6 |
| A3 | 20 | 20 | 100.0 | 635.7 | 754.7 | 883.4 |
| A4 | 20 | 20 | 100.0 | 117.3 | 160.4 | 165.9 |
| A5 | 30 | 20 | 66.7 | 3.7 | 6.2 | 7.2 |
| A6 | 30 | 30 | 100.0 | 0.0 | 0.4 | 1.3 |

Las filas con éxito < 100 % son **intencionales**: provienen de los casos de error (E1, E5, E7, E3, E8) que deben fallar de forma controlada.

## 6. Problemas encontrados durante la centralización y lecciones aprendidas

Cada punto salió de ejecutar los agentes juntos; los marcados con 🐞 fueron fallos reales de esta integración que las pruebas atraparon.

| # | Problema | Causa | Solución / lección |
|---|---|---|---|
| 1 | El script espectral original está en **MATLAB**, no en Python | Cada actividad usó una herramienta distinta (MATLAB, JavaScript, SQL de Snowflake, un Gem de Gemini) | Se portó cada una a un módulo Python con la misma interfaz. Las cifras de lóbulos, frecuencia central y atenuación se reprodujeron; el SNR difiere en ±0.1–0.2 dB porque la semilla del ruido no es la de MATLAB |
| 2 | 🐞 `app.html`: la primera ventana de «quieto» salía como «caminando» | El filtro pasa-altos arranca en 0 y el escalón de la gravedad (9.8 m/s²) crea un transitorio | El filtro se inicializa en régimen con la primera muestra (prueba `test_a4_sin_transitorio_inicial`) |
| 3 | 🐞 Los golpes al teléfono falsean la actividad | El pico-a-pico y el RMS no son robustos a impulsos; la app original no los filtra | Filtro de Hampel con piso de ruido estimado por la primera diferencia y desviación local. Primera versión: marcaba picos legítimos de la carrera (falsos positivos); se ajustó hasta 0 falsos positivos en las 60 señales limpias probadas |
| 4 | 🐞 «enlace de **-5** km» se calculaba como 5 km | La expresión regular que extrae la distancia ignoraba el signo menos | El caso de error E1 lo detectó; la regex acepta signo y el agente rechaza distancias ≤ 0 |
| 5 | 🐞 «genera capturas de ejemplo» se enviaba al agente de actividad | La «continuidad de sesión» del router pisaba coincidencias débiles | Prioridad: coincidencia débil > continuidad, y la continuidad solo aplica a mensajes cortos que parecen seguimiento («y por qué…») |
| 6 | 🐞 CSV de capturas no se leían | `read_csv(sep=None)` confunde decimales y signos con delimitadores | Separador explícito `[,;\s]+` |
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

