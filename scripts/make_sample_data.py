"""Genera los datos de ejemplo de la demo (determinista).

* data/samples/queja_cliente.wav  : audio SINTÉTICO de 15 s (ráfagas tipo voz + ruido de
  fondo). No contiene habla real: sirve para ejercitar la capa de ingesta de audio.
  Sustitúyelo por tu `queja_cliente.ogg` real de WhatsApp.
* data/samples/queja_cliente.json : la transcripción de la práctica de Snowflake
  (formato AI_TRANSCRIBE). Si el audio real se llama igual, A5 la usa de respaldo.
* data/samples/ruido_blanco.wav   : solo ruido (caso de señal degradada para A5).
* data/samples/audio_corrupto.ogg : bytes basura (caso de archivo ilegible).
* data/samples/rf_demo/           : capturas de longitud variable + 1 xlsx corrupto + 1 csv vacío.
"""
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agents.a1_rf_pipeline import make_demo_dataset  # noqa: E402

OUT = ROOT / "data" / "samples"
OUT.mkdir(parents=True, exist_ok=True)
FS = 16000
rng = np.random.default_rng(5)

# audio "tipo voz": ráfagas de armónicos con envolvente silábica + ruido de fondo
t = np.arange(15 * FS) / FS
env = np.clip(np.sin(2 * np.pi * 3.2 * t) , 0, None) ** 2 * (np.sin(2 * np.pi * 0.25 * t) > -0.6)
f0 = 130 + 20 * np.sin(2 * np.pi * 0.7 * t)
voz = sum((1 / k) * np.sin(2 * np.pi * k * np.cumsum(f0) / FS) for k in range(1, 8))
x = 0.35 * env * voz + 0.01 * rng.standard_normal(t.size)
sf.write(OUT / "queja_cliente.wav", (0.8 * x / np.abs(x).max()).astype("float32"), FS)

(OUT / "queja_cliente.json").write_text(json.dumps({
    "audio_duration": 15,
    "segments": [{"speaker_label": "SPEAKER_00", "start": 0.0, "end": 15.0,
                  "text": "Hola, llevo tres dias sin internet en la oficina y nadie me contesta, "
                          "necesito una solucion urgente."}]}, ensure_ascii=False, indent=2),
    encoding="utf-8")

sf.write(OUT / "ruido_blanco.wav", (0.3 * rng.standard_normal(8 * FS)).astype("float32"), FS)
(OUT / "audio_corrupto.ogg").write_bytes(b"OggS\x00\x02 esto no es audio valido" + bytes(range(200)))
make_demo_dataset(str(OUT / "rf_demo"), seed=11)
print("datos de ejemplo escritos en", OUT)
