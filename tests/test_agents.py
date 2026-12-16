"""Pruebas unitarias por agente (una ficha técnica = pruebas individuales)."""
import json
import time

import numpy as np
import pytest

from agents.a1_rf_pipeline import FEATURES, RFPipelineAgent, extract_features, make_demo_dataset, read_capture
from agents.a2_radioenlace import RadioenlaceAgent, fspl_db, max_distance_km
from agents.a3_espectral import EspectralAgent, alias_frequency, analyze, simulate
from agents.a4_actividad import (ActividadAgent, bandpass_iir, inject_spikes, mag_to_accel,
                                 simulate_magnitude)
from agents.a5_voz_medallon import VozMedallonAgent, normalize_transcript, rules_gold
from agents.a6_senalmovil import SenalMovilAgent
from core.base import AgentError, Frame
from ingestion.conditioning import build_frame, condition_frame, despike


# ------------------------------------------------------------------ A2
@pytest.mark.parametrize("d,f,esperado,viable", [
    (130, 5, 148.66, False), (130, 24, 162.28, False), (130, 2.4, 142.28, False),
    (130, 1, 134.68, True), (13, 5, 128.66, True)])
def test_a2_tabla_del_informe(d, f, esperado, viable):
    assert fspl_db(d, f) == pytest.approx(esperado, abs=0.01)
    r = RadioenlaceAgent().run(Frame(kind="event", payload={"distance_km": d, "freq_ghz": f}))
    assert r.ok and r.data["viable"] is viable


def test_a2_alcance_y_texto():
    assert max_distance_km(5) == pytest.approx(48.0, abs=0.1)
    r = RadioenlaceAgent().run(Frame(text="enlace Bogotá–Ibagué de 130 km a 5000 MHz"))
    assert r.ok and r.data["freq_ghz"] == 5.0


@pytest.mark.parametrize("texto", ["enlace de -5 km a 5 GHz", "enlace de 0 km a 5 GHz", "enlace a 5 GHz", "enlace de 10 km"])
def test_a2_entradas_invalidas(texto):
    r = RadioenlaceAgent().run(Frame(text=texto))
    assert not r.ok and r.error


# ------------------------------------------------------------------ A3
def test_a3_reproduce_el_informe():
    x, ref = simulate()
    r = analyze(x, 500, x_ref=ref)
    assert r["df"] == pytest.approx(0.122, abs=1e-3)
    assert r["lobulos_db"]["Rectangular"] == pytest.approx(-13.3, abs=0.2)
    assert r["lobulos_db"]["Hamming"] == pytest.approx(-42.7, abs=0.3)
    assert r["lobulos_db"]["Blackman-Harris"] == pytest.approx(-92.0, abs=0.5)
    assert r["f_central_hz"] == pytest.approx(4.03, abs=0.1)
    assert -r["atenuacion_60hz_db"] == pytest.approx(68.7, abs=1.0)
    assert r["ganancia_snr_ref_db"] == pytest.approx(19.0, abs=1.5)
    assert r["chequeo_tdf"] < 1e-6
    assert alias_frequency(260, 500) == 240


def test_a3_captura_corta_y_degradada():
    x, _ = simulate()
    r = EspectralAgent().run(Frame(kind="signal", payload={"samples": x[:1500]}, fs=500))
    assert r.ok and any("N=1024" in w for w in r.warnings)
    r = EspectralAgent().run(Frame(text="analiza la señal sísmica ruidosa degradada"))
    assert r.ok and r.warnings and r.data["f_central_hz"] == pytest.approx(4.0, abs=0.3)


def test_a3_fs_baja_avisa_aliasing():
    x, _ = simulate(fs=300)
    r = EspectralAgent().run(Frame(kind="signal", payload={"samples": x}, fs=300))
    assert r.ok and any("aliasing" in w for w in r.warnings)


