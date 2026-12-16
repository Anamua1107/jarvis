import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["JARVIS_DISABLE_LLM"] = "1"   # pruebas reproducibles: sin red ni LLM

import pytest  # noqa: E402

from core.orchestrator import Orchestrator  # noqa: E402
from observability.logger import ExecutionLog  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _samples():
    if not (ROOT / "data" / "samples" / "queja_cliente.wav").exists():
        subprocess.run([sys.executable, str(ROOT / "scripts" / "make_sample_data.py")], check=True)


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_OUT", str(tmp_path / "out"))
    monkeypatch.setenv("JARVIS_DB", str(tmp_path / "medallon.db"))


@pytest.fixture
def orch():
    return Orchestrator(log=ExecutionLog(":memory:"))
