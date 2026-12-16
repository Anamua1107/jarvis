"""Extremo a extremo: los mismos casos que se muestran en la demo en vivo."""
import pytest

from core.demo_cases import CASES


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_caso_de_demo(orch, case):
    r = orch.handle(case.build(), "e2e-" + case.id)
    assert r.status == case.estado_esperado, r.text[:300]
    if case.agente:
        assert case.agente in r.agents
    else:
        assert not r.agents


def test_verificaciones_especificas(orch):
    g = lambda cid: orch.handle(next(c for c in CASES if c.id == cid).build(), "v-" + cid)
    assert "148.66" in g("N1").text and "NO VIABLE" in g("N1").text
    n4 = g("N4").results[0].data
    assert n4["n_leidos"] == 12 and n4["n_fallidos"] == 2
    assert "NEGATIVO" in g("N5").text and "Queja de Cliente" in g("N5").text
    assert g("N7").agents == ["A2", "A6"]
    assert {v["estado"] for v in g("N3").results[0].data["ventanas"]} == {"quieto", "caminando", "corriendo"}
    e4 = g("E4").results[0].data
    assert e4["estado"] == "caminando" and e4["impulsos_corregidos"] == 4
    assert "doble" not in g("E9").text and "Parte I" in g("E9").text
    assert g("E3").status == "rechazada" and "NaN" in g("E3").text
