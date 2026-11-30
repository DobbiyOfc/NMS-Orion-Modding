"""Pillar 5b: Sidecar SQLite Persistence Engine (OrionPersist) with Offline Catch-Up Simulation.

Stores mod state outside the vanilla NMS save (zero corruption risk) in WAL-mode SQLite
databases under `<ORION_ROOT>/orion_saves/slot_<N>.db`, keyed by (mod_id, planet_id, uuid).
Supports:
- Per-planet environmental parameters & arbitrary JSON state
- Machine registry (world position, planet_id, power state, config)
- Active project queues with pause/resume/cancel and offline catch-up delta calculation
- Persistent entity/construct registry with anti-duplication UUIDs and custom inventories
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Optional

from toolchain.ui_tokens.config import ORION_ROOT

SAVES_ROOT = ORION_ROOT / "orion_saves"


class OrionPersist:
    def __init__(self, save_slot: int = 0, db_path: Optional[Path] = None) -> None:
        self.save_slot = save_slot
        if db_path is None:
            SAVES_ROOT.mkdir(parents=True, exist_ok=True)
            db_path = SAVES_ROOT / f"slot_{save_slot}.db"
        else:
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS planet_state (
                mod_id TEXT NOT NULL,
                planet_id TEXT NOT NULL,
                data_json TEXT NOT NULL,
                last_sim_ts REAL NOT NULL,
                PRIMARY KEY (mod_id, planet_id)
            );

            CREATE TABLE IF NOT EXISTS machines (
                machine_uuid TEXT PRIMARY KEY,
                mod_id TEXT NOT NULL,
                machine_type TEXT NOT NULL,
                planet_id TEXT NOT NULL,
                pos_x REAL NOT NULL,
                pos_y REAL NOT NULL,
                pos_z REAL NOT NULL,
                level INTEGER NOT NULL DEFAULT 1,
                powered INTEGER NOT NULL DEFAULT 1,
                config_json TEXT NOT NULL DEFAULT '{}',
                created_ts REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_machines_planet ON machines(mod_id, planet_id);

            CREATE TABLE IF NOT EXISTS projects (
                project_uuid TEXT PRIMARY KEY,
                mod_id TEXT NOT NULL,
                planet_id TEXT NOT NULL,
                project_type TEXT NOT NULL,
                state TEXT NOT NULL,
                progress REAL NOT NULL DEFAULT 0.0,
                target_value REAL NOT NULL DEFAULT 100.0,
                rate_per_sec REAL NOT NULL DEFAULT 0.0,
                meta_json TEXT NOT NULL DEFAULT '{}',
                updated_ts REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_projects_planet ON projects(mod_id, planet_id);

            CREATE TABLE IF NOT EXISTS entities (
                entity_uuid TEXT PRIMARY KEY,
                mod_id TEXT NOT NULL,
                entity_class TEXT NOT NULL,
                species_seed TEXT NOT NULL,
                planet_id TEXT NOT NULL,
                pos_x REAL NOT NULL,
                pos_y REAL NOT NULL,
                pos_z REAL NOT NULL,
                scale REAL NOT NULL DEFAULT 1.0,
                energy REAL NOT NULL DEFAULT 100.0,
                max_energy REAL NOT NULL DEFAULT 100.0,
                ai_state TEXT NOT NULL DEFAULT 'Idle',
                assigned_job TEXT NOT NULL DEFAULT '',
                inventory_json TEXT NOT NULL DEFAULT '[]',
                components_json TEXT NOT NULL DEFAULT '[]',
                home_pos_json TEXT NOT NULL DEFAULT '[0,0,0]',
                updated_ts REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_entities_planet ON entities(mod_id, planet_id);
            """
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # -- Planet state ---------------------------------------------------------
    def get_planet_state(self, mod_id: str, planet_id: str) -> tuple[dict[str, Any], float]:
        row = self._conn.execute(
            "SELECT data_json, last_sim_ts FROM planet_state WHERE mod_id=? AND planet_id=?",
            (mod_id, planet_id),
        ).fetchone()
        if not row:
            return {}, 0.0
        return json.loads(row["data_json"]), float(row["last_sim_ts"])

    def set_planet_state(self, mod_id: str, planet_id: str, data: dict[str, Any], now_ts: Optional[float] = None) -> None:
        ts = time.time() if now_ts is None else now_ts
        self._conn.execute(
            """
            INSERT INTO planet_state (mod_id, planet_id, data_json, last_sim_ts)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(mod_id, planet_id) DO UPDATE SET
                data_json=excluded.data_json,
                last_sim_ts=excluded.last_sim_ts
            """,
            (mod_id, planet_id, json.dumps(data, ensure_ascii=False), ts),
        )
        self._conn.commit()

    def compute_offline_delta(self, mod_id: str, planet_id: str, now_ts: Optional[float] = None, max_delta_sec: float = 86400.0) -> float:
        """Compute elapsed seconds since last simulation on this planet (clamped safely)."""
        _, last_ts = self.get_planet_state(mod_id, planet_id)
        if last_ts <= 0.0:
            return 0.0
        now = time.time() if now_ts is None else now_ts
        return max(0.0, min(max_delta_sec, now - last_ts))

    # -- Machines -------------------------------------------------------------
    def upsert_machine(
        self,
        machine_uuid: str,
        mod_id: str,
        machine_type: str,
        planet_id: str,
        pos: tuple[float, float, float],
        level: int = 1,
        powered: bool = True,
        config: Optional[dict[str, Any]] = None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO machines (machine_uuid, mod_id, machine_type, planet_id, pos_x, pos_y, pos_z, level, powered, config_json, created_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(machine_uuid) DO UPDATE SET
                pos_x=excluded.pos_x, pos_y=excluded.pos_y, pos_z=excluded.pos_z,
                level=excluded.level, powered=excluded.powered, config_json=excluded.config_json
            """,
            (
                machine_uuid, mod_id, machine_type, planet_id,
                float(pos[0]), float(pos[1]), float(pos[2]),
                int(level), 1 if powered else 0,
                json.dumps(config or {}, ensure_ascii=False),
                time.time(),
            ),
        )
        self._conn.commit()

    def list_machines(self, mod_id: str, planet_id: Optional[str] = None) -> list[dict[str, Any]]:
        if planet_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM machines WHERE mod_id=? AND planet_id=?", (mod_id, planet_id)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM machines WHERE mod_id=?", (mod_id,)).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["powered"] = bool(d["powered"])
            d["config"] = json.loads(d.pop("config_json"))
            result.append(d)
        return result

    def delete_machine(self, machine_uuid: str) -> None:
        self._conn.execute("DELETE FROM machines WHERE machine_uuid=?", (machine_uuid,))
        self._conn.commit()

    # -- Projects (with offline catch-up) -------------------------------------
    def upsert_project(
        self,
        project_uuid: str,
        mod_id: str,
        planet_id: str,
        project_type: str,
        state: str,
        progress: float,
        target_value: float,
        rate_per_sec: float,
        meta: Optional[dict[str, Any]] = None,
        now_ts: Optional[float] = None,
    ) -> None:
        ts = time.time() if now_ts is None else now_ts
        self._conn.execute(
            """
            INSERT INTO projects (project_uuid, mod_id, planet_id, project_type, state, progress, target_value, rate_per_sec, meta_json, updated_ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_uuid) DO UPDATE SET
                state=excluded.state, progress=excluded.progress, target_value=excluded.target_value,
                rate_per_sec=excluded.rate_per_sec, meta_json=excluded.meta_json, updated_ts=excluded.updated_ts
            """,
            (
                project_uuid, mod_id, planet_id, project_type, state,
                float(progress), float(target_value), float(rate_per_sec),
                json.dumps(meta or {}, ensure_ascii=False), ts,
            ),
        )
        self._conn.commit()

    def list_projects(self, mod_id: str, planet_id: Optional[str] = None) -> list[dict[str, Any]]:
        if planet_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM projects WHERE mod_id=? AND planet_id=?", (mod_id, planet_id)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM projects WHERE mod_id=?", (mod_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["meta"] = json.loads(d.pop("meta_json"))
            out.append(d)
        return out

    def advance_active_projects(
        self,
        mod_id: str,
        planet_id: str,
        delta_sec: float,
        on_complete: Optional[Callable[[dict[str, Any]], None]] = None,
    ) -> list[dict[str, Any]]:
        """Advance all Active projects on planet_id by delta_sec (works for both live tick and offline catch-up)."""
        completed: list[dict[str, Any]] = []
        if delta_sec <= 0.0:
            return completed
        for proj in self.list_projects(mod_id, planet_id):
            if proj["state"] != "Active":
                continue
            new_prog = min(100.0, proj["progress"] + proj["rate_per_sec"] * delta_sec)
            new_state = "Completed" if new_prog >= 100.0 else "Active"
            self.upsert_project(
                proj["project_uuid"], mod_id, planet_id, proj["project_type"],
                new_state, new_prog, proj["target_value"], proj["rate_per_sec"], proj["meta"],
            )
            proj["progress"] = new_prog
            proj["state"] = new_state
            if new_state == "Completed":
                completed.append(proj)
                if on_complete:
                    on_complete(proj)
        return completed

    # -- Entities / Constructs ------------------------------------------------
    def upsert_entity(self, entity: dict[str, Any]) -> None:
        pos = entity.get("pos", (0.0, 0.0, 0.0))
        self._conn.execute(
            """
            INSERT INTO entities (
                entity_uuid, mod_id, entity_class, species_seed, planet_id,
                pos_x, pos_y, pos_z, scale, energy, max_energy,
                ai_state, assigned_job, inventory_json, components_json, home_pos_json, updated_ts
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(entity_uuid) DO UPDATE SET
                planet_id=excluded.planet_id, pos_x=excluded.pos_x, pos_y=excluded.pos_y, pos_z=excluded.pos_z,
                scale=excluded.scale, energy=excluded.energy, max_energy=excluded.max_energy,
                ai_state=excluded.ai_state, assigned_job=excluded.assigned_job,
                inventory_json=excluded.inventory_json, components_json=excluded.components_json,
                home_pos_json=excluded.home_pos_json, updated_ts=excluded.updated_ts
            """,
            (
                entity["entity_uuid"], entity["mod_id"], entity["entity_class"], entity.get("species_seed", "0x0"),
                entity["planet_id"], float(pos[0]), float(pos[1]), float(pos[2]),
                float(entity.get("scale", 1.0)), float(entity.get("energy", 100.0)), float(entity.get("max_energy", 100.0)),
                entity.get("ai_state", "Idle"), entity.get("assigned_job", ""),
                json.dumps(entity.get("inventory", []), ensure_ascii=False),
                json.dumps(entity.get("components", []), ensure_ascii=False),
                json.dumps(list(entity.get("home_pos", (0.0, 0.0, 0.0)))),
                time.time(),
            ),
        )
        self._conn.commit()

    def list_entities(self, mod_id: str, planet_id: Optional[str] = None) -> list[dict[str, Any]]:
        if planet_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM entities WHERE mod_id=? AND planet_id=?", (mod_id, planet_id)
            ).fetchall()
        else:
            rows = self._conn.execute("SELECT * FROM entities WHERE mod_id=?", (mod_id,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["pos"] = (d.pop("pos_x"), d.pop("pos_y"), d.pop("pos_z"))
            d["inventory"] = json.loads(d.pop("inventory_json"))
            d["components"] = json.loads(d.pop("components_json"))
            d["home_pos"] = tuple(json.loads(d.pop("home_pos_json")))
            out.append(d)
        return out

