"""Capa de observabilidad y registro.

Cada ejecución de un agente se guarda en SQLite (``outputs/jarvis_log.db``)
con tiempos de respuesta, estado de éxito/error y trazabilidad de la
interacción, para auditoría y demostración. También se emite a ``logging``.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

import numpy as np

log = logging.getLogger("jarvis")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ejecuciones (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    ts            TEXT NOT NULL,
    sesion        TEXT,
    agente        TEXT,
    ruta_motivo   TEXT,
    tipo_entrada  TEXT,
    entrada       TEXT,
    estado        TEXT NOT NULL,      -- ok | error | rechazada | sin_ruta
    calidad       TEXT,               -- ok | degradada | rechazada
    latencia_ms   REAL,
    advertencias  TEXT,
    error         TEXT
);
"""


class ExecutionLog:
    def __init__(self, db_path: str | os.PathLike = "outputs/jarvis_log.db"):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def record(self, *, sesion: str, agente: Optional[str], ruta_motivo: str,
               tipo_entrada: str, entrada: str, estado: str, calidad: str,
               latencia_ms: float, advertencias: list[str], error: Optional[str]) -> int:
        row = (time.strftime("%Y-%m-%d %H:%M:%S"), sesion, agente, ruta_motivo,
               tipo_entrada, entrada[:300], estado, calidad, round(latencia_ms, 2),
               json.dumps(advertencias, ensure_ascii=False), error)
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO ejecuciones (ts,sesion,agente,ruta_motivo,tipo_entrada,"
                "entrada,estado,calidad,latencia_ms,advertencias,error) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
            self._conn.commit()
        log.info("agente=%s estado=%s calidad=%s lat=%.1fms err=%s",
                 agente, estado, calidad, latencia_ms, error)
        return int(cur.lastrowid)

    # ------------------------------------------------------------------
    def rows(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT id,ts,sesion,agente,tipo_entrada,estado,calidad,latencia_ms,"
                "ruta_motivo,error,advertencias,entrada FROM ejecuciones "
                "ORDER BY id DESC LIMIT ?", (limit,))
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def metrics(self) -> list[dict[str, Any]]:
        """Resumen por agente: n, éxito, latencia p50/p95/máx."""
        with self._lock:
            cur = self._conn.execute(
                "SELECT COALESCE(agente,'(sin agente)'), estado, latencia_ms "
                "FROM ejecuciones")
            data = cur.fetchall()
        by: dict[str, list[tuple[str, float]]] = {}
        for ag, est, lat in data:
            by.setdefault(ag, []).append((est, lat or 0.0))
        out = []
        for ag, items in sorted(by.items()):
            lats = np.array([l for _, l in items])
            ok = sum(1 for e, _ in items if e == "ok")
            out.append({
                "agente": ag, "ejecuciones": len(items), "exitosas": ok,
                "tasa_exito_%": round(100 * ok / len(items), 1),
                "lat_p50_ms": round(float(np.percentile(lats, 50)), 1),
                "lat_p95_ms": round(float(np.percentile(lats, 95)), 1),
                "lat_max_ms": round(float(lats.max()), 1),
            })
        return out

    def export_csv(self, path: str) -> str:
        rows = self.rows(limit=100000)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader(); w.writerows(rows)
        return path

    def clear(self) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM ejecuciones")
            self._conn.commit()
