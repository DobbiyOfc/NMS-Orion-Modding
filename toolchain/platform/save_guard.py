"""OrionCore Automatic Save Backup & Rollback Manager (`orion_core/platform/save_guard.py`).

Protects No Man's Sky player saves (`.hg` / `mf_*.hg` / Game Pass `wgs`) when testing
or running mods that add custom items, technologies, or base-building parts.

Features:
  - Per-profile / per-session automatic backups with retention rotation (`max_backups`).
  - SHA-256 integrity manifest stored in `backup_meta.json`.
  - Safe one-call rollback (`restore_backup`) that automatically creates a `pre_restore`
    snapshot before overwriting the active save folder.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from toolchain.ui_tokens.config import ORION_ROOT, detect_nms_save_dir


@dataclass
class BackupRecord:
    backup_id: str
    path: Path
    profile: str
    tag: str
    created_at: float
    file_count: int
    total_bytes: int


class SaveGuard:
    """Manages versioned, integrity-checked NMS save backups and rollbacks."""

    def __init__(
        self,
        save_dir: Optional[Path | str] = None,
        backup_root: Optional[Path | str] = None,
        max_backups: int = 15,
    ) -> None:
        self.save_dir = Path(save_dir) if save_dir is not None else detect_nms_save_dir()
        self.backup_root = Path(backup_root) if backup_root is not None else (ORION_ROOT / "toolchain" / "saves" / "backups")
        self.max_backups = max(1, int(max_backups))

    def _copy_save_tree(self, src: Path, dst: Path) -> tuple[int, int, dict[str, str]]:
        count = 0
        total_bytes = 0
        hashes: dict[str, str] = {}
        for p in sorted(src.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(src)
            # Skip large screenshot/cache folders to keep backups fast & lean
            if any(part.lower() == "cache" for part in rel.parts):
                continue
            target = dst / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, target)
            data = p.read_bytes()
            count += 1
            total_bytes += len(data)
            hashes[rel.as_posix()] = hashlib.sha256(data).hexdigest()
        return count, total_bytes, hashes

    def create_backup(self, tag: str = "manual", profile: str = "default") -> BackupRecord:
        if self.save_dir is None or not self.save_dir.exists():
            raise FileNotFoundError("No Man's Sky save directory not found.")
        self.backup_root.mkdir(parents=True, exist_ok=True)
        now = time.time()
        ts_slug = time.strftime("%Y%m%d_%H%M%S", time.localtime(now))
        safe_profile = "".join(c if (c.isalnum() or c in "_-") else "_" for c in profile)
        safe_tag = "".join(c if (c.isalnum() or c in "_-") else "_" for c in tag)
        backup_id = f"sg_{safe_profile}_{safe_tag}_{ts_slug}_{int((now % 1) * 1000):03d}"
        dst_dir = self.backup_root / backup_id
        data_dir = dst_dir / "save_data"
        data_dir.mkdir(parents=True, exist_ok=True)

        file_count, total_bytes, hashes = self._copy_save_tree(self.save_dir, data_dir)
        meta = {
            "backup_id": backup_id,
            "profile": safe_profile,
            "tag": safe_tag,
            "created_at": now,
            "source_dir": str(self.save_dir),
            "file_count": file_count,
            "total_bytes": total_bytes,
            "sha256_manifest": hashes,
        }
        (dst_dir / "backup_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        self._prune_old_backups()
        return BackupRecord(
            backup_id=backup_id,
            path=dst_dir,
            profile=safe_profile,
            tag=safe_tag,
            created_at=now,
            file_count=file_count,
            total_bytes=total_bytes,
        )

    def ensure_session_backup(self, profile: str = "boot", min_interval_sec: float = 3600.0) -> Optional[BackupRecord]:
        """Create a backup if no recent backup exists for `profile` within `min_interval_sec`."""
        if self.save_dir is None or not self.save_dir.exists():
            return None
        now = time.time()
        for b in self.list_backups():
            if b.get("profile") == profile and (now - float(b.get("created_at", 0.0))) < min_interval_sec:
                return None
        return self.create_backup(tag="session", profile=profile)

    def list_backups(self) -> list[dict[str, Any]]:
        if not self.backup_root.exists():
            return []
        items: list[dict[str, Any]] = []
        for meta_file in self.backup_root.glob("sg_*/backup_meta.json"):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                meta["path"] = str(meta_file.parent)
                items.append(meta)
            except Exception:
                continue
        items.sort(key=lambda x: float(x.get("created_at", 0.0)), reverse=True)
        return items

    def _prune_old_backups(self) -> int:
        backups = self.list_backups()
        removed = 0
        for stale in backups[self.max_backups :]:
            p = Path(stale["path"])
            if p.exists():
                shutil.rmtree(p, ignore_errors=True)
                removed += 1
        return removed

    def restore_backup(self, backup_id: str, *, create_pre_restore_safety: bool = True) -> dict[str, Any]:
        if self.save_dir is None:
            raise FileNotFoundError("No Man's Sky save directory not configured.")
        if not backup_id or any(c in backup_id for c in ("/", "\\", "..")) or backup_id in (".", ".."):
            raise ValueError(f"Invalid backup_id: {backup_id!r}")
        root_res = self.backup_root.resolve()
        src_dir = (self.backup_root / backup_id).resolve()
        if not src_dir.is_relative_to(root_res) or src_dir == root_res:
            raise ValueError(f"Backup path escapes backup_root: {backup_id!r}")
        data_dir = src_dir / "save_data"
        meta_file = src_dir / "backup_meta.json"
        if not data_dir.is_dir() or not meta_file.exists():
            raise FileNotFoundError(f"Backup '{backup_id}' not found under {self.backup_root}")

        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        manifest = meta.get("sha256_manifest") or {}
        for rel_posix, expected_sha in manifest.items():
            target_file = (data_dir / rel_posix).resolve()
            if not target_file.is_relative_to(data_dir.resolve()) or not target_file.is_file():
                raise FileNotFoundError(f"Backup missing expected file: {rel_posix}")
            actual_sha = hashlib.sha256(target_file.read_bytes()).hexdigest()
            if actual_sha != expected_sha:
                raise ValueError(f"Backup integrity check failed for {rel_posix} (expected {expected_sha}, got {actual_sha})")

        safety_id: Optional[str] = None
        if create_pre_restore_safety and self.save_dir.exists():
            safety_rec = self.create_backup(tag="pre_restore", profile="safety")
            safety_id = safety_rec.backup_id

        self.save_dir.mkdir(parents=True, exist_ok=True)
        restored = 0
        for p in sorted(data_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(data_dir)
            dst = self.save_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            restored += 1

        return {
            "restored_backup_id": backup_id,
            "restored_files": restored,
            "target_dir": str(self.save_dir),
            "pre_restore_safety_backup": safety_id,
        }