# ------------------------------------------------------------------ A4
@pytest.mark.parametrize("act", ["quieto", "caminando", "corriendo"])
def test_a4_clasifica_cada_estado(act):
    ok = 0
    for seed in range(5):
        r = ActividadAgent().run(Frame(kind="signal", fs=50, payload={"accel": mag_to_accel(
            simulate_magnitude([(act, 20)], seed=seed))}))
        ok += r.data["distribucion"][act]
    assert ok == 5 * 10


def test_a4_independiente_de_la_orientacion():
    mag = simulate_magnitude([("caminando", 20)])
    estados = {ActividadAgent().run(Frame(kind="signal", fs=50, payload={"accel": mag_to_accel(mag, o)})).data["estado"]
               for o in [(0, 0, 1), (1, 0, 0), (0.3, -0.5, 0.8)]}
    assert estados == {"caminando"}


def test_a4_golpes_corregidos_con_hampel():
    sp = inject_spikes(simulate_magnitude([("quieto", 20)]))
    con = ActividadAgent().run(Frame(kind="signal", fs=50, payload={"samples": sp}))
    sin = ActividadAgent().run(Frame(kind="signal", fs=50, payload={"samples": sp}, meta={"robust": False}))
    assert con.data["distribucion"]["quieto"] == 10
    assert sin.data["distribucion"]["quieto"] < 10      # la app original se equivoca
    assert con.data["impulsos_corregidos"] == 4


def test_a4_sin_transitorio_inicial():
    y = bandpass_iir(np.full(200, 9.81), 50)
    assert np.max(np.abs(y)) < 1e-9


def test_a4_errores():
    assert not ActividadAgent().run(Frame(kind="signal", fs=10, payload={"samples": np.arange(100.)})).ok
    assert not ActividadAgent().run(Frame(kind="signal", fs=50, payload={"samples": np.arange(30.)})).ok
    assert not ActividadAgent().run(Frame(text="simula algo")).ok


def test_despike_no_toca_oscilaciones_legitimas():
    for act in ("caminando", "corriendo"):
        _, n = despike(simulate_magnitude([(act, 20)]))
        assert n == 0


# ------------------------------------------------------------------ A1
def test_a1_lote_con_archivos_danados(tmp_path):
    make_demo_dataset(str(tmp_path), seed=3)
    r = RFPipelineAgent().run(build_frame(files=[str(tmp_path)]))
    assert r.ok and r.data["n_leidos"] == 12 and r.data["n_fallidos"] == 2
    nombres = {f["archivo"] for f in r.data["fallidos"]}
    assert nombres == {"corrupto_01.xlsx", "vacio_01.csv"}
    assert r.data["acierto"] >= 0.9
    assert len({row["n_muestras"] for row in r.data["tabla"]}) > 3   # longitudes distintas, sin recortar


def test_a1_mascara_vectorizada_equivale_al_bucle():
    x = np.random.default_rng(0).standard_normal(200_000); x[::5000] += 30
    med, sig = np.median(x), 1.4826 * np.median(np.abs(x - np.median(x)))
    t0 = time.perf_counter(); v = x[np.abs(x - med) < 6 * sig]; t_vec = time.perf_counter() - t0
    t0 = time.perf_counter(); lst = [s for s in x if abs(s - med) < 6 * sig]; t_loop = time.perf_counter() - t0
    assert np.array_equal(v, np.array(lst)) and t_vec < t_loop


def test_a1_mediana_es_robusta_frente_a_la_media():
    x = np.random.default_rng(1).standard_normal(5000) * 0.3; x[::250] += 8
    f = extract_features(x)
    assert abs(f["mediana"]) < 0.05 and set(FEATURES) <= set(f)


def test_a1_sin_archivos_validos():
    r = RFPipelineAgent().run(build_frame(files=["/no/existe.csv"]))
    assert not r.ok and "no existe" in r.error


