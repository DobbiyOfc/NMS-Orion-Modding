"""Historical Knowledge Engine — SQLite persistence for builds, signatures, fingerprints, and offsets."""

from __future__ import annotations

from contextlib import closing
import datetime
import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from toolchain.ui_tokens.config import ORION_ROOT

DEFAULT_KNOWLEDGE_DB = ORION_ROOT / "toolchain" / "reflect" / "knowledge" / "orion_knowledge.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


class KnowledgeDatabase:
    """Persistent multi-build knowledge store for OrionReflect Adaptive Engine."""

    def __init__(self, db_path: Path = DEFAULT_KNOWLEDGE_DB) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        sql = SCHEMA_PATH.read_text(encoding="utf-8")
        with closing(self._connect()) as conn:
            conn.executescript(sql)
            conn.commit()

    def upsert_build(
        self,
        build_id: str,
        pe_timestamp: str,
        image_size: int,
        text_hash: str,
        exe_size: int,
    ) -> None:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO builds (build_id, pe_timestamp, image_size, text_hash, exe_size, analyzed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(build_id) DO UPDATE SET
                    pe_timestamp = excluded.pe_timestamp,
                    image_size = excluded.image_size,
                    text_hash = excluded.text_hash,
                    exe_size = excluded.exe_size,
                    analyzed_at = excluded.analyzed_at
                """,
                (build_id, pe_timestamp, int(image_size), text_hash, int(exe_size), now),
            )
            conn.commit()

    def upsert_symbol(self, symbol_name: str, *, category: str = "function", is_hook: bool = False, description: str = "") -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO symbols (symbol_name, category, is_hook, description)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(symbol_name) DO UPDATE SET
                    category = excluded.category,
                    is_hook = excluded.is_hook,
                    description = excluded.description
                """,
                (symbol_name, category, 1 if is_hook else 0, description),
            )
            conn.commit()

    def record_signature(
        self,
        symbol_name: str,
        build_id: str,
        rva: int,
        pattern: str,
        *,
        hit_count: int = 1,
        confidence: float = 100.0,
        source: str = "aob",
    ) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO signatures (symbol_name, build_id, rva, pattern, hit_count, confidence, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(symbol_name, build_id) DO UPDATE SET
                    rva = excluded.rva,
                    pattern = excluded.pattern,
                    hit_count = excluded.hit_count,
                    confidence = excluded.confidence,
                    source = excluded.source
                """,
                (symbol_name, build_id, int(rva), pattern, int(hit_count), float(confidence), source),
            )
            conn.commit()

    def get_known_signatures(self, symbol_name: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT build_id, rva, pattern, hit_count, confidence, source FROM signatures WHERE symbol_name = ? ORDER BY confidence DESC, id DESC",
                (symbol_name,),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_fingerprint(self, symbol_name: str, build_id: str, fingerprint: dict[str, Any]) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO semantic_fingerprints (symbol_name, build_id, fingerprint_json)
                VALUES (?, ?, ?)
                ON CONFLICT(symbol_name, build_id) DO UPDATE SET
                    fingerprint_json = excluded.fingerprint_json
                """,
                (symbol_name, build_id, json.dumps(fingerprint, sort_keys=True)),
            )
            conn.commit()

    def get_latest_fingerprint(self, symbol_name: str) -> Optional[dict[str, Any]]:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT fingerprint_json FROM semantic_fingerprints WHERE symbol_name = ? ORDER BY rowid DESC LIMIT 1",
                (symbol_name,),
            ).fetchone()
        return json.loads(row["fingerprint_json"]) if row else None

    def record_struct_field(
        self,
        struct_name: str,
        field_name: str,
        build_id: str,
        offset: int,
        *,
        confidence: float = 100.0,
        evidence: Optional[dict[str, Any]] = None,
    ) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO struct_fields (struct_name, field_name, build_id, offset, confidence, evidence_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(struct_name, field_name, build_id) DO UPDATE SET
                    offset = excluded.offset,
                    confidence = excluded.confidence,
                    evidence_json = excluded.evidence_json
                """,
                (struct_name, field_name, build_id, int(offset), float(confidence), json.dumps(evidence or {})),
            )
            conn.commit()

    def get_field_history(self, struct_name: str, field_name: str) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT build_id, offset, confidence, evidence_json FROM struct_fields WHERE struct_name = ? AND field_name = ? ORDER BY rowid DESC",
                (struct_name, field_name),
            ).fetchall()
        return [
            {
                "build_id": r["build_id"],
                "offset": int(r["offset"]),
                "confidence": float(r["confidence"]),
                "evidence": json.loads(r["evidence_json"]),
            }
            for r in rows
        ]

    def record_validation_run(self, build_id: str, compatibility_pct: float, summary: dict[str, Any]) -> None:
        now = datetime.datetime.now().isoformat(timespec="seconds")
        with closing(self._connect()) as conn:
            conn.execute(
                "INSERT INTO validation_runs (build_id, run_at, compatibility_pct, summary_json) VALUES (?, ?, ?, ?)",
                (build_id, now, float(compatibility_pct), json.dumps(summary)),
            )
            conn.commit()

    def list_builds(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM builds ORDER BY analyzed_at DESC").fetchall()
        return [dict(r) for r in rows]


