"""Pruebas del núcleo: ingesta, router, orquestador, observabilidad, aislamiento de fallos."""
import numpy as np
import pytest

from core.base import AgentCard, AgentResult, BaseAgent, Frame
from core.orchestrator import Orchestrator
from core.registry import AgentRegistry
from core.router import route
from ingestion.conditioning import (audio_quality, build_frame, clipping_fraction, condition_frame,
                                    condition_signal, interpolate_gaps, normalize_audio)
from observability.logger import ExecutionLog


# ------------------------------------------------------------- ingesta
def test_ingesta_interpola_y_rechaza():
    x = np.sin(np.arange(1000) / 10); x[10:20] = np.nan
    y, rep = condition_signal(x, 100)
    assert np.isfinite(y).all() and rep["estado"] == "degradada" and rep["nan_frac"] == pytest.approx(0.01)
    x[:300] = np.nan
    with pytest.raises(Exception, match="rechazada"):
        condition_signal(x, 100)


@pytest.mark.parametrize("x,fs", [([1, 2, 3], 100), ([1.0] * 50, 100), (np.arange(50.), 0), (np.arange(50.), None), (["a", "b"] * 20, 10)])
def test_ingesta_entradas_invalidas(x, fs):
    with pytest.raises(Exception):
        condition_signal(x, fs)


def test_ingesta_detecta_saturacion_y_calidad_de_audio():
    x = np.clip(3 * np.sin(np.arange(5000) / 20), -1, 1)
    assert clipping_fraction(x) > 0.2
    rng = np.random.default_rng(0)
    ruido = 0.3 * rng.standard_normal(16000 * 4)
    assert audio_quality(ruido, 16000)["estado"] == "degradada"
    assert np.max(np.abs(normalize_audio(ruido + 0.5))) == pytest.approx(0.9, abs=1e-3)


def test_build_frame_tipos(tmp_path):
    assert build_frame(text="hola").kind == "text"
    assert build_frame(files=["data/samples/queja_cliente.wav"]).kind == "audio"
    assert build_frame(files=["data/samples/rf_demo"]).kind == "file"
    assert build_frame(signal=[1, 2, 3], fs=10).kind == "signal"
    with pytest.raises(Exception):
        build_frame(text="  ")


# ------------------------------------------------------------- router
def test_router_reglas(orch):
    cards, ids = orch.registry.cards(), orch.registry.ids()
    assert route(Frame(text="hola", meta={"agent": "A4"}), cards, ids).agents == ["A4"]
    assert route(build_frame(files=["data/samples/queja_cliente.wav"]), cards, ids).agents == ["A5"]
    assert route(build_frame(files=["data/samples/rf_demo"]), cards, ids).agents == ["A1"]
    assert route(Frame(kind="signal", payload={"accel": 1}, fs=50), cards, ids).agents == ["A4"]
    assert route(Frame(text="viabilidad del radioenlace de 50 km a 2.4 GHz"), cards, ids).agents == ["A2"]
    assert route(Frame(text="hola, ¿cómo estás?"), cards, ids).found is False
    assert route(Frame(text="¿la RIS es un repetidor?"), cards, ids).agents == ["A6"]
    assert route(Frame(text="¿cuántos dB hay entre 28 y 140 GHz?"), cards, ids).agents == ["A6"]
    assert route(Frame(text="y por qué no 5G?"), cards, ids, last_agent="A6").agents == ["A6"]
    assert route(Frame(text="hola, ¿cómo estás?"), cards, ids, last_agent="A6").found is False


def test_router_cadena(orch):
    r = route(Frame(text="calcula el radioenlace de 130 km a 24 GHz y explica por qué 6G sufre más atenuación"),
              orch.registry.cards(), orch.registry.ids())
    assert r.agents == ["A2", "A6"]


# ------------------------------------------------------------- orquestador y fallos
class _Roto(BaseAgent):
    card = AgentCard(id="X1", name="Roto", version="0", authors=["t"], integration_date="2026-12-14",
                     role="falla", domain="texto", stages=[], contract_in="", contract_out="",
                     keywords=["explotar"])

    def process(self, frame, context):
        raise ZeroDivisionError("boom")


def test_un_agente_que_falla_no_tumba_a_jarvis(orch):
    orch.registry.register(_Roto())
    r = orch.ask("por favor explotar")
    assert r.status == "error" and "ZeroDivisionError" in r.results[0].error
    assert orch.ask("¿Es viable un enlace de 130 km a 5 GHz?").status == "ok"   # sigue vivo
    filas = orch.log.rows()
    assert any(f["estado"] == "error" and f["agente"] == "X1" for f in filas)


def test_agente_que_no_carga_queda_aislado():
    reg = AgentRegistry(specs=[("A2", "agents.a2_radioenlace", "RadioenlaceAgent"),
                               ("ZZ", "agents.no_existe", "Nada")])
    assert reg.ids() == ["A2"] and "ZZ" in reg.unavailable
    o = Orchestrator(registry=reg, log=ExecutionLog(":memory:"))
    assert o.ask("radioenlace de 10 km a 5 GHz").status == "ok"


def test_sesion_con_contexto(orch):
    orch.ask("¿Por qué el Caso 1 no puede ser 4G?", "s")
    r = orch.ask("y por qué no 3G?", "s")
    assert r.agents == ["A6"] and "continuidad" in r.route_reason or "palabras clave" in r.route_reason
    assert len(orch.sessions["s"]["history"]) == 4


def test_observabilidad(orch, tmp_path):
    orch.ask("radioenlace de 130 km a 5 GHz"); orch.ask("hola, ¿cómo estás?"); orch.ask("radioenlace de -1 km a 5 GHz")
    m = {x["agente"]: x for x in orch.log.metrics()}
    assert m["A2"]["ejecuciones"] == 2 and m["A2"]["exitosas"] == 1 and m["(sin agente)"]["ejecuciones"] == 1
    assert m["A2"]["lat_p95_ms"] >= m["A2"]["lat_p50_ms"] >= 0
    p = orch.log.export_csv(str(tmp_path / "log.csv"))
    assert open(p, encoding="utf-8").read().count("\n") >= 4