# ------------------------------------------------------------------ A5
def test_a5_medallon_completo(tmp_path):
    db = str(tmp_path / "m.db")
    f = condition_frame(build_frame(files=["data/samples/queja_cliente.wav"], meta={"db_path": db}))
    r = VozMedallonAgent().run(f, {})
    assert r.ok and r.data["gold"]["sentimiento"] == "NEGATIVO"
    assert r.data["gold"]["categoria"] == "Queja de Cliente" and len(r.data["silver"]) == 1
    # idempotencia (el INSERT duplicado de Snowflake ya no duplica)
    r2 = VozMedallonAgent().run(condition_frame(build_frame(files=["data/samples/queja_cliente.wav"], meta={"db_path": db})), {})
    assert any("idempotente" in w for w in r2.warnings)
    import sqlite3
    assert sqlite3.connect(db).execute("select count(*) from bronze_transcripciones").fetchone()[0] == 1


def test_a5_audio_ilegible_sin_transcripcion_falla_con_instruccion(tmp_path):
    f = condition_frame(build_frame(files=["data/samples/audio_corrupto.ogg"], meta={"db_path": str(tmp_path / "m.db")}))
    assert f.quality["estado"] == "degradada"
    r = VozMedallonAgent().run(f, {})
    assert not r.ok and "transcripción" in r.error


def test_a5_reglas_y_formato():
    assert rules_gold("Gracias, excelente servicio")["sentimiento"] == "POSITIVO"
    assert rules_gold("quiero una cotización de precio")["categoria"] == "Ventas"
    with pytest.raises(AgentError):
        normalize_transcript({"segments": []}, None)
    with pytest.raises(AgentError):
        normalize_transcript('{"segments": [{"text": "hola"}]}', None)


class _FakeLLM:
    name = "fake"
    def complete(self, system, user, max_tokens=900):
        if "analista" in system:
            return json.dumps({"resumen": "Cliente sin internet.", "sentimiento": "NEGATIVO", "categoria": "Soporte Técnico"})
        return "respuesta del LLM"


class _BrokenLLM:
    name = "roto"
    def complete(self, *a, **k):
        raise RuntimeError("sin red")


def test_a5_con_llm_y_con_llm_roto(tmp_path):
    mk = lambda: condition_frame(build_frame(text="transcripción: Hola, sin internet.", meta={"db_path": str(tmp_path / "x.db")}))
    r = VozMedallonAgent().run(mk(), {"llm": _FakeLLM()})
    assert r.data["gold"]["categoria"] == "Soporte Técnico" and "LLM" in r.data["metodo_gold"]
    r = VozMedallonAgent().run(mk(), {"llm": _BrokenLLM()})
    assert r.ok and r.data["metodo_gold"].startswith("reglas")


# ------------------------------------------------------------------ A6
def test_a6_base_de_conocimiento():
    kb = SenalMovilAgent().kb
    assert len(kb["parte1"]) == 10 and len(kb["parte2"]) == 4 and set(kb["parte3"]) == {1, 2}
    assert [kb["parte2"][i]["gen"] for i in (1, 2, 3, 4)] == ["5G", "3G", "6G", "4G"]
    assert [kb["parte1"][i]["gen"] for i in range(1, 11)] == ["3G", "4G", "5G", "6G", "3G", "5G", "4G", "6G", "3G", "6G"]


def test_a6_respuestas_locales():
    a = SenalMovilAgent()
    r = a.run(Frame(text="¿Por qué el Caso 1 no puede ser 4G?"), {})
    assert "10 ms" in r.message and r.data["tema"] == "caso 1 descarte 4G"
    assert "ítem/mecanismo 1" in a.run(Frame(text="¿y el 1?"), {}).message          # regla de ambigüedad
    assert "14.0 dB" in a.run(Frame(text="¿cuántos dB hay entre 28 GHz y 140 GHz?"), {}).message
    assert "6G no existe" in a.run(Frame(text="¿6G ya existe?"), {}).message


def test_a6_llm_y_caida_a_local():
    a = SenalMovilAgent()
    r = a.run(Frame(text="variación a 28 GHz"), {"llm": _FakeLLM()})
    assert r.data["modo"] == "llm" and r.message == "respuesta del LLM"
    r = a.run(Frame(text="¿Por qué el Caso 1 no puede ser 4G?"), {"llm": _BrokenLLM()})
    assert r.ok and r.data["modo"] == "local" and any("LLM no disponible" in w for w in r.warnings)
