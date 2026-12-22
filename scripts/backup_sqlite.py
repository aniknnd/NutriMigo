"""Safe SQLite 3 online backup script using sqlite3.Connection.backup().

Supports:
- Consistent WAL-safe online backup (never naively copies active WAL DB files)
- PRAGMA integrity_check verification of source and backup
- Optional Fernet encryption when BACKUP_ENCRYPTION_KEY is set
- Retention policy cleanup (BACKUP_RETENTION_DAYS)
- Structured failure logging
"""
from __future__ import annotations

import contextlib
import os
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from cryptography.fernet import Fernet

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.database.sqlite_utils import ensure_private_directory, run_integrity_check

logger = get_logger("backup")


def create_sqlite_backup(
    source_db: Path,
    backup_dir: Path,
    *,
    retention_days: int = 14,
    encryption_key: str | None = None,
) -> Path:
    if not source_db.exists():
        raise FileNotFoundError(f"Source SQLite database does not exist: {source_db}")

    ensure_private_directory(backup_dir)
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    raw_backup_path = backup_dir / f"nutrimigo_{timestamp}.db"

    # Use SQLite Online Backup API (safe while WAL DB is actively read/written)
    src_conn = sqlite3.connect(str(source_db), timeout=30.0)
    dst_conn = sqlite3.connect(str(raw_backup_path), timeout=30.0)
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    ok, msg = run_integrity_check(raw_backup_path)
    if not ok:
        raw_backup_path.unlink(missing_ok=True)
        raise RuntimeError(f"Backup integrity check failed: {msg}")

    final_path = raw_backup_path
    if encryption_key:
        fernet = Fernet(encryption_key.encode("utf-8"))
        encrypted_bytes = fernet.encrypt(raw_backup_path.read_bytes())
        enc_path = raw_backup_path.with_suffix(".db.enc")
        enc_path.write_bytes(encrypted_bytes)
        raw_backup_path.unlink(missing_ok=True)
        final_path = enc_path

    with contextlib.suppress(OSError):
        os.chmod(final_path, 0o600)

    # Retention cleanup
    cutoff_ts = time.time() - (retention_days * 86400)
    for item in backup_dir.glob("nutrimigo_*"):
        if item.is_file() and item != final_path and item.stat().st_mtime < cutoff_ts:
            item.unlink(missing_ok=True)
            logger.info("backup_pruned", file=str(item))

    logger.info("backup_completed", path=str(final_path), encrypted=bool(encryption_key))
    return final_path


def restore_sqlite_backup(
    backup_file: Path,
    target_db: Path,
    *,
    encryption_key: str | None = None,
) -> Path:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")

    ensure_private_directory(target_db.parent)
    temp_plain: Path | None = None
    src_path = backup_file

    if backup_file.suffix == ".enc":
        if not encryption_key:
            raise ValueError("BACKUP_ENCRYPTION_KEY is required to restore an encrypted backup.")
        fernet = Fernet(encryption_key.encode("utf-8"))
        decrypted = fernet.decrypt(backup_file.read_bytes())
        temp_plain = target_db.parent / f".restore_{int(time.time())}.tmp.db"
        temp_plain.write_bytes(decrypted)
        src_path = temp_plain

    try:
        ok, msg = run_integrity_check(src_path)
        if not ok:
            raise RuntimeError(f"Source backup failed integrity_check: {msg}")
        src_conn = sqlite3.connect(str(src_path), timeout=30.0)
        dst_conn = sqlite3.connect(str(target_db), timeout=30.0)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()
        with contextlib.suppress(OSError):
            os.chmod(target_db, 0o600)
    finally:
        if temp_plain is not None:
            temp_plain.unlink(missing_ok=True)

    ok_restored, msg_restored = run_integrity_check(target_db)
    if not ok_restored:
        raise RuntimeError(f"Restored database failed integrity_check: {msg_restored}")
    logger.info("backup_restored", target=str(target_db))
    return target_db


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    try:
        path = create_sqlite_backup(
            source_db=settings.resolved_sqlite_path,
            backup_dir=Path(settings.backup_dir).resolve(),
            retention_days=settings.backup_retention_days,
            encryption_key=settings.backup_encryption_key,
        )
        print(f"Backup created and verified: {path}")
        return 0
    except Exception as exc:
        logger.error("backup_failed", error=str(exc))
        print(f"ERROR: Backup failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
