"""Utilidades compartidas por los agentes."""
from __future__ import annotations

import os
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # sin ventana: funciona en servidores y en Colab
import matplotlib.pyplot as plt  # noqa: E402


def out_dir(sub: str = "figs") -> Path:
    base = Path(os.getenv("JARVIS_OUT", "outputs")) / sub
    base.mkdir(parents=True, exist_ok=True)
    return base


def save_fig(fig, stem: str) -> str:
    path = out_dir() / f"{stem}_{int(time.time() * 1000) % 10**9}.png"
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)
    return str(path)
